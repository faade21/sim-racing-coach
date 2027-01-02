from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis.sector_incident_analyzer import (
    build_sector_summary,
    detect_lap_incident,
    lookup_sector_splits,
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
    # Monza sector splits follow either cached official lovely-track-data or built-in catalog
    s1_end, s2_end = lookup_sector_splits("monza", "Autodromo Nazionale Monza")
    assert abs(s1 - 110.0 * s1_end) < 0.5
    assert abs(s2 - 110.0 * (s2_end - s1_end)) < 0.5
    assert abs(s3 - 110.0 * (1.0 - s2_end)) < 0.5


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
    assert ("Dreher" in detail) or ("Spin" in detail)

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


def test_gt7_session_restart_gap_monotonic_laps_and_no_parquet_overwrite(tmp_path, monkeypatch):
    import asyncio
    from app.config import settings
    from app.ingest.lap_slicer import LapSlicer
    from app.storage.db import Database
    from app.storage.parquet_store import save_lap_trace

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db = Database(tmp_path / "test.db")
    slicer = LapSlicer(db=db)

    async def _drive_circle_lap(
        *,
        start_ts_ms: int,
        current_lap: int,
        completed_laps: int,
        next_completed_laps: int,
        next_current_lap: int,
        cx: float = 0.0,
        cz: float = 0.0,
    ) -> int | None:
        # 80 frames around a ~1500m circle (radius 240m -> step ~19m < 40m)
        n = 80
        angles = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
        for i, ang in enumerate(angles):
            f = TelemetryFrame(
                ts_ms=start_ts_ms + i * 500,
                game="GranTurismo7",
                track_id="DT__261228082724",
                track_name="DT__261228082724",
                car_id="3600",
                car_model="3600",
                current_lap=current_lap,
                completed_laps=completed_laps,
                current_lap_time_s=i * 0.5,
                speed_kmh=160.0,
                throttle=80.0,
                pos_x=cx + 240.0 * float(np.cos(ang)),
                pos_z=cz + 240.0 * float(np.sin(ang)),
                fuel=90.0 - i * 0.1,
                max_fuel=100.0,
            )
            await slicer.process_frame(f)

        # Crossing finish line
        end_f = TelemetryFrame(
            ts_ms=start_ts_ms + n * 500,
            game="GranTurismo7",
            track_id="DT__261228082724",
            track_name="DT__261228082724",
            car_id="3600",
            car_model="3600",
            current_lap=next_current_lap,
            completed_laps=next_completed_laps,
            last_lap_time_s=40.0,
            current_lap_time_s=0.1,
            speed_kmh=160.0,
            throttle=80.0,
            pos_x=cx + 240.0,
            pos_z=cz,
            fuel=82.0,
            max_fuel=100.0,
        )
        return await slicer.process_frame(end_f)

    async def _run():
        # Lap 2 finishes -> GT7 lags current_lap=2 even though completed_laps bumped 1->2
        lid1 = await _drive_circle_lap(
            start_ts_ms=1_000,
            current_lap=2,
            completed_laps=1,
            next_completed_laps=2,
            next_current_lap=2,  # SimHub lag!
        )
        assert lid1 is not None
        # Next consecutive lap (still sees current_lap=2 briefly) MUST be numbered 3, NOT 2!
        lid2 = await _drive_circle_lap(
            start_ts_ms=42_000,
            current_lap=2,
            completed_laps=2,
            next_completed_laps=3,
            next_current_lap=3,
        )
        assert lid2 is not None

        # Now driver restarts race (completed_laps drops 3 -> 0, current_lap drops 3 -> 1) under SAME DT__ id!
        lid3 = await _drive_circle_lap(
            start_ts_ms=90_000,
            current_lap=1,
            completed_laps=0,
            next_completed_laps=1,
            next_current_lap=2,
        )
        assert lid3 is not None

    asyncio.run(_run())

    sessions = db.list_sessions()
    assert len(sessions) == 2
    # Sessions are ordered newest-first
    s_new, s_old = sessions[0], sessions[1]
    old_laps = db.list_laps(s_old.id)
    new_laps = db.list_laps(s_new.id)
    assert [l.lap_number for l in old_laps] == [2, 3]
    assert [l.lap_number for l in new_laps] == [1]

    # Parquet store must never overwrite an existing file on duplicate lap_number
    df = _make_trace(lap_time_s=100.0)
    p1 = save_lap_trace(99, 2, df)
    p2 = save_lap_trace(99, 2, df)
    assert p1 != p2
    assert p1.exists() and p2.exists()


def test_rolling_start_trim_and_spatial_alignment():
    from app.analysis.trace_alignment import align_lap_spatially_to_reference, trim_rolling_start_trace

    # Build a clean flying reference lap on a 5000m circle (radius ~796m)
    r = 795.77
    n_ref = 2500
    ang_ref = np.linspace(0.0, 2.0 * np.pi, n_ref, endpoint=False)
    dist_ref = np.linspace(0.0, 5000.0, n_ref)
    speed_ref = 200.0 - 90.0 * np.exp(-((ang_ref - 1.5) / 0.15) ** 2)  # braking zone at angle=1.5 rad
    ref_df = pd.DataFrame(
        {
            "dist_m": dist_ref,
            "lap_time_s": np.linspace(0.0, 100.0, n_ref),
            "speed_kmh": speed_ref,
            "throttle": np.full(n_ref, 80.0),
            "brake": np.zeros(n_ref),
            "gear_num": np.full(n_ref, 4, dtype=int),
            "steer_deg": np.zeros(n_ref),
            "abs_active": np.zeros(n_ref, dtype=int),
            "tc_active": np.zeros(n_ref, dtype=int),
            "pos_x": r * np.cos(ang_ref),
            "pos_y": np.zeros(n_ref),
            "pos_z": r * np.sin(ang_ref),
        }
    )

    # Build a GT7 rolling-start Lap 1 that begins 600m BEFORE Start/Finish (-0.75 rad .. 2*pi)
    ang_roll = np.linspace(-0.75, 2.0 * np.pi, 2800, endpoint=False)
    speed_roll = 200.0 - 90.0 * np.exp(-((ang_roll - 1.5) / 0.15) ** 2)
    speed_roll[:40] = 60.0
    roll_df = pd.DataFrame(
        {
            "dist_m": np.linspace(0.0, 5000.0, len(ang_roll)),
            "lap_time_s": np.linspace(0.0, 100.5, len(ang_roll)),
            "speed_kmh": speed_roll,
            "throttle": np.full(len(ang_roll), 80.0),
            "brake": np.zeros(len(ang_roll)),
            "gear_num": np.full(len(ang_roll), 4, dtype=int),
            "steer_deg": np.zeros(len(ang_roll)),
            "abs_active": np.zeros(len(ang_roll), dtype=int),
            "tc_active": np.zeros(len(ang_roll), dtype=int),
            "pos_x": r * np.cos(ang_roll),
            "pos_y": np.zeros(len(ang_roll)),
            "pos_z": r * np.sin(ang_roll),
        }
    )

    trimmed_df, was_trimmed = trim_rolling_start_trace(roll_df, lap_time_s=100.5)
    assert was_trimmed is True
    gap = float(np.hypot(trimmed_df["pos_x"].iloc[0] - trimmed_df["pos_x"].iloc[-1], trimmed_df["pos_z"].iloc[0] - trimmed_df["pos_z"].iloc[-1]))
    assert gap < 20.0

    # Spatial alignment aligns braking zone peak on top of reference braking zone (< 5 km/h MAE!)
    aligned_lap, clean_ref = align_lap_spatially_to_reference(roll_df, ref_df)
    mae_speed = float(np.mean(np.abs(aligned_lap["speed_kmh"].to_numpy() - clean_ref["speed_kmh"].to_numpy())))
    assert mae_speed < 4.0


def test_session_filters_reference_library_and_straight_gear_rpm_analysis(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        # 1. Filters endpoint exposes tracks & cars cleanly (scoped by selected simulator!)
        f_res = client.get("/api/sessions/filters")
        assert f_res.status_code == 200
        f_data = f_res.json()
        assert len(f_data["tracks"]) == 1
        assert f_data["tracks"][0]["track_id"] == "spa_2024"
        assert len(f_data["cars"]) == 1

        f_gt7 = client.get("/api/sessions/filters?game=GranTurismo7").json()
        assert f_gt7["tracks"] == []
        assert f_gt7["cars"] == []
        f_acc = client.get("/api/sessions/filters?game=AssettoCorsaCompetizione").json()
        assert len(f_acc["tracks"]) == 1
        assert len(f_acc["cars"]) == 1

        # Filtering by track_id & car_id returns matching session; non-matching returns []
        assert len(client.get("/api/sessions?track_id=spa_2024&car_id=porsche_992_gt3_r").json()) == 1
        assert len(client.get("/api/sessions?track_id=monza").json()) == 0

        sessions = client.get("/api/sessions").json()
        sid = sessions[0]["id"]
        laps = client.get(f"/api/sessions/{sid}/laps").json()
        lap6 = next(l for l in laps if l["lap_number"] == 6)
        pb_lap = next(l for l in laps if l["lap_number"] == 4)

        # 2. Promote PB into Reference Library with tyre/LW/tuning note
        prom = client.post(
            f"/api/laps/{pb_lap['id']}/promote-reference",
            json={
                "driver_label": "Spa PB Trocken",
                "reference_notes": "Reifen RM, LW 26.8 PSI, Flügel 4",
            },
        )
        assert prom.status_code == 200
        p_data = prom.json()
        assert p_data["driver_label"] == "Spa PB Trocken"
        assert "26.8 PSI" in p_data["reference_notes"]

        # Promoted reference is HIDDEN from normal sessions list!
        assert len(client.get("/api/sessions").json()) == 1
        # And visible in Reference Library!
        refs = client.get("/api/reference-laps").json()
        assert len(refs) == 1
        assert refs[0]["reference_notes"] == "Reifen RM, LW 26.8 PSI, Flügel 4"

        # Edit reference notes & label
        upd = client.patch(
            f"/api/reference-laps/{p_data['session_id']}",
            json={"driver_label": "Spa Benchmark", "reference_notes": "Reifen RS, LW 27.0 PSI, Flügel 2"},
        )
        assert upd.status_code == 200
        assert upd.json()["driver_label"] == "Spa Benchmark"
        assert "Flügel 2" in upd.json()["reference_notes"]

        # 3. Compare lap 6 against promoted reference -> includes RPM trace, apex_gear & straights!
        comp = client.get(f"/api/laps/{lap6['id']}/compare?reference_lap_id={p_data['lap_id']}").json()
        assert comp["traces"]["has_rpm"] is True
        assert len(comp["traces"]["lap_rpm"]) == len(comp["traces"]["dist_m"])
        assert len(comp["corners"]) >= 5
        assert comp["corners"][0]["apex_gear"] >= 1
        assert len(comp["straights"]) >= 2
        assert comp["straights"][0]["length_m"] >= 260.0
        assert comp["straights"][0]["top_speed_kmh"] > 150.0

        # Delete reference cleanly
        del_res = client.delete(f"/api/reference-laps/{p_data['session_id']}")
        assert del_res.status_code == 200
        assert client.get("/api/reference-laps").json() == []


def test_simhub_switch_game_endpoint_whitelist_and_popen(tmp_path, monkeypatch):
    import subprocess
    from fastapi.testclient import TestClient
    from app.api import routes as api_routes
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    fake_simhub_dir = tmp_path / "SimHub"
    fake_simhub_dir.mkdir(parents=True, exist_ok=True)
    fake_exe = fake_simhub_dir / "SimHubWPF.exe"
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(api_routes, "_find_simhub_exe", lambda: fake_exe)

    launched: list[list[str]] = []

    def _fake_popen(cmd, **kwargs):
        launched.append(list(cmd))
        return None

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # Reject unknown / injected game names
        bad = client.post("/api/simhub/switch-game", json={"game": "gt7 & calc.exe"})
        assert bad.status_code == 400
        assert launched == []

        # Valid game triggers official -switchgame CLI
        ok = client.post("/api/simhub/switch-game", json={"game": "GranTurismo7"})
        assert ok.status_code == 200
        assert ok.json()["game_code"] == "GranTurismo7"
        assert launched == [[str(fake_exe), "-switchgame", "GranTurismo7"]]

        # Whitelisted local SimHub game-logo endpoint serves banner if present, rejects unknown keys
        logos_dir = fake_simhub_dir / "Logos"
        logos_dir.mkdir(parents=True, exist_ok=True)
        (logos_dir / "805550.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")
        logo_ok = client.get("/api/simhub/game-logo/AssettoCorsaCompetizione")
        assert logo_ok.status_code == 200
        assert logo_ok.headers["content-type"] == "image/jpeg"
        logo_bad = client.get("/api/simhub/game-logo/..%2F..%2Fsecret")
        assert logo_bad.status_code == 404


def test_last_lap_never_calls_box_fuel_corridor_and_pit_entry_exit_reminders(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=10,
            safety_margin_laps=1.0,
            pit_stop_loss_s=25.0,
        )
    )

    # Seed normal burn: 16.5 L/lap
    eng.on_lap_finished(92.0, 16.5)

    # 1. FINAL LAP (Lap 10 of 10 -> laps_rem_race = 1.0, 18.0 L left -> 1.09 laps)
    # Must NEVER call BOX_NOW on the final lap!
    final_frame = TelemetryFrame(
        ts_ms=10_000,
        game="GranTurismo7",
        track_id="brands",
        track_name="Brands Hatch",
        track_length_m=3890.0,
        car_id="gtr",
        car_model="Nissan GT-R GT3",
        current_lap=9,  # manual_start_lap=0 -> done=9 -> laps_rem=1.0
        completed_laps=9,
        remaining_laps=1,
        fuel=18.0,
        max_fuel=100.0,
        speed_kmh=190.0,
        track_pos_pct=0.05,
        pit_speed_limit_kmh=60.0,
    )
    eng.process_live_frame(final_frame)
    st_final = eng.get_state()
    assert st_final.is_final_lap is True
    assert st_final.fuel_status == "ok"
    assert st_final.pit_stops_remaining == 0
    alert_final = eng.on_lap_finished(92.0, 16.5)
    assert alert_final is not None and alert_final.kind != "BOX_NOW"

    # 2. MID-LAP FUEL CORRIDOR COACHING (Lap 6 of 10 -> 4 laps remaining, 60 L left -> target ~14.6 L/lap vs 16.5 L/lap!)
    eng2 = RaceStrategyEngine()
    eng2.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=10,
            safety_margin_laps=1.0,
            pit_stop_loss_s=25.0,
        )
    )
    eng2.on_lap_finished(92.0, 16.5)
    # Start of Lap 7 (4 laps remaining, 60 L in tank -> target ~14.56 L/lap)
    f_start = TelemetryFrame(
        ts_ms=1000,
        game="GranTurismo7",
        track_id="brands",
        track_name="Brands Hatch",
        track_length_m=3890.0,
        car_id="gtr",
        car_model="Nissan GT-R GT3",
        current_lap=6,
        completed_laps=6,
        fuel=60.0,
        max_fuel=100.0,
        speed_kmh=190.0,
        track_pos_pct=0.02,
    )
    eng2.process_live_frame(f_start)
    # At 62% of lap (stable second-half window!), burned 11.4 L -> projected 18.4 L/lap (well over ~14.2 L target!) -> MUST fire OVER alert!
    f_over = f_start.model_copy(update={"ts_ms": 55_000, "fuel": 48.6, "track_pos_pct": 0.62})
    alert_over = eng2.process_live_frame(f_over)
    assert alert_over is not None
    assert alert_over.kind == "FUEL_CORRIDOR_OVER"
    # Second check in the same lap MUST stay silent (no spam!)
    f_over2 = f_start.model_copy(update={"ts_ms": 62_000, "fuel": 47.0, "track_pos_pct": 0.69})
    assert eng2.process_live_frame(f_over2) is None

    # Cross Start/Finish onto Lap 8 (3 laps left, 45.5 L left -> target ~14.58 L/lap) -> burned 14.5 L is right on target!
    eng2.process_live_frame(
        f_start.model_copy(update={"ts_ms": 93_500, "current_lap": 7, "completed_laps": 7, "fuel": 45.5, "track_pos_pct": 0.01})
    )
    alert_ok = eng2.on_lap_finished(92.5, 14.5)
    assert alert_ok is not None
    assert alert_ok.kind == "FUEL_SAVE"
    assert ("right on target" in alert_ok.radio_script or "Perfekt im Korridor" in alert_ok.radio_script)

    # 3. FINAL-THIRD PIT ENTRY REMINDER + PIT EXIT WHITE-LINE REMINDER
    eng3 = RaceStrategyEngine()
    eng3.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=10,
            safety_margin_laps=1.0,
            pit_stop_loss_s=25.0,
        )
    )
    eng3.on_lap_finished(92.0, 16.5)
    # Lap 5 of 10 (5 laps remaining), only 20 L left (1.2 laps -> BOX NOW!)
    f_pit_lap = TelemetryFrame(
        ts_ms=1000,
        game="AssettoCorsaCompetizione",
        track_id="brands",
        track_name="Brands Hatch",
        track_length_m=3890.0,
        car_id="gtr",
        car_model="Nissan GT-R GT3",
        current_lap=5,
        completed_laps=4,
        fuel=20.0,
        max_fuel=100.0,
        speed_kmh=180.0,
        track_pos_pct=0.72,  # Final third of lap!
        pit_speed_limit_kmh=60.0,
    )
    alert_entry = eng3.process_live_frame(f_pit_lap)
    assert alert_entry is not None
    assert alert_entry.kind == "PIT_ENTRY_REMINDER"
    assert "Pit-Limiter" in alert_entry.radio_script
    assert "weiße" in alert_entry.radio_script

    # Enter pit lane, then exit pit lane -> PIT_EXIT_REMINDER with white line warning!
    eng3.process_live_frame(f_pit_lap.model_copy(update={"ts_ms": 15_000, "is_in_pit_lane": True, "speed_kmh": 58.0}))
    alert_exit = eng3.process_live_frame(
        f_pit_lap.model_copy(update={"ts_ms": 40_000, "is_in_pit_lane": False, "fuel": 95.0, "speed_kmh": 85.0})
    )
    assert alert_exit is not None
    assert alert_exit.kind == "PIT_EXIT_REMINDER"
    assert "Ausfahrtslinie" in alert_exit.radio_script


