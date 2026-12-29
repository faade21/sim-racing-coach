from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from app.analysis.lovely_track_data import (
    LovelyTrackData,
    lookup_lovely_track_candidates,
)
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
    if not clean or clean == str(number):
        return f"T{number}"
    low = clean.lower()
    if low == f"t{number}" or low.startswith((f"t{number} ", f"t{number}-")):
        return clean
    for prefix in (f"kurve {number}", f"turn {number}"):
        if low == prefix:
            return f"T{number}"
        if low.startswith(f"{prefix} "):
            rest = clean[len(prefix) :].strip()
            return f"T{number} {rest}" if rest else f"T{number}"
    return f"T{number} {clean}"


def _circular_diff(a: float, b: float) -> float:
    """Signed shortest distance (a - b) on a circular [0, 1) lap in [-0.5, 0.5)."""
    return ((a - b + 0.5) % 1.0) - 0.5


def _point_in_circular_window(p: float, s: float, e: float, pad: float = 0.006) -> bool:
    s_p = (s - pad) % 1.0
    e_p = (e + pad) % 1.0
    if s_p <= e_p:
        return s_p <= p <= e_p
    return p >= s_p or p <= e_p


def _extract_telemetry_anchors(ref_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """
    Extracts normalized lap-fraction positions (0..1) of genuine telemetry braking/speed minima
    and 2D geometric curvature peaks from the reference lap.
    """
    n = len(ref_df)
    dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    speed = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
    total_dist = max(float(dist[-1]), 1.0)
    step_m = max(float(np.median(np.diff(dist))) if n > 1 else GRID_STEP_M, 0.5)

    min_spacing_m = float(np.clip(total_dist * 0.025, 55.0, 110.0))
    min_spacing_pts = max(8, int(min_spacing_m / step_m))

    smooth_speed = gaussian_filter1d(speed, sigma=max(2.0, 10.0 / step_m))
    speed_peaks, _ = find_peaks(-smooth_speed, prominence=15.0, distance=min_spacing_pts)
    speed_pcts = (dist[speed_peaks] / total_dist).astype(np.float64)

    curv_list: list[float] = []
    geom = _compute_2d_curvature(ref_df, step_m)
    if geom is not None:
        theta, kappa = geom
        curv_peaks, _ = find_peaks(kappa, height=0.008, prominence=0.004, distance=min_spacing_pts)
        hw = max(4, int(24.0 / step_m))
        for cp in curv_peaks:
            cp_int = int(cp)
            lo = max(0, cp_int - hw)
            hi = min(n - 1, cp_int + hw)
            if abs(float(theta[hi] - theta[lo])) >= 0.35:
                curv_list.append(float(dist[cp_int] / total_dist))
    curv_pcts = np.array(curv_list, dtype=np.float64)
    return speed_pcts, curv_pcts


def _evaluate_candidate_fit(
    td: LovelyTrackData,
    speed_pcts: np.ndarray,
    curv_pcts: np.ndarray,
    shift_pct: float = 0.0,
) -> tuple[float, float]:
    """
    Measures how accurately an official track definition aligns with the reference lap's real
    speed minima & 2D curvature peaks under an optional circular start/finish `shift_pct`.
    Returns `(median_error_pct, speed_hit_ratio)`.
    """
    markers = np.array([(t.marker_pct + shift_pct) % 1.0 for t in td.turns], dtype=np.float64)
    if len(markers) == 0:
        return 0.5, 0.0

    def _nearest_abs_errors(anchors: np.ndarray) -> np.ndarray:
        if len(anchors) == 0:
            return np.array([], dtype=np.float64)
        # Vectorized circular distance matrix: shape (len(anchors), len(markers))
        diffs = ((anchors[:, None] - markers[None, :] + 0.5) % 1.0) - 0.5
        return np.min(np.abs(diffs), axis=1)

    spd_errs = _nearest_abs_errors(speed_pcts)
    crv_errs = _nearest_abs_errors(curv_pcts)

    # Speed minima are primary truth; curvature peaks reinforce fast corners & full-throttle bends
    if len(spd_errs) > 0 and len(crv_errs) > 0:
        # Weight speed minima 2x by repeating them alongside curvature errors in the median pool
        combined = np.concatenate([spd_errs, spd_errs, crv_errs])
        med_err = float(np.median(combined))
    elif len(spd_errs) > 0:
        med_err = float(np.median(spd_errs))
    elif len(crv_errs) > 0:
        med_err = float(np.median(crv_errs))
    else:
        med_err = 0.0

    if len(speed_pcts) > 0:
        hits = 0
        for p in speed_pcts:
            pf = float(p)
            if any(
                _point_in_circular_window(
                    pf,
                    (t.start_pct + shift_pct) % 1.0,
                    (t.end_pct + shift_pct) % 1.0,
                    pad=0.006,
                )
                for t in td.turns
            ):
                hits += 1
        hit_ratio = hits / float(len(speed_pcts))
    else:
        hit_ratio = 1.0

    return med_err, hit_ratio


def _estimate_start_finish_shift(
    td: LovelyTrackData,
    speed_pcts: np.ndarray,
    curv_pcts: np.ndarray,
) -> tuple[float, float, float, float, float]:
    """
    Checks whether a consistent global start/finish offset (e.g. GT7 Monza +2.6% vs F1/ACC) exists
    and returns `(chosen_shift, base_err, base_hit, final_err, final_hit)`.
    Only applies a shift if it dramatically reduces alignment error (by >=45% and down to <=1.5%).
    """
    base_err, base_hit = _evaluate_candidate_fit(td, speed_pcts, curv_pcts, shift_pct=0.0)
    if (len(speed_pcts) + len(curv_pcts)) < 4 or (base_err <= 0.008 and base_hit >= 0.85):
        return 0.0, base_err, base_hit, base_err, base_hit

    best_shift = 0.0
    best_err = base_err
    best_hit = base_hit

    # Coarse grid search over +-4.5% of lap distance (~+-250..315m)
    for s in np.linspace(-0.045, 0.045, 46):
        sf = float(s)
        err, hit = _evaluate_candidate_fit(td, speed_pcts, curv_pcts, shift_pct=sf)
        if (err < best_err - 1e-6) or (abs(err - best_err) <= 1e-6 and hit > best_hit):
            best_err, best_hit, best_shift = err, hit, sf

    # Fine refinement around best coarse shift (+-0.4% in 0.05% steps)
    for s in np.linspace(best_shift - 0.004, best_shift + 0.004, 17):
        sf = float(s)
        err, hit = _evaluate_candidate_fit(td, speed_pcts, curv_pcts, shift_pct=sf)
        if (err < best_err - 1e-6) or (abs(err - best_err) <= 1e-6 and hit > best_hit):
            best_err, best_hit, best_shift = err, hit, sf

    if (
        abs(best_shift) >= 0.006
        and best_err <= base_err * 0.55
        and best_err <= 0.012
        and best_hit >= base_hit
    ):
        return round(best_shift, 5), base_err, base_hit, best_err, best_hit

    return 0.0, base_err, base_hit, base_err, base_hit


def _select_best_official_track(
    ref_df: pd.DataFrame,
    candidates: list[LovelyTrackData],
) -> tuple[LovelyTrackData, float]:
    """
    Validates candidate official track files directly against the reference lap's speed minima
    and 2D curvature peaks so cross-sim start/finish mismatches (e.g. LMU Spa vs GT7/FIA Spa)
    never pick a shifted layout.
    """
    speed_pcts, curv_pcts = _extract_telemetry_anchors(ref_df)
    total_dist = max(float(ref_df["dist_m"].iloc[-1]), 1.0)

    if len(candidates) == 1:
        td = candidates[0]
        shift, *_ = _estimate_start_finish_shift(td, speed_pcts, curv_pcts)
        return td, shift

    if (len(speed_pcts) + len(curv_pcts)) < 3:
        # Not enough telemetry features (e.g. minimal unit test): prefer explicit FIA numbers, else first candidate
        for td in candidates:
            if td.has_explicit_numbers and len(td.turns) >= 4:
                return td, 0.0
        return candidates[0], 0.0

    best_td = candidates[0]
    best_shift = 0.0
    best_score = -1e9

    for idx, td in enumerate(candidates):
        if len(td.turns) < 2:
            continue
        shift, base_err, base_hit, final_err, final_hit = _estimate_start_finish_shift(
            td, speed_pcts, curv_pcts
        )
        score = (
            final_hit * 40.0
            + base_hit * 25.0
            - base_err * 900.0
            - final_err * 600.0
            + (6.0 if td.has_explicit_numbers else 0.0)
            + (4.0 if (total_dist > 4500.0 and len(td.turns) >= 12) else 0.0)
            - idx * 1.0
        )
        if score > best_score:
            best_score = score
            best_td = td
            best_shift = shift

    return best_td, best_shift


def _build_official_corners(
    ref_df: pd.DataFrame,
    td: LovelyTrackData,
    shift_pct: float = 0.0,
) -> list[CornerSegment]:
    """
    Stage 1: Builds 100% official circuit corner numbering & names from Lovely-Sim-Racing/lovely-track-data,
    applying any calibrated start/finish shift and anchoring each corner's braking zone & apex cleanly
    onto the reference lap telemetry without edge-clumping.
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
        m_pct = (turn.marker_pct + shift_pct) % 1.0
        span_before = max(0.004, (turn.marker_pct - turn.start_pct) % 1.0)
        span_after = max(0.004, (turn.end_pct - turn.marker_pct) % 1.0)
        # Guard against malformed wrapped spans
        if span_before > 0.15:
            span_before = 0.012
        if span_after > 0.15:
            span_after = 0.012

        s_pct = max(0.001, m_pct - span_before)
        e_pct = min(0.998, m_pct + span_after)
        if e_pct <= s_pct:
            e_pct = min(0.998, s_pct + 0.008)

        s_idx = int(np.clip(np.searchsorted(dist, s_pct * total_dist), 0, n - 3))
        e_idx = int(np.clip(np.searchsorted(dist, e_pct * total_dist), s_idx + 2, n - 1))
        m_idx = int(np.clip(np.searchsorted(dist, m_pct * total_dist), s_idx, e_idx))

        # Anchor apex ONLY to a genuine INTERIOR local speed minimum inside the official turn window.
        # Never snap to window boundary indices (0 or len-1), which previously caused adjacent pins to clump!
        win_spd = smooth_speed[s_idx : e_idx + 1]
        a_idx = m_idx
        if len(win_spd) >= 5:
            min_rel = int(np.argmin(win_spd))
            if 1 <= min_rel <= len(win_spd) - 2:
                left_drop = float(np.max(win_spd[: min_rel + 1]) - win_spd[min_rel])
                right_rise = float(np.max(win_spd[min_rel:]) - win_spd[min_rel])
                if left_drop >= 3.0 and right_rise >= 3.0 and max(left_drop, right_rise) >= 10.0:
                    a_idx = s_idx + min_rel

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

    # Keep chronological order along the lap even if a shift wrapped a turn near Start/Finish
    raw_items.sort(key=lambda item: (item[3], item[2]))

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
    candidates = lookup_lovely_track_candidates(
        game=game,
        track_id=track_id,
        track_name=track_name,
        track_length_m=total_dist,
        allow_network=allow_network,
        max_candidates=5,
    )
    valid_candidates = [td for td in candidates if len(td.turns) >= 2]
    if valid_candidates:
        best_td, shift_pct = _select_best_official_track(ref_df, valid_candidates)
        return _build_official_corners(ref_df, best_td, shift_pct=shift_pct)

    return _detect_corners_from_geometry_and_speed(ref_df, track_id=track_id, track_name=track_name)
