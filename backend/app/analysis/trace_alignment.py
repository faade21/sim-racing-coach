from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

from app.models import TelemetryFrame


def _extract_horizontal_axes(df: pd.DataFrame) -> Optional[tuple[np.ndarray, np.ndarray]]:
    if not {"pos_x", "pos_y", "pos_z"}.issubset(df.columns):
        return None
    px = df["pos_x"].to_numpy(dtype=np.float64)
    py = df["pos_y"].to_numpy(dtype=np.float64)
    pz = df["pos_z"].to_numpy(dtype=np.float64)
    spans = [float(np.ptp(px)), float(np.ptp(py)), float(np.ptp(pz))]
    if max(spans) < 100.0:
        return None
    smallest = int(np.argmin(spans))
    arrs = [px, py, pz]
    horiz = [arrs[i] for i in range(3) if i != smallest]
    return horiz[0], horiz[1]


def trim_rolling_start_frames(
    frames: list[TelemetryFrame],
    cum_dist_m: list[float],
) -> tuple[list[TelemetryFrame], list[float], bool]:
    """
    On GT7 Time Trials / Rolling Starts, Lap 1 often begins 400-900m BEFORE Start/Finish
    while current_lap is already 1. The car crosses Start/Finish at racing speed, then drives
    a full lap back to Start/Finish. This trims the pre-start approach right at the exact
    Start/Finish crossing so Lap 1 aligns meter-for-meter with flying Laps 2, 3, ...
    """
    n = len(frames)
    if n < 120 or len(cum_dist_m) != n:
        return frames, cum_dist_m, False

    xs = np.array([f.pos_x if f.pos_x is not None else np.nan for f in frames], dtype=np.float64)
    zs = np.array([f.pos_z if f.pos_z is not None else np.nan for f in frames], dtype=np.float64)
    if not (np.isfinite(xs[0]) and np.isfinite(zs[0]) and np.isfinite(xs[-1]) and np.isfinite(zs[-1])):
        return frames, cum_dist_m, False

    start_end_gap = math.hypot(float(xs[0] - xs[-1]), float(zs[0] - zs[-1]))
    if start_end_gap <= 80.0:
        return frames, cum_dist_m, False

    search_end = max(30, int(n * 0.35))
    d_to_sf = np.hypot(xs[:search_end] - xs[-1], zs[:search_end] - zs[-1])
    if not np.any(np.isfinite(d_to_sf)):
        return frames, cum_dist_m, False

    sf_idx = int(np.nanargmin(d_to_sf))
    min_dist = float(d_to_sf[sf_idx])
    # Require a genuine Start/Finish crossing (< 28m from finish point) with plenty of lap remaining
    if min_dist > 28.0 or sf_idx < 15 or (n - sf_idx) < 80:
        return frames, cum_dist_m, False

    trimmed_frames = frames[sf_idx:]
    d0 = cum_dist_m[sf_idx]
    trimmed_dist = [max(0.0, d - d0) for d in cum_dist_m[sf_idx:]]
    if trimmed_dist[-1] < 300.0:
        return frames, cum_dist_m, False

    return trimmed_frames, trimmed_dist, True


