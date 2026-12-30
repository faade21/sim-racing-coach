from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from app.config import normalize_language, settings
from app.models import LapSummary, SectorSplit, SectorSummary

# Real FIA / circuit sector split fractions (end of S1, end of S2) for popular tracks.
# Any unlisted track falls back cleanly to exact 1/3 and 2/3 distance splits.
TRACK_SECTOR_SPLITS: list[tuple[tuple[str, ...], tuple[float, float]]] = [
    (("spa", "francorchamps"), (0.315, 0.725)),
    (("monza",), (0.345, 0.680)),
    (("imola", "enzo e dino"), (0.320, 0.650)),
    (("silverstone",), (0.305, 0.675)),
    (("red_bull", "redbull", "spielberg"), (0.300, 0.685)),
    (("nurburgring", "nuerburgring"), (0.335, 0.675)),
    (("suzuka",), (0.320, 0.695)),
    (("le_mans", "lemans", "sarthe"), (0.315, 0.670)),
    (("interlagos", "sao paulo"), (0.295, 0.705)),
    (("brands_hatch", "brands hatch"), (0.310, 0.665)),
    (("mount_panorama", "bathurst"), (0.340, 0.685)),
    (("laguna", "seca"), (0.330, 0.665)),
    (("watkins", "glen"), (0.335, 0.670)),
    (("fuji",), (0.315, 0.670)),
    (("barcelona", "catalunya"), (0.325, 0.675)),
    (("kyalami",), (0.330, 0.665)),
    (("zandvoort",), (0.330, 0.670)),
    (("daytona",), (0.335, 0.675)),
]


def lookup_sector_splits(track_id: str, track_name: str, game: str = "") -> tuple[float, float]:
    # Prefer locally cached official sector markers from lovely-track-data when present (0ms, no network)
    try:
        from app.analysis.lovely_track_data import lookup_lovely_track_data

        official = lookup_lovely_track_data(
            game=game,
            track_id=track_id,
            track_name=track_name,
            allow_network=False,
        )
        if official is not None and official.sector_splits is not None:
            return official.sector_splits
    except Exception:
        pass

    haystack = f"{track_id} {track_name}".lower()
    for aliases, splits in TRACK_SECTOR_SPLITS:
        if any(alias in haystack for alias in aliases):
            return splits
    return (1.0 / 3.0, 2.0 / 3.0)


