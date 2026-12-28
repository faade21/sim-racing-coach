from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis.sector_incident_analyzer import (
    build_sector_summary,
    detect_lap_incident,
    resolve_lap_sectors,
)
from app.models import LapSummary, TelemetryFrame
from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine


def _make_trace(
    track_len: float = 5793.0,
    lap_time_s: float = 110.0,
    min_speed_at_mid: float = 95.0,
    tail_pit_speed: float | None = None,
    lateral_shift_mid: float = 0.0,
) -> pd.DataFrame:
    dist = np.arange(0.0, track_len, 2.0, dtype=np.float64)
    n = len(dist)
    lap_t = np.linspace(0.0, lap_time_s, n)
    speed = np.full(n, 210.0, dtype=np.float64)
    # Normal chicane / corner
    speed[(dist >= 2500.0) & (dist <= 2700.0)] = min_speed_at_mid
    if tail_pit_speed is not None:
        speed[dist >= track_len * 0.88] = tail_pit_speed

    angle = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
    pos_x = 900.0 * np.cos(angle)
    pos_z = 900.0 * np.sin(angle)
    if lateral_shift_mid != 0.0:
        mask = (dist >= 2500.0) & (dist <= 2620.0)
        pos_x[mask] += lateral_shift_mid

    return pd.DataFrame(
        {
            "dist_m": dist,
            "lap_time_s": lap_t,
            "speed_kmh": speed,
            "pos_x": pos_x,
            "pos_y": np.zeros(n),
            "pos_z": pos_z,
        }
    )


def test_resolve_lap_sectors_uses_trace_fallback_for_gt7_bogus_s1():
    df = _make_trace(track_len=5793.0, lap_time_s=110.0)
    # GT7 sends S1 = previous full lap time (109.64s) and S2/S3 = None
    s1, s2, s3, src = resolve_lap_sectors(
        df,
        lap_time_s=110.0,
        raw_s1=109.64,
        raw_s2=None,
        raw_s3=None,
        track_id="monza",
        track_name="Autodromo Nazionale Monza",
    )
    assert src == "trace"
    assert s1 is not None and s2 is not None and s3 is not None
    assert abs((s1 + s2 + s3) - 110.0) < 0.02
    # Monza sector splits: ~34.5% / ~33.5% / ~32.0%
    assert 35.0 < s1 < 40.0
    assert 34.0 < s2 < 39.0
    assert 33.0 < s3 < 38.0


def test_resolve_lap_sectors_prefers_valid_sim_sectors():
    df = _make_trace(track_len=7004.0, lap_time_s=138.4)
    s1, s2, s3, src = resolve_lap_sectors(
        df,
        lap_time_s=138.4,
        raw_s1=42.1,
        raw_s2=63.2,
        raw_s3=33.1,
        track_id="spa",
        track_name="Spa",
    )
    assert src == "sim"
    assert (s1, s2, s3) == (42.1, 63.2, 33.1)


def test_detect_lap_incident_spin_offtrack_pitin_and_single_sector():
    ref_df = _make_trace(lap_time_s=110.0)

    # 1. Spin / near stop in middle of lap
    spin_df = _make_trace(lap_time_s=124.0, min_speed_at_mid=12.0)
    tag, detail, _, _ = detect_lap_incident(
        spin_df, lap_number=3, lap_time_s=124.0, is_outlap=False, is_inlap=False, ref_df=ref_df
    )
    assert tag == "spin"
    assert "Dreher" in detail

    # 2. Off-track excursion (>18m off racing line)
    off_df = _make_trace(lap_time_s=115.0, min_speed_at_mid=80.0, lateral_shift_mid=25.0)
    tag2, _, _, _ = detect_lap_incident(
        off_df, lap_number=4, lap_time_s=115.0, is_outlap=False, is_inlap=False, ref_df=ref_df
    )
    assert tag2 == "off_track"

    # 3. GT7 pit-in without IsInPitLane flag
    pit_df = _make_trace(lap_time_s=119.5, tail_pit_speed=78.0)
    tag3, _, det_out, det_in = detect_lap_incident(
        pit_df,
        lap_number=5,
        lap_time_s=119.5,
        is_outlap=False,
        is_inlap=False,
        session_median_lap_s=110.5,
    )
    assert tag3 == "pit_in"
    assert det_in is True and det_out is False

    # 4. Single-sector outlier (S2 +2.6s while S1 & S3 are normal)
    clean_df = _make_trace(lap_time_s=113.0)
    tag4, _, _, _ = detect_lap_incident(
        clean_df,
        lap_number=6,
        lap_time_s=113.0,
        is_outlap=False,
        is_inlap=False,
        sector_times=(36.2, 39.8, 37.0),
        session_best_sectors=(36.0, 37.1, 36.8),
    )
    assert tag4 == "sector_outlier"