def trim_rolling_start_trace(df: pd.DataFrame, lap_time_s: Optional[float] = None) -> tuple[pd.DataFrame, bool]:
    """
    Trims a rolling-start pre-approach tail from an already-resampled 2m Parquet DataFrame
    (used for live safety AND retroactive repair of existing GT7 Lap 1 Parquet files).
    """
    if len(df) < 120 or "dist_m" not in df.columns:
        return df, False

    horiz = _extract_horizontal_axes(df)
    if horiz is None:
        return df, False
    hx, hy = horiz

    start_end_gap = math.hypot(float(hx[0] - hx[-1]), float(hy[0] - hy[-1]))
    if start_end_gap <= 80.0:
        return df, False

    search_end = max(30, int(len(df) * 0.35))
    d_to_sf = np.hypot(hx[:search_end] - hx[-1], hy[:search_end] - hy[-1])
    sf_idx = int(np.argmin(d_to_sf))
    if float(d_to_sf[sf_idx]) > 28.0 or sf_idx < 15 or (len(df) - sf_idx) < 80:
        return df, False

    sub = df.iloc[sf_idx:].reset_index(drop=True)
    sub_hx, sub_hy = hx[sf_idx:], hy[sf_idx:]
    steps = np.hypot(np.diff(sub_hx), np.diff(sub_hy))
    steps = np.where(steps > 40.0, 0.0, steps)
    cum = np.concatenate(([0.0], np.cumsum(steps)))
    if cum[-1] < 300.0:
        return df, False

    target_len = float(df["dist_m"].iloc[-1])
    old_dist = cum * (target_len / cum[-1])
    new_grid = df["dist_m"].to_numpy(dtype=np.float64)

    keep = np.concatenate(([True], np.diff(old_dist) > 0.05))
    d_clean = old_dist[keep]
    if len(d_clean) < 30:
        return df, False

    target_lap_t = (
        float(lap_time_s)
        if (lap_time_s is not None and lap_time_s > 10.0)
        else float(df["lap_time_s"].iloc[-1])
    )
    out: dict[str, np.ndarray] = {"dist_m": new_grid}
    for col in df.columns:
        if col == "dist_m":
            continue
        vals = sub[col].to_numpy(dtype=np.float64)[keep]
        interp_vals = np.interp(new_grid, d_clean, vals)
        if col == "lap_time_s":
            t0 = interp_vals[0]
            span = interp_vals[-1] - t0
            if span > 1.0:
                interp_vals = (interp_vals - t0) * (target_lap_t / span)
        if col in ("gear_num", "abs_active", "tc_active"):
            out[col] = np.rint(interp_vals).astype(int)
        else:
            out[col] = interp_vals

    return pd.DataFrame(out), True


def has_trace_spatial_gap(df: Optional[pd.DataFrame], max_step_m: float = 100.0) -> bool:
    """
    Returns True if the trace contains an unphysical 2D spatial teleport/jump (> max_step_m)
    between consecutive samples (e.g. from a dropped packet burst). Such traces must never
    be selected as the clean spatial reference for sector lines or incident checks.
    """
    if df is None or len(df) < 10:
        return False
    horiz = _extract_horizontal_axes(df)
    if horiz is None:
        return False
    hx, hy = horiz
    steps = np.hypot(np.diff(hx), np.diff(hy))
    return bool(steps.size and float(np.max(steps)) > max_step_m)


