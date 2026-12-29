from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from app.analysis.lovely_track_data import LovelyTrackData, lookup_lovely_track_data
from app.analysis.track_catalog import lookup_corner_name
from app.ingest.lap_slicer import GRID_STEP_M


@dataclass(frozen=True)
class CornerSegment:
    corner_index: int
    name: str
    start_idx: int
    apex_idx: int
    end_idx: int
    start_m: float
    apex_m: float
    end_m: float


def _format_official_turn_name(number: int, raw_name: str) -> str:
    clean = (raw_name or "").strip()
    if not clean:
        return f"Kurve {number}"
    if clean.lower().startswith((f"t{number} ", f"t{number}-", f"kurve {number}", f"turn {number}")):
        return clean
    return f"T{number} {clean}"


def _build_official_corners(ref_df: pd.DataFrame, td: LovelyTrackData) -> list[CornerSegment]:
    """
    Stage 1: Builds 100% official circuit corner numbering & names from Lovely-Sim-Racing/lovely-track-data,
    while anchoring each corner's braking zone & apex cleanly onto the reference lap telemetry.
    """
    n = len(ref_df)
    dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    speed = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
    brake = ref_df["brake"].to_numpy(dtype=np.float64)
    total_dist = max(float(dist[-1]), 1.0)
    step_m = max(float(np.median(np.diff(dist))) if n > 1 else GRID_STEP_M, 0.5)
    smooth_speed = gaussian_filter1d(speed, sigma=max(1.5, 8.0 / step_m))

    max_brake_lookback = int(150.0 / step_m)
    brake_margin = int(35.0 / step_m)

    raw_items: list[tuple[int, str, int, int, int]] = []
    for i, turn in enumerate(td.turns, start=1):
        num = turn.number if turn.number > 0 else i
        s_pct = turn.start_pct
        m_pct = turn.marker_pct
        e_pct = turn.end_pct
        if e_pct < s_pct:
            # Turn wraps across Start/Finish: clamp to valid end of lap
            e_pct = 0.998

        s_idx = int(np.clip(np.searchsorted(dist, s_pct * total_dist), 0, n - 2))
        e_idx = int(np.clip(np.searchsorted(dist, e_pct * total_dist), s_idx + 2, n - 1))
        m_idx = int(np.clip(np.searchsorted(dist, m_pct * total_dist), s_idx, e_idx))

        # Anchor apex to local speed minimum inside the official turn window if speed clearly dips
        win_spd = smooth_speed[s_idx : e_idx + 1]
        if len(win_spd) >= 3 and (float(np.max(win_spd)) - float(np.min(win_spd))) >= 10.0:
            a_idx = s_idx + int(np.argmin(win_spd))
        else:
            a_idx = m_idx

        # Extend entry slightly backwards if heavy braking starts shortly before the official turn-in marker
        prev_apex = raw_items[-1][3] if raw_items else 0
        lb_start = max(prev_apex + 1 if raw_items else 0, s_idx - max_brake_lookback)
        if lb_start < a_idx:
            b_win = brake[lb_start : a_idx + 1]
            b_hits = np.where(b_win > 8.0)[0]
            if len(b_hits) > 0:
                brake_start = max(lb_start, lb_start + int(b_hits[0]) - brake_margin)
                if brake_start < s_idx:
                    s_idx = brake_start

        name = _format_official_turn_name(num, turn.name)
        raw_items.append((num, name, s_idx, a_idx, e_idx))

    # Prevent adjacent corner segments from overlapping while preserving every official turn
    cleaned: list[CornerSegment] = []
    for i, (num, name, s_idx, a_idx, e_idx) in enumerate(raw_items):
        if i > 0:
            prev = cleaned[-1]
            if s_idx < prev.end_idx:
                mid = max(prev.apex_idx, min(a_idx, (prev.apex_idx + a_idx) // 2))
                new_prev_end = max(prev.apex_idx, min(prev.end_idx, mid))
                cleaned[-1] = CornerSegment(
                    corner_index=prev.corner_index,
                    name=prev.name,
                    start_idx=prev.start_idx,
                    apex_idx=prev.apex_idx,
                    end_idx=new_prev_end,
                    start_m=float(dist[prev.start_idx]),
                    apex_m=float(dist[prev.apex_idx]),
                    end_m=float(dist[new_prev_end]),
                )
                s_idx = min(a_idx, max(s_idx, mid))

        final_end = max(e_idx, min(n - 1, a_idx + 2))
        cleaned.append(
            CornerSegment(
                corner_index=num,
                name=name,
                start_idx=s_idx,
                apex_idx=a_idx,
                end_idx=final_end,
                start_m=round(float(dist[s_idx]), 1),
                apex_m=round(float(dist[a_idx]), 1),
                end_m=round(float(dist[final_end]), 1),
            )
        )

    return cleaned


def _compute_2d_curvature(ref_df: pd.DataFrame, step_m: float) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Computes smoothed 2D horizontal track heading theta (rad) & curvature |dtheta/ds| (rad/m)."""
    if not {"pos_x", "pos_y", "pos_z"}.issubset(ref_df.columns):
        return None
    px = ref_df["pos_x"].to_numpy(dtype=np.float64)
    py = ref_df["pos_y"].to_numpy(dtype=np.float64)
    pz = ref_df["pos_z"].to_numpy(dtype=np.float64)
    spans = [float(np.ptp(px)), float(np.ptp(py)), float(np.ptp(pz))]
    if max(spans) < 50.0:
        return None
    smallest = int(np.argmin(spans))
    arrs = [px, py, pz]
    hx, hy = [arrs[i] for i in range(3) if i != smallest]

    sig = max(2.0, 14.0 / step_m)
    sx = gaussian_filter1d(hx, sigma=sig, mode="nearest")
    sy = gaussian_filter1d(hy, sigma=sig, mode="nearest")
    dx = np.gradient(sx)
    dy = np.gradient(sy)
    ds = np.maximum(np.hypot(dx, dy), 0.25)
    theta = np.unwrap(np.arctan2(dy, dx))
    dtheta = np.gradient(theta)
    kappa = np.abs(dtheta / ds)
    return theta, gaussian_filter1d(kappa, sigma=max(1.5, 10.0 / step_m), mode="nearest")


def _detect_corners_from_geometry_and_speed(
    ref_df: pd.DataFrame,
    track_id: str = "",
    track_name: str = "",
) -> list[CornerSegment]:
    """
    Stage 2 (Fallback for fantasy tracks & unknown layouts, e.g. Eiger Nordwand / Trial Mountain):
    Combines 2D horizontal track curvature |dtheta/ds| with speed minima and track-length-adaptive
    minimum spacing so tight hairpins, chicanes, AND fast full-throttle corners are all detected.
    """
    n = len(ref_df)
    dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    speed = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
    brake = ref_df["brake"].to_numpy(dtype=np.float64)
    throttle = ref_df["throttle"].to_numpy(dtype=np.float64)

    total_dist = max(float(dist[-1]), 1.0)
    step_m = max(float(np.median(np.diff(dist))) if n > 1 else GRID_STEP_M, 0.5)

    # Adaptive spacing: ~65m on short 2-2.4km tracks (Tsukuba, Eiger), scaling up to 125m on 7km circuits
    min_spacing_m = float(np.clip(total_dist * 0.028, 65.0, 125.0))
    min_spacing_pts = max(8, int(min_spacing_m / step_m))

    smooth_speed = gaussian_filter1d(speed, sigma=max(2.0, 10.0 / step_m))
    speed_prom = 12.0 if total_dist <= 3200.0 else 15.0
    speed_peaks, _ = find_peaks(-smooth_speed, prominence=speed_prom, distance=min_spacing_pts)

    selected_apices: list[int] = [int(p) for p in speed_peaks]

    # Augment with genuine 2D geometric curvature peaks (catches fast full-throttle corners & tight S-curves!)
    geom = _compute_2d_curvature(ref_df, step_m)
    if geom is not None:
        theta, kappa = geom
        # Require both real curvature (>=0.0065 rad/m, R<=154m) AND a sustained >=20 deg heading change over +-24m
        curv_peaks, _ = find_peaks(
            kappa,
            height=0.0065,
            prominence=0.0035,
            distance=min_spacing_pts,
        )
        hw = max(4, int(24.0 / step_m))
        merge_gap = max(8, int(min_spacing_pts * 0.85))
        for cp in curv_peaks:
            cp_int = int(cp)
            if dist[cp_int] < 25.0 or dist[cp_int] > total_dist - 25.0:
                continue
            lo = max(0, cp_int - hw)
            hi = min(n - 1, cp_int + hw)
            if abs(float(theta[hi] - theta[lo])) < 0.35:
                continue
            if all(abs(cp_int - sp) >= merge_gap for sp in selected_apices):
                selected_apices.append(cp_int)

    selected_apices.sort()
    if not selected_apices:
        return []

    max_pre_steps = int(min(240.0, total_dist * 0.09) / step_m)
    max_post_steps = int(min(200.0, total_dist * 0.08) / step_m)
    brake_margin_steps = int(40.0 / step_m)

    raw_segments: list[tuple[int, int, int]] = []
    for apex_idx in selected_apices:
        search_start = max(0, apex_idx - max_pre_steps)
        brake_window = brake[search_start : apex_idx + 1]
        brake_on = np.where(brake_window > 8.0)[0]
        if len(brake_on) > 0:
            start_idx = max(0, search_start + int(brake_on[0]) - brake_margin_steps)
        else:
            # Lift-off or full-throttle geometric bend
            entry_peak_rel = int(np.argmax(smooth_speed[search_start : apex_idx + 1]))
            start_idx = max(0, search_start + entry_peak_rel - int(18.0 / step_m))
            start_idx = max(start_idx, apex_idx - int(75.0 / step_m))

        search_end = min(n - 1, apex_idx + max_post_steps)
        post_throttle = throttle[apex_idx : search_end + 1]
        full_idx = np.where(post_throttle >= 85.0)[0]
        if len(full_idx) > 0:
            end_idx = min(n - 1, apex_idx + int(full_idx[0]) + int(40.0 / step_m))
        else:
            end_idx = min(n - 1, apex_idx + int(75.0 / step_m))

        raw_segments.append((start_idx, apex_idx, end_idx))

    # Assign fallback catalog names by globally closest apex (prevents an adjacent bend from stealing a famous name)
    apex_pcts = [float(dist[a_idx]) / total_dist for (_s, a_idx, _e) in raw_segments]
    assigned_names: dict[int, str] = {}
    used_names: set[str] = set()
    # Sort candidate indices by smallest distance to any catalog entry first
    from app.analysis.track_catalog import TRACK_CORNER_CATALOG

    haystack = f"{track_id} {track_name}".lower()
    for aliases, cat_corners in TRACK_CORNER_CATALOG:
        if any(alias in haystack for alias in aliases):
            pairs: list[tuple[float, int, str]] = []
            for seg_i, ap in enumerate(apex_pcts):
                for ref_pct, cname in cat_corners:
                    diff = abs(ap - ref_pct)
                    if diff < 0.045:
                        pairs.append((diff, seg_i, cname))
            pairs.sort(key=lambda x: x[0])
            for _diff, seg_i, cname in pairs:
                if seg_i not in assigned_names and cname not in used_names:
                    assigned_names[seg_i] = cname
                    used_names.add(cname)
            break

    cleaned: list[CornerSegment] = []
    for i, (s_idx, a_idx, e_idx) in enumerate(raw_segments):
        if i > 0:
            prev = cleaned[-1]
            if s_idx < prev.end_idx:
                mid = (prev.apex_idx + a_idx) // 2
                cleaned[-1] = CornerSegment(
                    corner_index=prev.corner_index,
                    name=prev.name,
                    start_idx=prev.start_idx,
                    apex_idx=prev.apex_idx,
                    end_idx=min(prev.end_idx, mid),
                    start_m=float(dist[prev.start_idx]),
                    apex_m=float(dist[prev.apex_idx]),
                    end_m=float(dist[min(prev.end_idx, mid)]),
                )
                s_idx = max(s_idx, mid)

        c_num = i + 1
        cname = assigned_names.get(i) or lookup_corner_name(track_id, track_name, apex_pcts[i], c_num, used_names=used_names)
        final_end = max(e_idx, min(n - 1, a_idx + 5))
        cleaned.append(
            CornerSegment(
                corner_index=c_num,
                name=cname,
                start_idx=s_idx,
                apex_idx=a_idx,
                end_idx=final_end,
                start_m=round(float(dist[s_idx]), 1),
                apex_m=round(float(dist[a_idx]), 1),
                end_m=round(float(dist[final_end]), 1),
            )
        )

    return cleaned


def detect_corners(
    ref_df: pd.DataFrame,
    track_id: str = "",
    track_name: str = "",
    game: str = "",
    *,
    allow_network: bool = True,
) -> list[CornerSegment]:
    """
    2-stage corner segmentation engine:
    - Stage 1 (Real-world circuits): Exact official FIA/circuit corner numbering & names from
      Lovely-Sim-Racing/lovely-track-data (cached locally in data/track_data/).
    - Stage 2 (Fantasy tracks & unknown layouts): Combined 2D track curvature + speed minima
      detector with track-length-adaptive spacing.
    """
    n = len(ref_df)
    if n < 60:
        return []

    total_dist = max(float(ref_df["dist_m"].iloc[-1]), 1.0)
    official = lookup_lovely_track_data(
        game=game,
        track_id=track_id,
        track_name=track_name,
        track_length_m=total_dist,
        allow_network=allow_network,
    )
    if official is not None and len(official.turns) >= 2:
        return _build_official_corners(ref_df, official)

    return _detect_corners_from_geometry_and_speed(ref_df, track_id=track_id, track_name=track_name)