def resolve_lap_sectors(
    df: Optional[pd.DataFrame],
    lap_time_s: float,
    raw_s1: Optional[float],
    raw_s2: Optional[float],
    raw_s3: Optional[float],
    track_id: str = "",
    track_name: str = "",
    force_trace: bool = False,
    ref_df: Optional[pd.DataFrame] = None,
) -> tuple[Optional[float], Optional[float], Optional[float], str]:
    """
    Returns (s1_s, s2_s, s3_s, source) where source is 'sim' or 'trace' (or '').
    Uses official SimHub S1/S2/S3 when all three are present and plausibly sum to lap_time_s
    (unless force_trace=True, e.g. for GT7 which never transmits native S1/S2/S3 splits);
    otherwise computes exact virtual sectors from the 2m Parquet trace.
    When `ref_df` is provided, S1/S2 splits are measured at the exact physical 2D timing-line
    coordinates of `ref_df` (eliminating GT7 distance-drift jitter across laps!).
    """
    if (
        not force_trace
        and raw_s1 is not None
        and raw_s2 is not None
        and raw_s3 is not None
        and raw_s1 >= 5.0
        and raw_s2 >= 5.0
        and raw_s3 >= 5.0
    ):
        total = raw_s1 + raw_s2 + raw_s3
        tol = max(1.5, lap_time_s * 0.025)
        if abs(total - lap_time_s) <= tol:
            return (round(float(raw_s1), 3), round(float(raw_s2), 3), round(float(raw_s3), 3), "sim")

    if df is None or len(df) < 30 or "dist_m" not in df.columns or "lap_time_s" not in df.columns:
        return (None, None, None, "")

    dist = df["dist_m"].to_numpy(dtype=np.float64)
    lap_t = df["lap_time_s"].to_numpy(dtype=np.float64)
    total_dist = float(dist[-1])
    t_end = float(lap_t[-1])
    if total_dist < 300.0 or t_end < 10.0:
        return (None, None, None, "")

    # Strip GT7 / SimHub PAUSE wall-clock jumps from lap_t while preserving genuine stops/pitboxes:
    # When the player presses Pause at racing speed (>= 25 km/h), wall-clock dt jumps by several
    # seconds across a single 2m grid step while speed stays high. Replacing only those high-speed
    # pause spikes with physical ds/v keeps S1/S2/S3 exact to ±0.05s AND keeps real pit/spin waits!
    if "speed_kmh" in df.columns and len(lap_t) >= 10:
        dt = np.diff(lap_t)
        ds = np.maximum(np.diff(dist), 0.1)
        spd = df["speed_kmh"].to_numpy(dtype=np.float64)
        v_mps = np.maximum(0.5 * (spd[:-1] + spd[1:]) / 3.6, 5.0)
        min_step_kmh = np.minimum(spd[:-1], spd[1:])
        phys_dt = ds / v_mps
        # A true pause spike: dt > 1.2s AND > 6x physics time while car was moving >= 25 km/h
        pause_mask = (dt > 1.2) & (dt > phys_dt * 6.0) & (min_step_kmh >= 25.0)
        if np.any(pause_mask):
            dt_clean = np.where(pause_mask, phys_dt, np.maximum(dt, 0.0))
            lap_t = np.concatenate(([0.0], np.cumsum(dt_clean)))
            t_end = float(lap_t[-1])
            if t_end < 10.0:
                return (None, None, None, "")

    # Scale trace time so s1 + s2 + s3 == lap_time_s cleanly
    scale = (lap_time_s / t_end) if (lap_time_s > 10.0 and t_end > 10.0) else 1.0
    t_norm = lap_t * scale

    f1, f2 = lookup_sector_splits(track_id, track_name)
    t1 = float(np.interp(total_dist * f1, dist, t_norm))
    t2 = float(np.interp(total_dist * f2, dist, t_norm))

    # FIA-style spatial timing lines: snap S1 & S2 to exact physical (x, z) crossing on ref_df!
    if ref_df is not None and len(ref_df) >= 50 and "dist_m" in ref_df.columns:
        ref_xy = _horizontal_coords(ref_df)
        lap_xy = _horizontal_coords(df)
        if ref_xy is not None and lap_xy is not None:
            r_dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
            r_len = float(r_dist[-1])
            if r_len > 300.0:
                rx1 = float(np.interp(r_len * f1, r_dist, ref_xy[0]))
                ry1 = float(np.interp(r_len * f1, r_dist, ref_xy[1]))
                rx2 = float(np.interp(r_len * f2, r_dist, ref_xy[0]))
                ry2 = float(np.interp(r_len * f2, r_dist, ref_xy[1]))

                n = len(dist)
                # Search inside reasonable windows around expected fractions so hairpins/crossovers never alias
                lo1, hi1 = max(1, int(n * max(0.10, f1 - 0.16))), min(n - 1, int(n * min(0.65, f1 + 0.16)))
                lo2, hi2 = max(lo1 + 10, int(n * max(0.40, f2 - 0.16))), min(n - 1, int(n * min(0.92, f2 + 0.16)))
                if hi1 > lo1 + 5 and hi2 > lo2 + 5:
                    d1 = np.hypot(lap_xy[0][lo1:hi1] - rx1, lap_xy[1][lo1:hi1] - ry1)
                    d2 = np.hypot(lap_xy[0][lo2:hi2] - rx2, lap_xy[1][lo2:hi2] - ry2)
                    i1 = lo1 + int(np.argmin(d1))
                    i2 = lo2 + int(np.argmin(d2))
                    if float(d1[i1 - lo1]) < 45.0 and float(d2[i2 - lo2]) < 45.0 and i2 > i1 + 5:
                        t1 = float(t_norm[i1])
                        t2 = float(t_norm[i2])

    t3 = lap_time_s if lap_time_s > 10.0 else float(t_norm[-1])

    s1 = max(0.0, t1)
    s2 = max(0.0, t2 - t1)
    s3 = max(0.0, t3 - t2)
    if s1 < 3.0 or s2 < 3.0 or s3 < 3.0:
        return (None, None, None, "")

    return (round(s1, 3), round(s2, 3), round(s3, 3), "trace")