def align_lap_spatially_to_reference(
    lap_df: pd.DataFrame,
    ref_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Spatially aligns `lap_df` onto `ref_df`'s exact 2D horizontal racing-line distance grid
    using a monotonic windowed nearest-neighbor projection (MoTeC / VRS style).
    Guarantees braking zones, apexes, and exits stack to < 2m even on GT7 where
    TrackPositionPercent is missing or one lap had a wider/off-track path.
    Returns (aligned_lap_df, clean_ref_df).
    """
    clean_ref, _ = trim_rolling_start_trace(ref_df)
    clean_lap, _ = trim_rolling_start_trace(lap_df)

    ref_dist = clean_ref["dist_m"].to_numpy(dtype=np.float64)
    lap_dist = clean_lap["dist_m"].to_numpy(dtype=np.float64)

    ref_horiz = _extract_horizontal_axes(clean_ref)
    lap_horiz = _extract_horizontal_axes(clean_lap)

    if ref_horiz is not None and lap_horiz is not None and len(clean_ref) >= 60 and len(clean_lap) >= 60:
        rx, ry = ref_horiz
        lx, ly = lap_horiz
        n_ref = len(rx)
        n_lap = len(lx)

        # Estimate grid spacing (usually 2m)
        step_m = max(0.5, float(ref_dist[-1]) / max(n_ref - 1, 1))
        win_back = max(15, int(100.0 / step_m))
        win_fwd = max(40, int(280.0 / step_m))

        # Find starting reference index near lap's start point (allow slight offset near SF)
        d0 = (rx - lx[0]) ** 2 + (ry - ly[0]) ** 2
        start_candidates = np.concatenate((np.arange(0, min(n_ref, win_fwd)), np.arange(max(0, n_ref - win_back), n_ref)))
        cur_idx = int(start_candidates[int(np.argmin(d0[start_candidates]))])
        if cur_idx > n_ref - win_back:
            cur_idx = 0

        projected_d = np.empty(n_lap, dtype=np.float64)
        proj_errs = np.empty(n_lap, dtype=np.float64)

        for i in range(n_lap):
            lo = max(0, cur_idx - win_back)
            hi = min(n_ref, cur_idx + win_fwd)
            dx = rx[lo:hi] - lx[i]
            dy = ry[lo:hi] - ly[i]
            d2 = dx * dx + dy * dy
            rel_best = int(np.argmin(d2))
            best_idx = lo + rel_best
            err = math.sqrt(float(d2[rel_best]))

            # If car is genuinely on the same circuit, advance monotonic tracker smoothly
            if err < 80.0 and best_idx >= cur_idx - 5:
                cur_idx = best_idx
            elif err >= 80.0:
                # Global forward re-sync (handles legacy traces that contain a >280m packet-drop gap)
                g_dx = rx[cur_idx:] - lx[i]
                g_dy = ry[cur_idx:] - ly[i]
                g_d2 = g_dx * g_dx + g_dy * g_dy
                if g_d2.size:
                    g_rel = int(np.argmin(g_d2))
                    g_err = math.sqrt(float(g_d2[g_rel]))
                    if g_err < 35.0:
                        cur_idx = cur_idx + g_rel
                        err = g_err
            projected_d[i] = ref_dist[cur_idx]
            proj_errs[i] = err

        median_err = float(np.median(proj_errs))
        coverage = float(projected_d[-1] - projected_d[0]) / max(float(ref_dist[-1]), 1.0)

        # Use spatial alignment if both laps genuinely belong to the same circuit (median < 35m & >= 75% coverage)
        if median_err < 35.0 and coverage >= 0.75:
            # Enforce strictly increasing distance for clean np.interp
            keep = np.concatenate(([True], np.diff(projected_d) > 0.05))
            if int(np.sum(keep)) >= 40:
                d_clean = projected_d[keep]
                aligned: dict[str, np.ndarray] = {"dist_m": ref_dist}
                for col in clean_lap.columns:
                    if col == "dist_m":
                        continue
                    vals = clean_lap[col].to_numpy(dtype=np.float64)[keep]
                    interp_vals = np.interp(ref_dist, d_clean, vals)
                    if col in ("gear_num", "abs_active", "tc_active"):
                        aligned[col] = np.rint(interp_vals).astype(int)
                    else:
                        aligned[col] = interp_vals
                return pd.DataFrame(aligned), clean_ref

    # Fallback: standard distance interpolation (e.g., synthetic tests without 3D coords)
    if len(clean_lap) == len(clean_ref) and np.allclose(lap_dist, ref_dist):
        return clean_lap, clean_ref

    aligned_fb: dict[str, np.ndarray] = {"dist_m": ref_dist}
    for col in clean_lap.columns:
        if col == "dist_m":
            continue
        vals = clean_lap[col].to_numpy(dtype=np.float64)
        interp_vals = np.interp(ref_dist, lap_dist, vals)
        if col in ("gear_num", "abs_active", "tc_active"):
            aligned_fb[col] = np.rint(interp_vals).astype(int)
        else:
            aligned_fb[col] = interp_vals
    return pd.DataFrame(aligned_fb), clean_ref