def test_sector_summary_computes_theoretical_best_and_purple_status():
    laps = [
        LapSummary(
            id=1, session_id=1, lap_number=1, lap_time_s=110.5,
            s1_s=36.0, s2_s=37.8, s3_s=36.7, sectors_source="trace", created_at=""
        ),
        LapSummary(
            id=2, session_id=1, lap_number=2, lap_time_s=110.2,
            s1_s=36.4, s2_s=37.2, s3_s=36.6, sectors_source="trace", created_at=""
        ),
    ]
    summary = build_sector_summary(laps, laps[0], laps[1])
    assert summary is not None
    # Theoretical best = 36.0 + 37.2 + 36.6 = 109.8 -> 0.4s gain vs session best 110.2
    assert summary.theoretical_best_s == 109.8
    assert summary.theoretical_gain_s == 0.4
    assert summary.sectors[0].status == "purple"
    assert summary.sectors[1].status == "yellow"


def test_strategy_engine_filters_spin_and_learns_fuel_save_slope(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=12,
            pit_stop_loss_s=25.0,
        )
    )
    frame = TelemetryFrame(
        ts_ms=1000,
        game="GranTurismo7",
        track_id="monza",
        track_name="Monza",
        car_id="3442",
        car_model="GT3",
        current_lap=5,
        completed_laps=4,
        fuel=85.0,
        max_fuel=100.0,
        speed_kmh=210.0,
    )
    eng.process_live_frame(frame)

    # 3 clean laps on normal pace
    eng.on_lap_finished(110.0, 17.5, s1_s=36.0, s2_s=37.5, s3_s=36.5, incident_tag="", is_clean=True)
    eng.on_lap_finished(110.1, 17.4, s1_s=36.1, s2_s=37.5, s3_s=36.5, incident_tag="", is_clean=True)
    eng.on_lap_finished(110.2, 17.6, s1_s=36.1, s2_s=37.6, s3_s=36.5, incident_tag="", is_clean=True)

    # Inject a spin + a single-sector outlier -> MUST be filtered and NOT trigger tyre cliff!
    eng.on_lap_finished(126.0, 16.0, s1_s=36.2, s2_s=53.0, s3_s=36.8, incident_tag="spin", is_clean=False)
    eng.on_lap_finished(113.0, 17.2, s1_s=36.2, s2_s=40.3, s3_s=36.5, incident_tag="", is_clean=True)

    st = eng.get_state()
    assert st.filtered_outliers_count == 2
    assert st.tyre_deg_status == "fresh"
    assert st.stint_laps == 3

    # Add clean fuel-saving laps (~10% less fuel -> ~0.35s slower => ~0.035 s/%)
    eng.on_lap_finished(110.4, 15.8, s1_s=36.2, s2_s=37.6, s3_s=36.6, incident_tag="", is_clean=True)
    eng.on_lap_finished(110.35, 15.9, s1_s=36.1, s2_s=37.6, s3_s=36.65, incident_tag="", is_clean=True)
    eng.on_lap_finished(110.45, 15.7, s1_s=36.2, s2_s=37.65, s3_s=36.6, incident_tag="", is_clean=True)

    st2 = eng.get_state()
    assert st2.fuel_save_model_source in ("blended", "telemetry")
    assert st2.fuel_save_samples_count == 6
    assert 0.02 <= st2.fuel_save_sec_per_pct <= 0.06