def _horizontal_coords(df: pd.DataFrame) -> Optional[tuple[np.ndarray, np.ndarray]]:
    if not {"pos_x", "pos_y", "pos_z"}.issubset(df.columns):
        return None
    px = df["pos_x"].to_numpy(dtype=np.float64)
    py = df["pos_y"].to_numpy(dtype=np.float64)
    pz = df["pos_z"].to_numpy(dtype=np.float64)
    spans = [float(np.ptp(px)), float(np.ptp(py)), float(np.ptp(pz))]
    if max(spans) < 50.0:
        return None
    smallest = int(np.argmin(spans))
    arrs = [px, py, pz]
    horiz = [arrs[i] for i in range(3) if i != smallest]
    return horiz[0], horiz[1]


def _nearest_curve_deviation(
    lap_x: np.ndarray,
    lap_y: np.ndarray,
    ref_x: np.ndarray,
    ref_y: np.ndarray,
) -> np.ndarray:
    """
    Computes true lateral distance from each lap (x, y) point to the nearest point on the
    reference track polyline (robust against GT7 longitudinal dist_m drift of 50-100m!).
    Uses a downsampled reference polyline (~400 pts) for <2ms vectorized speed.
    """
    stride = max(1, len(ref_x) // 450)
    rx = ref_x[::stride]
    ry = ref_y[::stride]
    # Chunked broadcast to keep peak memory tiny
    out = np.empty(len(lap_x), dtype=np.float64)
    chunk = 256
    for i in range(0, len(lap_x), chunk):
        lx = lap_x[i : i + chunk, None]
        ly = lap_y[i : i + chunk, None]
        d2 = (lx - rx[None, :]) ** 2 + (ly - ry[None, :]) ** 2
        out[i : i + chunk] = np.sqrt(np.min(d2, axis=1))
    return out


def _has_pit_limiter_plateau(seg_speed: np.ndarray, *, min_points: int = 35) -> tuple[bool, float]:
    """
    Distinguishes a genuine constant-speed pit-lane limiter plateau (~50-85 km/h sustained
    over >= 70m with low speed variance) from a spin/recovery acceleration near Start/Finish
    (e.g. accelerating 34 -> 55 -> 145 km/h after spinning across the line!).
    """
    if len(seg_speed) < min_points:
        return (False, 0.0)
    # Never classify a segment containing a near-stop / spin as a clean limiter plateau
    if float(np.min(seg_speed)) < 26.0:
        return (False, 0.0)
    in_band = seg_speed[(seg_speed >= 42.0) & (seg_speed <= 88.0)]
    if len(in_band) < min_points:
        return (False, 0.0)
    ratio = len(in_band) / float(len(seg_speed))
    if ratio < 0.45:
        return (False, 0.0)
    q25, q50, q75 = np.percentile(in_band, [25.0, 50.0, 75.0])
    iqr = float(q75 - q25)
    # Real pit limiter holds a flat speed plateau (IQR <= 7 km/h), unlike rapid acceleration out of a spin
    if iqr > 7.5:
        return (False, 0.0)
    return (True, float(q50))


def _find_computer_pit_limiter_segment(
    dist: np.ndarray,
    speed: np.ndarray,
    lat_dev: Optional[np.ndarray],
    *,
    win_pts: int = 10,
    min_run_pts: int = 60,
) -> Optional[tuple[float, float, float, Optional[float]]]:
    """
    Track-agnostic detector for a computer-controlled pit-lane speed limiter anywhere on the lap
    (including mid-lap pit lanes like Eiger Nordwand AND Lap 1 before any reference lap exists!).
    - With reference trace (lat_dev): >= 120m continuous flat speed (45-88 km/h, spread <= 1.8 km/h)
      with at least 75% of the plateau >= 10m laterally off the reference racing line.
    - Without reference trace (Lap 1): stricter laser-flat speed check (>= 110m, spread <= 0.9 km/h)
      which only a computer speed limiter can maintain.
    Returns (start_dist_m, end_dist_m, mean_speed_kmh, median_dev_m_or_None) or None.
    """
    n = len(speed)
    has_lat = lat_dev is not None and len(lat_dev) == n
    req_run = min_run_pts if has_lat else max(55, min_run_pts - 5)
    max_spread = 1.8 if has_lat else 0.9
    if n < req_run + win_pts or len(dist) != n:
        return None

    best_run = 0
    best_start = 0
    best_end = 0
    cur_run = 0
    cur_start = 0

    for i in range(n - win_pts + 1):
        w = speed[i : i + win_pts]
        w_mean = float(np.mean(w))
        if 45.0 <= w_mean <= 88.0 and float(np.max(w) - np.min(w)) <= max_spread:
            if cur_run == 0:
                cur_start = i
            cur_run += 1
            if cur_run > best_run:
                best_run = cur_run
                best_start = cur_start
                best_end = i + win_pts - 1
        else:
            cur_run = 0

    if best_run < req_run:
        return None

    seg_speed = speed[best_start : best_end + 1]
    if float(np.min(seg_speed)) < 26.0:
        return None

    med_dev: Optional[float] = None
    if has_lat and lat_dev is not None:
        seg_dev = lat_dev[best_start : best_end + 1]
        q25_dev = float(np.percentile(seg_dev, 25.0))
        med_dev = float(np.median(seg_dev))
        if q25_dev < 10.0 or med_dev < 12.0:
            return None

    return (
        float(dist[best_start]),
        float(dist[best_end]),
        float(np.mean(seg_speed)),
        med_dev,
    )


def detect_lap_incident(
    df: Optional[pd.DataFrame],
    *,
    lap_number: int,
    lap_time_s: float,
    is_outlap: bool,
    is_inlap: bool,
    ref_df: Optional[pd.DataFrame] = None,
    session_median_lap_s: Optional[float] = None,
    sector_times: Optional[tuple[Optional[float], Optional[float], Optional[float]]] = None,
    session_best_sectors: Optional[tuple[Optional[float], Optional[float], Optional[float]]] = None,
    fuel_used: Optional[float] = None,
    session_has_fuel_burn: Optional[bool] = None,
    refueled_in_lap: bool = False,
    lang: Optional[str] = None,
) -> tuple[str, str, bool, bool]:
    """
    Detects pit laps, spins/stops, off-track excursions, and single-sector outliers
    directly from the 2-meter telemetry trace + sector splits.
    Returns (incident_tag, incident_detail, detected_outlap, detected_inlap).
    """
    is_de = normalize_language(lang or settings.get_language()) == "de"

    if is_inlap and is_outlap:
        return ("pit_stop", "Boxendurchfahrt (Box In/Out)" if is_de else "Pit-lane drive-through (Pit In/Out)", True, True)
    if is_inlap:
        return ("pit_in", "Boxeneinfahrt (Inlap)" if is_de else "Pit entry (In-lap)", False, True)
    if is_outlap:
        return ("pit_out", "Boxenausfahrt (Outlap)" if is_de else "Pit exit (Out-lap)", True, False)

    # Heuristic pit-in / pit-out detection (vital for GT7 where IsInPitLane is not transmitted!)
    if df is not None and len(df) >= 50 and "speed_kmh" in df.columns and "dist_m" in df.columns:
        dist = df["dist_m"].to_numpy(dtype=np.float64)
        speed = df["speed_kmh"].to_numpy(dtype=np.float64)
        total_dist = float(dist[-1]) if len(dist) else 0.0

        # 1. Genuine GT7 refuel / pit-stop signature:
        # ONLY trigger when fuel actually increased in the lap OR when the session genuinely burns fuel
        # (prevents false pit-stops in Practice / Kart / Time Trial where fuel_used == 0.0 on EVERY lap!).
        # Note: Default session_has_fuel_burn=None preserves explicit caller behavior when fuel_used==0.0 is passed
        # directly in targeted unit tests, while db.py & lap_slicer.py always pass an explicit boolean!
        fuel_refuel_confirmed = refueled_in_lap or (
            lap_number >= 2
            and fuel_used is not None
            and fuel_used <= 0.05
            and (session_has_fuel_burn is not False)
        )
        if fuel_refuel_confirmed:
            if (
                sector_times is not None
                and session_best_sectors is not None
                and sector_times[2] is not None
                and session_best_sectors[2] is not None
                and (sector_times[2] - session_best_sectors[2]) >= 8.0
            ):
                s3_d = sector_times[2] - session_best_sectors[2]
                return (
                    "pit_in",
                    f"Boxenstopp / Inlap erkannt (S3 +{s3_d:.1f}s & Nachtanken)"
                    if is_de
                    else f"Pit stop / in-lap detected (S3 +{s3_d:.1f}s & refueling)",
                    False,
                    True,
                )
            if (
                sector_times is not None
                and session_best_sectors is not None
                and sector_times[0] is not None
                and session_best_sectors[0] is not None
                and (sector_times[0] - session_best_sectors[0]) >= 8.0
            ):
                s1_d = sector_times[0] - session_best_sectors[0]
                return (
                    "pit_out",
                    f"Boxenstopp / Outlap erkannt (S1 +{s1_d:.1f}s & Nachtanken)"
                    if is_de
                    else f"Pit stop / out-lap detected (S1 +{s1_d:.1f}s & refueling)",
                    True,
                    False,
                )
            if session_median_lap_s is not None and lap_time_s >= session_median_lap_s + 8.0:
                lap_d = lap_time_s - session_median_lap_s
                return (
                    "pit_in",
                    f"Boxenstopp erkannt (+{lap_d:.1f}s & Nachtanken)"
                    if is_de
                    else f"Pit stop detected (+{lap_d:.1f}s & refueling)",
                    False,
                    True,
                )

        # 2. Sustained constant pit-limiter plateau near Start/Finish (without a spin/stop!)
        if total_dist > 1000.0 and session_median_lap_s is not None and lap_time_s >= session_median_lap_s + 4.5:
            tail_mask = dist >= total_dist * 0.88
            tail_speed = speed[tail_mask]
            tail_ok, tail_med = _has_pit_limiter_plateau(tail_speed)
            if tail_ok and float(np.median(tail_speed[-15:])) <= 86.0:
                return (
                    "pit_in",
                    f"Boxeneinfahrt erkannt (Pit-Limiter ~{tail_med:.0f} km/h)"
                    if is_de
                    else f"Pit entry detected (pit limiter ~{tail_med:.0f} km/h)",
                    False,
                    True,
                )

            head_mask = dist <= total_dist * 0.12
            head_speed = speed[head_mask]
            if lap_number >= 2:
                head_ok, head_med = _has_pit_limiter_plateau(head_speed)
                if head_ok and float(np.median(head_speed[:15])) <= 86.0:
                    return (
                        "pit_out",
                        f"Boxenausfahrt erkannt (Pit-Limiter ~{head_med:.0f} km/h)"
                        if is_de
                        else f"Pit exit detected (pit limiter ~{head_med:.0f} km/h)",
                        True,
                        False,
                    )

        # Precompute lateral deviation to reference racing line (reused for pit-lane & off-track checks)
        lat_dev: Optional[np.ndarray] = None
        if ref_df is not None and len(ref_df) >= 50 and total_dist > 500.0:
            lap_xy = _horizontal_coords(df)
            ref_xy = _horizontal_coords(ref_df)
            if lap_xy is not None and ref_xy is not None:
                lat_dev = _nearest_curve_deviation(lap_xy[0], lap_xy[1], ref_xy[0], ref_xy[1])

        # 2b. Track-agnostic computer Pit-Limiter plateau (works anywhere on track AND on Lap 1 without ref_df!)
        if total_dist > 500.0:
            pit_seg = _find_computer_pit_limiter_segment(dist, speed, lat_dev)
            if pit_seg is not None:
                seg_start, seg_end, seg_v, seg_dev = pit_seg
                seg_len = max(0.0, seg_end - seg_start)
                start_frac = seg_start / total_dist
                end_frac = seg_end / total_dist
                dev_suffix = (
                    (f", {seg_dev:.0f} m neben Strecke" if is_de else f", {seg_dev:.0f} m off track")
                    if seg_dev is not None
                    else ""
                )
                if start_frac <= 0.15 and end_frac < 0.75:
                    return (
                        "pit_out",
                        f"Boxenausfahrt erkannt (Pit-Limiter ~{seg_v:.0f} km/h über {seg_len:.0f} m{dev_suffix})"
                        if is_de
                        else f"Pit exit detected (pit limiter ~{seg_v:.0f} km/h over {seg_len:.0f} m{dev_suffix})",
                        True,
                        False,
                    )
                if end_frac >= 0.85 and start_frac > 0.25:
                    return (
                        "pit_in",
                        f"Boxeneinfahrt erkannt (Pit-Limiter ~{seg_v:.0f} km/h über {seg_len:.0f} m{dev_suffix})"
                        if is_de
                        else f"Pit entry detected (pit limiter ~{seg_v:.0f} km/h over {seg_len:.0f} m{dev_suffix})",
                        False,
                        True,
                    )
                mid_d = 0.5 * (seg_start + seg_end)
                return (
                    "pit_stop",
                    f"Boxendurchfahrt erkannt (Pit-Limiter ~{seg_v:.0f} km/h über {seg_len:.0f} m bei {mid_d:.0f} m)"
                    if is_de
                    else f"Pit drive-through detected (pit limiter ~{seg_v:.0f} km/h over {seg_len:.0f} m at {mid_d:.0f} m)",
                    True,
                    True,
                )

        # 2c. Parallel pit-lane geometry near Start/Finish (works even before limiter engages, e.g. Spa entry)
        if lat_dev is not None and "speed_kmh" in ref_df.columns:
            ref_speed_arr = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
            tail_mask = dist >= total_dist * 0.88
            tail_speed = speed[tail_mask]
            tail_dev = lat_dev[tail_mask]
            if len(tail_speed) >= 20 and float(np.min(tail_speed)) >= 26.0:
                end_dev = float(np.median(lat_dev[-20:]))
                end_speed = float(np.median(speed[-15:]))
                ref_end_speed = float(np.median(ref_speed_arr[-15:]))
                if (
                    float(np.max(tail_dev)) >= 14.0
                    and end_dev >= 10.0
                    and end_speed <= 105.0
                    and (ref_end_speed - end_speed) >= 35.0
                ):
                    return (
                        "pit_in",
                        f"Boxeneinfahrt erkannt (Boxengasse ~{end_speed:.0f} km/h, {end_dev:.0f} m neben Strecke)"
                        if is_de
                        else f"Pit entry detected (pit lane ~{end_speed:.0f} km/h, {end_dev:.0f} m off track)",
                        False,
                        True,
                    )

            if lap_number >= 2:
                head_mask = dist <= total_dist * 0.12
                head_speed = speed[head_mask]
                if len(head_speed) >= 20 and float(np.min(head_speed)) >= 26.0:
                    start_dev = float(np.median(lat_dev[:20]))
                    start_speed = float(np.median(speed[:15]))
                    ref_start_speed = float(np.median(ref_speed_arr[:15]))
                    if (
                        start_dev >= 13.0
                        and start_speed <= 100.0
                        and (ref_start_speed - start_speed) >= 50.0
                    ):
                        return (
                            "pit_out",
                            f"Boxenausfahrt erkannt (Boxengasse ~{start_speed:.0f} km/h, {start_dev:.0f} m neben Strecke)"
                            if is_de
                            else f"Pit exit detected (pit lane ~{start_speed:.0f} km/h, {start_dev:.0f} m off track)",
                            True,
                            False,
                        )

        # 3. Mid-lap spin / near-stop detection (exclude first 8% on Lap 1 standing starts)
        lo_frac = 0.08 if lap_number <= 1 else 0.02
        hi_frac = 0.99
        mid_mask = (dist >= total_dist * lo_frac) & (dist <= total_dist * hi_frac)
        mid_speed = speed[mid_mask]
        mid_dist = dist[mid_mask]
        if len(mid_speed) >= 20:
            min_idx = int(np.argmin(mid_speed))
            min_v = float(mid_speed[min_idx])
            min_d = float(mid_dist[min_idx])
            if min_v < 26.0:
                return (
                    "spin",
                    f"Dreher / Beinahe-Stillstand bei {min_d:.0f} m ({min_v:.0f} km/h)"
                    if is_de
                    else f"Spin / near-stop at {min_d:.0f} m ({min_v:.0f} km/h)",
                    False,
                    False,
                )

        # Off-track / gravel excursion via true perpendicular distance to reference racing line
        if lat_dev is not None:
            mid_dev = lat_dev[mid_mask]
            if len(mid_dev) >= 20:
                # Require at least 12 grid points (~24m) > 16m off the reference track curve
                # AND either >=22m excursion or slower-than-median lap (avoids false positives on fast kerb cuts!)
                over_16 = int(np.sum(mid_dev > 16.0))
                max_dev = float(np.max(mid_dev))
                slow_lap = session_median_lap_s is None or lap_time_s >= session_median_lap_s + 1.0
                if over_16 >= 12 and (max_dev >= 22.0 or (max_dev >= 18.0 and slow_lap)):
                    dev_idx = int(np.argmax(mid_dev))
                    dev_d = float(mid_dist[dev_idx])
                    return (
                        "off_track",
                        f"Abflug / starke Linienabweichung bei {dev_d:.0f} m ({max_dev:.0f} m neben Ideallinie)"
                        if is_de
                        else f"Off-track / major line excursion at {dev_d:.0f} m ({max_dev:.0f} m off racing line)",
                        False,
                        False,
                    )

    # Single-sector anomaly detection (1 sector >> +2.4s while other 2 sectors are on normal pace)
    # Guard: NEVER flag a fast/PB lap (lap must actually be >= +2.0s slower than theoretical best)!
    if sector_times is not None and session_best_sectors is not None:
        s1, s2, s3 = sector_times
        b1, b2, b3 = session_best_sectors
        if (
            s1 is not None
            and s2 is not None
            and s3 is not None
            and b1 is not None
            and b2 is not None
            and b3 is not None
        ):
            theo_best = b1 + b2 + b3
            if lap_time_s >= theo_best + 2.0:
                deltas = [s1 - b1, s2 - b2, s3 - b3]
                worst_i = int(np.argmax(deltas))
                worst_d = deltas[worst_i]
                others = [deltas[i] for i in range(3) if i != worst_i]
                other_pos = max(0.0, sum(others) / 2.0)
                if worst_d >= 2.4 and (worst_d - other_pos) >= 2.0 and other_pos <= 1.2:
                    return (
                        "sector_outlier",
                        f"Einzel-Sektor-Ausreißer in S{worst_i + 1} (+{worst_d:.2f}s vs. Ø {other_pos:+.2f}s in anderen Sektoren)"
                        if is_de
                        else f"Single-sector outlier in S{worst_i + 1} (+{worst_d:.2f}s vs. avg {other_pos:+.2f}s in other sectors)",
                        False,
                        False,
                    )

    return ("", "", False, False)


def is_clean_racing_lap(
    *,
    is_valid: bool,
    is_outlap: bool,
    is_inlap: bool,
    incident_tag: str = "",
) -> bool:
    return bool(is_valid and not is_outlap and not is_inlap and not incident_tag)


def build_sector_summary(
    session_laps: list[LapSummary],
    lap: LapSummary,
    reference_lap: LapSummary,
) -> Optional[SectorSummary]:
    """Builds S1/S2/S3 comparison + theoretical best lap for the dashboard & coach."""
    pool = [l for l in session_laps if l.is_valid and not l.is_outlap and not l.is_inlap]
    if not pool:
        pool = list(session_laps)

    def _best_sec(attr: str) -> Optional[float]:
        vals = [getattr(l, attr) for l in pool if getattr(l, attr) is not None and getattr(l, attr) >= 3.0]
        return round(min(vals), 3) if vals else None

    b1 = _best_sec("s1_s")
    b2 = _best_sec("s2_s")
    b3 = _best_sec("s3_s")

    # Include selected/ref laps if pool was empty or reference is from another session (all-time / imported)
    if b1 is None and lap.s1_s is not None:
        b1 = lap.s1_s
    if b2 is None and lap.s2_s is not None:
        b2 = lap.s2_s
    if b3 is None and lap.s3_s is not None:
        b3 = lap.s3_s

    if lap.s1_s is None and lap.s2_s is None and lap.s3_s is None and b1 is None:
        return None

    theo_best = round(b1 + b2 + b3, 3) if (b1 is not None and b2 is not None and b3 is not None) else None
    valid_lap_times = [l.lap_time_s for l in pool if l.lap_time_s > 10.0]
    session_best = round(min(valid_lap_times), 3) if valid_lap_times else None
    theo_gain = (
        round(max(0.0, session_best - theo_best), 3)
        if (session_best is not None and theo_best is not None)
        else None
    )

    splits: list[SectorSplit] = []
    for idx, (attr, best_val) in enumerate([("s1_s", b1), ("s2_s", b2), ("s3_s", b3)], start=1):
        lv = getattr(lap, attr)
        rv = getattr(reference_lap, attr)
        d_ref = round(lv - rv, 3) if (lv is not None and rv is not None) else None
        d_best = round(lv - best_val, 3) if (lv is not None and best_val is not None) else None

        status = "neutral"
        if lv is not None:
            if d_best is not None and d_best <= 0.005:
                status = "purple"
            elif d_ref is not None and d_ref < -0.02:
                status = "green"
            elif d_ref is not None and d_ref > 0.02:
                status = "yellow"

        splits.append(
            SectorSplit(
                sector=idx,
                lap_s=round(lv, 3) if lv is not None else None,
                ref_s=round(rv, 3) if rv is not None else None,
                best_s=best_val,
                delta_to_ref_s=d_ref,
                delta_to_best_s=d_best,
                status=status,
            )
        )

    source = lap.sectors_source or ("sim" if lap.s1_s is not None else "")
    return SectorSummary(
        sectors=splits,
        theoretical_best_s=theo_best,
        session_best_s=session_best,
        theoretical_gain_s=theo_gain,
        sectors_source=source,
    )
