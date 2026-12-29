from __future__ import annotations

import numpy as np

from app.ingest.lap_slicer import LapSlicer
from app.models import TelemetryFrame


def _make_frame(ts_ms: int, sim_t: float, speed_kmh: float) -> TelemetryFrame:
    return TelemetryFrame(
        ts_ms=ts_ms,
        game="GranTurismo7",
        track_id="gt7_red_bull_ring",
        track_name="Red Bull Ring",
        car_id="3600",
        car_model="AMG GT3",
        current_lap=3,
        completed_laps=2,
        current_lap_time_s=sim_t,
        speed_kmh=speed_kmh,
        throttle=100.0 if speed_kmh > 30.0 else 0.0,
        brake=0.0,
        gear="4",
        rpms=6500.0,
        max_rpm=8000.0,
    )


def test_resample_lap_is_100_percent_immune_to_mid_lap_gt7_pause() -> None:
    """
    Reproduces a real 84-second GT7 pause at ~92m on a 4280m lap (92.0s driving time):
    wall-clock `ts_ms` jumps by +84,000 ms at frame 45 while `current_lap_time_s` stays pause-free.
    The resulting trace must have ZERO +50s delta jump and accurate sector times.
    """
    track_len = 4280.0
    lap_time_s = 92.0
    n_pts = 920  # 10 Hz for 92s
    dists = np.linspace(0.0, track_len, n_pts, dtype=np.float64)
    speed_kmh = (track_len / lap_time_s) * 3.6  # constant ~167.5 km/h

    frames_with_sim_clock: list[TelemetryFrame] = []
    frames_wall_only: list[TelemetryFrame] = []
    base_ts = 1_700_000_000_000
    for i in range(n_pts):
        sim_t = i * (lap_time_s / (n_pts - 1))
        # Inject an 84-second pause gap in wall-clock timestamps right at ~92m (index 20)
        pause_offset_ms = 84_000 if i >= 20 else 0
        ts_ms = base_ts + int(sim_t * 1000) + pause_offset_ms
        frames_with_sim_clock.append(_make_frame(ts_ms, sim_t, speed_kmh))
        frames_wall_only.append(_make_frame(ts_ms, 0.0, speed_kmh))

    for label, frames in (("sim_clock", frames_with_sim_clock), ("wall_fallback", frames_wall_only)):
        df = LapSlicer._resample_to_distance_grid(frames, dists, track_len, lap_time_s)
        assert df is not None, f"Failed for {label}"
        dt_grid = np.diff(df["lap_time_s"].to_numpy())
        # Every 2m step at ~167.5 km/h takes ~0.043s — NEVER a +50s jump!
        assert float(np.max(dt_grid)) < 0.25, f"Pause jump leaked in {label}: max dt={np.max(dt_grid)}"
        # Check S1 time at 33.3% distance is ~30.67s (not compressed to 22s!)
        s1_idx = int(len(df) // 3)
        s1_t = float(df["lap_time_s"].iloc[s1_idx])
        assert abs(s1_t - lap_time_s / 3.0) < 0.5, f"Sector 1 distorted in {label}: {s1_t}"


def test_resample_lap_preserves_genuine_spin_stop_when_frames_keep_streaming() -> None:
    """
    Unlike a Pause (where frames stop for 84s), during a real 10-second spin/stop on track,
    telemetry keeps streaming at ~10-60Hz (dt <= 0.1s), so the full 10s loss MUST be preserved.
    """
    track_len = 2000.0
    frames: list[TelemetryFrame] = []
    dists: list[float] = []
    t = 0.0
    d = 0.0
    base_ts = 1_700_000_000_000

    # Drive 1000m at 50 m/s (20s)
    for _ in range(200):
        frames.append(_make_frame(base_ts + int(t * 1000), t, 180.0))
        dists.append(d)
        t += 0.1
        d += 5.0

    # Real spin: sit nearly stopped (0.5 m/s) for 10s while 10Hz frames keep streaming!
    for _ in range(100):
        frames.append(_make_frame(base_ts + int(t * 1000), t, 1.8))
        dists.append(d)
        t += 0.1
        d += 0.05

    # Drive remaining ~995m at 50 m/s (~20s)
    while d <= track_len:
        frames.append(_make_frame(base_ts + int(t * 1000), t, 180.0))
        dists.append(d)
        t += 0.1
        d += 5.0

    lap_time_s = t
    df = LapSlicer._resample_to_distance_grid(frames, np.array(dists, dtype=np.float64), track_len, lap_time_s)
    assert df is not None
    # Time from 980m to 1020m must include the ~10s spin!
    t_before = float(df.loc[df["dist_m"] == 980.0, "lap_time_s"].iloc[0])
    t_after = float(df.loc[df["dist_m"] == 1020.0, "lap_time_s"].iloc[0])
    assert (t_after - t_before) >= 9.0