def test_auth_login_tokens_persist_across_backend_restarts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    # First backend lifecycle: enable auth & log in as driver
    app1 = create_app(start_udp=False, seed_demo=False)
    with TestClient(app1) as c1:
        cfg = c1.put(
            "/api/auth/config",
            json={
                "auth_enabled": True,
                "allow_public_spectator": True,
                "driver_username": "christian",
                "driver_password": "secret12345",
            },
        )
        assert cfg.status_code == 200
        login_res = c1.post("/api/auth/login", json={"username": "christian", "password": "secret12345"})
        assert login_res.status_code == 200
        token = login_res.json()["token"]

    # Second backend lifecycle (simulating SimHub "Neu starten"): same token MUST still be Driver!
    app2 = create_app(start_udp=False, seed_demo=False)
    with TestClient(app2) as c2:
        me = c2.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert me["authenticated"] is True
        assert me["role"] == "driver"
        assert me["can_edit"] is True
        # Switching to race mode works immediately after restart without silent Spectator downgrade!
        r = c2.put(
            "/api/race/config",
            headers={"Authorization": f"Bearer {token}"},
            json={"mode": "race"},
        )
        assert r.status_code == 200
        assert r.json()["active_mode"] == "race"


def test_priority_radio_queue_ordering_dedup_and_p1_interrupt(tmp_path):
    import threading
    import time
    from app.coach.radio_queue import PitRadioQueue

    played: list[str] = []
    started_p3 = threading.Event()
    release_p3 = threading.Event()
    stopped_called = threading.Event()

    def _fake_play(path):
        name = path.stem
        played.append(name)
        if name == "first_p3":
            started_p3.set()
            release_p3.wait(timeout=1.5)
        return True

    def _fake_stop():
        stopped_called.set()
        release_p3.set()

    q = PitRadioQueue(play_fn=_fake_play, stop_fn=_fake_stop, gap_s=0.02)
    q.start()
    try:
        p1 = tmp_path / "first_p3.wav"
        p_gap = tmp_path / "low_gap.wav"
        p_fuel_old = tmp_path / "fuel_old.wav"
        p_fuel_new = tmp_path / "fuel_new.wav"
        p_crit = tmp_path / "crit_yellow.wav"
        for p in (p1, p_gap, p_fuel_old, p_fuel_new, p_crit):
            p.write_bytes(b"RIFF")

        # Start playing a P3 strategy message
        q.enqueue(kind="COACH_DEBRIEF", script="debrief", wav_path=p1, audio_url="/a/1.wav")
        assert started_p3.wait(timeout=1.0)

        # While P3 is playing, enqueue P4 gap, old P3 fuel, newer P3 fuel (must replace old!), and P1 Yellow Flag (must interrupt!)
        q.enqueue(kind="GAP_UPDATE", script="gap", wav_path=p_gap, audio_url="/a/2.wav")
        q.enqueue(kind="FUEL_CORRIDOR_OVER", script="fuel old", wav_path=p_fuel_old, audio_url="/a/3.wav")
        q.enqueue(kind="FUEL_SAVE", script="fuel new", wav_path=p_fuel_new, audio_url="/a/4.wav")
        q.enqueue(kind="FLAG_YELLOW", script="yellow!", wav_path=p_crit, audio_url="/a/5.wav")

        assert stopped_called.wait(timeout=1.0)

        # Wait until queue drains
        deadline = time.monotonic() + 2.0
        while len(played) < 4 and time.monotonic() < deadline:
            time.sleep(0.03)

        # Order MUST be: first_p3 -> crit_yellow (P1!) -> fuel_new (P3, replaced fuel_old!) -> low_gap (P4)
        assert played == ["first_p3", "crit_yellow", "fuel_new", "low_gap"]
    finally:
        q.stop()


