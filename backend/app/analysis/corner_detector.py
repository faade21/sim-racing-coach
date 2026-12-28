from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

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


def detect_corners(ref_df: pd.DataFrame, track_id: str = "", track_name: str = "") -> list[CornerSegment]:
    """
    Automatically segments a reference lap into corners (braking zone -> apex -> exit)
    using speed minima prominence and braking/throttle transitions.
    Works across ACC, iRacing, LMU, and GT7 without requiring hand-crafted track maps.
    """
    n = len(ref_df)
    if n < 60:
        return []

    dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    speed = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
    brake = ref_df["brake"].to_numpy(dtype=np.float64)
    throttle = ref_df["throttle"].to_numpy(dtype=np.float64)

    step_m = float(np.median(np.diff(dist))) if n > 1 else GRID_STEP_M
    step_m = max(step_m, 0.5)

    smooth_speed = gaussian_filter1d(speed, sigma=max(2.0, 12.0 / step_m))
    min_spacing = max(10, int(180.0 / step_m))
    apex_indices, _ = find_peaks(-smooth_speed, prominence=18.0, distance=min_spacing)

    if len(apex_indices) == 0:
        return []

    max_pre_steps = int(260.0 / step_m)
    max_post_steps = int(220.0 / step_m)
    brake_margin_steps = int(45.0 / step_m)

    raw_segments: list[tuple[int, int, int]] = []
    for apex_idx in apex_indices:
        apex_idx = int(apex_idx)
        # Find entry start: trace back to braking onset or speed peak
        search_start = max(0, apex_idx - max_pre_steps)
        brake_window = brake[search_start : apex_idx + 1]
        brake_on = np.where(brake_window > 8.0)[0]
        if len(brake_on) > 0:
            start_idx = max(0, search_start + int(brake_on[0]) - brake_margin_steps)
        else:
            # Lift-off / fast corner without heavy braking: find local entry speed peak
            entry_peak_rel = int(np.argmax(smooth_speed[search_start : apex_idx + 1]))
            start_idx = max(0, search_start + entry_peak_rel - int(20.0 / step_m))

        # Find exit end: where throttle stabilizes >85% after apex
        search_end = min(n - 1, apex_idx + max_post_steps)
        post_throttle = throttle[apex_idx : search_end + 1]
        full_idx = np.where(post_throttle >= 85.0)[0]
        if len(full_idx) > 0:
            end_idx = min(n - 1, apex_idx + int(full_idx[0]) + int(45.0 / step_m))
        else:
            end_idx = search_end

        raw_segments.append((start_idx, apex_idx, end_idx))

    # Prevent adjacent corner segments from overlapping
    total_dist = max(float(dist[-1]), 1.0)
    used_names: set[str] = set()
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
        apex_pct = float(dist[a_idx]) / total_dist
        cname = lookup_corner_name(track_id, track_name, apex_pct, c_num, used_names=used_names)
        cleaned.append(
            CornerSegment(
                corner_index=c_num,
                name=cname,
                start_idx=s_idx,
                apex_idx=a_idx,
                end_idx=max(e_idx, a_idx + 5),
                start_m=round(float(dist[s_idx]), 1),
                apex_m=round(float(dist[a_idx]), 1),
                end_m=round(float(dist[min(n - 1, max(e_idx, a_idx + 5))]), 1),
            )
        )

    return cleaned