def test_race_state_stays_visible_during_pause(tmp_path, monkeypatch):
    import time
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race", distance_override_mode="laps", distance_override_value=10))
    eng.on_lap_finished(92.0, 16.0)
    eng.process_live_frame(
        TelemetryFrame(
            ts_ms=1000,
            game="GranTurismo7",
            track_id="brands",
            track_name="Brands Hatch",
            car_id="gtr",
            car_model="Nissan GT-R GT3",
            position=3,
            opponents_count=16,
            current_lap=4,
            fuel=54.0,
            max_fuel=100.0,
            speed_kmh=185.0,
        )
    )
    # Simulate 60 seconds of Pause (no UDP frames arriving)
    eng._last_frame_mono = time.monotonic() - 60.0
    st = eng.get_state()
    assert st.simhub_connected is False
    assert st.track_name == "Brands Hatch"
    assert st.fuel_l == 54.0
    assert st.position == 3
    assert st.fuel_per_lap_l == 16.0


def test_gt7_s3_pitstop_detected_as_pit_in_and_pb_lap_never_outlier():
    # Brands Hatch style GT7 pit box in S3: fuel_used=0.0 (refueled in box!), S3 +22s, normal S1/S2
    pit_df = _make_trace(track_len=3916.0, lap_time_s=109.144)
    tag, detail, det_out, det_in = detect_lap_incident(
        pit_df,
        lap_number=5,
        lap_time_s=109.144,
        is_outlap=False,
        is_inlap=False,
        session_median_lap_s=89.5,
        sector_times=(28.614, 28.572, 51.958),
        session_best_sectors=(28.5, 28.4, 30.2),
        fuel_used=0.0,
    )
    assert tag == "pit_in"
    assert det_in is True
    assert det_out is False
    assert "Boxenstopp" in detail

    # PB / fast lap MUST NEVER be flagged as sector_outlier even if one sector is slightly slower than theoretical best
    pb_df = _make_trace(track_len=3916.0, lap_time_s=88.586)
    pb_tag, _, _, _ = detect_lap_incident(
        pb_df,
        lap_number=4,
        lap_time_s=88.586,
        is_outlap=False,
        is_inlap=False,
        session_median_lap_s=90.0,
        sector_times=(28.4, 28.1, 32.086),
        session_best_sectors=(28.4, 28.1, 30.2),
        fuel_used=14.8,
    )
    assert pb_tag == ""

    # High-speed GT7 pause jump (+6.5s wall-clock freeze at 210 km/h in S2) MUST be scrubbed from S1/S2/S3!
    paused_df = _make_trace(track_len=3916.0, lap_time_s=89.0)
    mid_idx = len(paused_df) // 2
    paused_df.loc[mid_idx:, "lap_time_s"] = paused_df.loc[mid_idx:, "lap_time_s"] + 6.5
    s1, s2, s3, src = resolve_lap_sectors(
        paused_df,
        lap_time_s=89.0,
        raw_s1=None,
        raw_s2=None,
        raw_s3=None,
        track_id="brands_hatch_gp",
        track_name="Brands Hatch GP",
        force_trace=True,
    )
    assert src == "trace"
    assert s1 is not None and s2 is not None and s3 is not None
    # Verify +6.5s pause spike was scrubbed: S1/S2/S3 must match clean track sector proportions on 89.0s lap!
    from app.analysis.sector_incident_analyzer import lookup_sector_splits

    f1, f2 = lookup_sector_splits("brands_hatch_gp", "Brands Hatch GP")
    assert abs((s1 + s2 + s3) - 89.0) < 0.05
    assert abs(s1 - 89.0 * f1) < 0.5
    assert abs(s2 - 89.0 * (f2 - f1)) < 0.5
    assert abs(s3 - 89.0 * (1.0 - f2)) < 0.5


def test_gt7_practice_no_fuel_burn_and_start_finish_spin_never_false_pit():
    # 1. Kart/Practice lap with fuel_used=0.0 (NO fuel burn in session!) and a spin in S1 (v_min=4 km/h)
    # MUST be detected as 'spin' (DREHER), NEVER as 'pit_out' (BOX OUT)!
    spin_df = _make_trace(track_len=2070.0, lap_time_s=81.0)
    spin_df.loc[(spin_df["dist_m"] >= 350.0) & (spin_df["dist_m"] <= 450.0), "speed_kmh"] = 4.0
    tag, _, det_out, det_in = detect_lap_incident(
        spin_df,
        lap_number=2,
        lap_time_s=81.0,
        is_outlap=False,
        is_inlap=False,
        session_median_lap_s=63.0,
        sector_times=(34.0, 25.0, 22.0),
        session_best_sectors=(22.3, 22.5, 17.6),
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag == "spin"
    assert det_out is False and det_in is False

    # 2. Next lap accelerating rapidly after a spin across Start/Finish (50 -> 145 km/h over first 12%)
    # MUST NOT be misclassified as 'pit_out' (no constant pit-limiter plateau)!
    accel_df = _make_trace(track_len=2070.0, lap_time_s=68.4)
    head_mask = accel_df["dist_m"] <= 2070.0 * 0.12
    accel_df.loc[head_mask, "speed_kmh"] = np.linspace(48.0, 145.0, int(head_mask.sum()))
    tag2, _, det_out2, det_in2 = detect_lap_incident(
        accel_df,
        lap_number=3,
        lap_time_s=68.4,
        is_outlap=False,
        is_inlap=False,
        session_median_lap_s=63.0,
        sector_times=(27.4, 23.0, 18.0),
        session_best_sectors=(22.3, 22.5, 17.6),
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag2 != "pit_out"
    assert det_out2 is False and det_in2 is False


def test_gt7_parallel_pit_lane_drive_through_detected_even_without_refuel_or_slow_lap():
    # Build a clean Spa-length reference lap (6936m) crossing S/F at 165 km/h
    ref_df = _make_trace(track_len=6936.0, lap_time_s=151.8)
    ref_df["speed_kmh"] = 165.0

    # 1. Pit-lane drive-through on a FASTER lap (144.9s vs 151.8s) with fuel_used=0.0 (GT7 Practice!):
    # Last 240m splits 20m laterally into the parallel pit road & slows to 80 km/h at Start/Finish
    pit_in_df = ref_df.copy()
    pit_in_df["lap_time_s"] = np.linspace(0.0, 144.9, len(pit_in_df))
    tail_mask = pit_in_df["dist_m"] >= 6700.0
    pit_in_df.loc[tail_mask, "pos_x"] = pit_in_df.loc[tail_mask, "pos_x"] + 18.0
    pit_in_df.loc[pit_in_df["dist_m"] >= 6880.0, "speed_kmh"] = 80.0

    tag, detail, det_out, det_in = detect_lap_incident(
        pit_in_df,
        lap_number=3,
        lap_time_s=144.9,
        is_outlap=False,
        is_inlap=False,
        ref_df=ref_df,
        session_median_lap_s=151.8,
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag == "pit_in"
    assert det_in is True and det_out is False
    assert "Boxeneinfahrt" in detail

    # 2. Parallel Pit-Exit on Lap 4 (first 150m stays 18m laterally off racing line at 78 km/h)
    pit_out_df = ref_df.copy()
    head_mask = pit_out_df["dist_m"] <= 160.0
    pit_out_df.loc[head_mask, "pos_x"] = pit_out_df.loc[head_mask, "pos_x"] + 18.0
    pit_out_df.loc[head_mask, "speed_kmh"] = 78.0

    tag_out, detail_out, det_out2, det_in2 = detect_lap_incident(
        pit_out_df,
        lap_number=4,
        lap_time_s=155.0,
        is_outlap=False,
        is_inlap=False,
        ref_df=ref_df,
        session_median_lap_s=151.8,
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag_out == "pit_out"
    assert det_out2 is True and det_in2 is False
    assert "Boxenausfahrt" in detail_out

    # 3. Eiger Nordwand style MID-LAP pit lane (Sector 2, 1450..1630m of 2358m, laser-flat 79.4 km/h, 45m off line)
    # MUST be detected as 'pit_stop' (BOX IN/OUT) with both det_in=True and det_out=True!
    eiger_ref = _make_trace(track_len=2358.0, lap_time_s=66.0)
    eiger_ref["speed_kmh"] = 145.0
    eiger_pit = eiger_ref.copy()
    eiger_pit["lap_time_s"] = np.linspace(0.0, 73.4, len(eiger_pit))
    mid_pit = (eiger_pit["dist_m"] >= 1450.0) & (eiger_pit["dist_m"] <= 1630.0)
    eiger_pit.loc[mid_pit, "pos_x"] = eiger_pit.loc[mid_pit, "pos_x"] + 45.0
    eiger_pit.loc[mid_pit, "speed_kmh"] = 79.4

    tag_mid, detail_mid, det_out3, det_in3 = detect_lap_incident(
        eiger_pit,
        lap_number=3,
        lap_time_s=73.4,
        is_outlap=False,
        is_inlap=False,
        ref_df=eiger_ref,
        session_median_lap_s=66.0,
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag_mid == "pit_stop"
    assert det_in3 is True and det_out3 is True
    assert "Boxendurchfahrt" in detail_mid

    # 4. Same mid-lap pit drive-through on LAP 1 with ref_df=None (first lap of a brand-new session!)
    tag_lap1, detail_lap1, det_out4, det_in4 = detect_lap_incident(
        eiger_pit,
        lap_number=1,
        lap_time_s=73.4,
        is_outlap=False,
        is_inlap=False,
        ref_df=None,
        session_median_lap_s=None,
        fuel_used=0.0,
        session_has_fuel_burn=False,
    )
    assert tag_lap1 == "pit_stop"
    assert det_in4 is True and det_out4 is True
    assert "Boxendurchfahrt" in detail_lap1
