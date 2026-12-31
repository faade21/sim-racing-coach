from __future__ import annotations

import asyncio
import struct
import time
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.analysis.trace_alignment import align_lap_spatially_to_reference, has_trace_spatial_gap
from app.coach.radio_queue import PitRadioQueue
from app.config import AISettingsUpdate, settings
from app.ingest.gt7_udp_receiver import GT7_MAGIC, parse_gt7_decrypted_packet
from app.ingest.lap_slicer import LapSlicer
from app.ingest.udp_receiver import TelemetryUDPReceiver
from app.main import create_app
from app.models import TelemetryFrame
from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine, format_position_speech
from app.race.tactical_advisor import _build_deterministic_variants, _sanitize_radio_position_de
from app.storage.db import Database


def _make_race_frame(**overrides) -> TelemetryFrame:
    base = dict(
        ts_ms=1_000_000,
        game="AssettoCorsaCompetizione",
        session_type="Race",
        session_is_race=True,
        track_id="spa_2024",
        track_name="Circuit de Spa-Francorchamps",
        track_length_m=7004.0,
        car_id="porsche_992_gt3_r",
        car_model="Porsche 992 GT3 R",
        current_lap=1,
        completed_laps=0,
        current_lap_time_s=12.0,
        last_lap_time_s=0.0,
        session_time_left_s=1800.0,
        position=10,
        class_position=10,
        opponents_count=20,
        speed_kmh=145.0,
        throttle=0.8,
        fuel=45.0,
        max_fuel=120.0,
        tyre_compound="DHE Dry",
        tyre_temp_fl=84.0,
        tyre_temp_fr=85.0,
        tyre_temp_rl=82.0,
        tyre_temp_rr=82.0,
        tyre_press_fl=26.8,
        tyre_press_fr=26.8,
        tyre_press_rl=26.7,
        tyre_press_rr=26.7,
        tyre_wear_fl=95.0,
        tyre_wear_fr=95.0,
        tyre_wear_rl=95.0,
        tyre_wear_rr=95.0,
        flag_green=True,
    )
    base.update(overrides)
    return TelemetryFrame(**base)


def test_german_position_speech_and_tactical_sanitization():
    assert format_position_speech(10, "de") == "Platz 10"
    assert format_position_speech(1, "de") == "Platz 1"
    assert format_position_speech(10, "en") == "P10"

    assert _sanitize_radio_position_de("Du liegst auf P10, P9 ist 1,2 Sekunden voraus.", True) == (
        "Du liegst auf Platz 10, Platz 9 ist 1,2 Sekunden voraus."
    )
    # English must remain untouched
    assert _sanitize_radio_position_de("You are P10, chasing P9.", False) == "You are P10, chasing P9."


def test_race_start_lap1_summary_and_finish_only_fire_in_race_mode(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    # 1. Practice Mode must NEVER emit race start/finish/overtake/recovery radio calls
    practice_eng = RaceStrategyEngine()
    practice_eng.update_config(RaceConfigUpdate(mode="practice"))
    assert practice_eng.process_live_frame(_make_race_frame(current_lap=1, speed_kmh=120.0, position=8)) is None
    assert practice_eng.on_lap_finished(139.0, 3.2) is None
    assert practice_eng.process_live_frame(_make_race_frame(current_lap=10, flag_checkered=True, position=5)) is None

    # 2. Race Mode emits RACE_START -> LAP1_SUMMARY -> RACE_FINISH with German "Platz X"
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    start_alert = eng.process_live_frame(_make_race_frame(current_lap=1, speed_kmh=110.0, position=10))
    assert start_alert is not None
    assert start_alert.kind == "RACE_START"
    assert "Platz 10" in start_alert.radio_script
    assert "P10" not in start_alert.radio_script

    # Finish Lap 1 after gaining 2 positions (P10 -> P8)
    eng._last_frame = _make_race_frame(current_lap=2, completed_laps=1, position=8, speed_kmh=180.0)
    lap1_alert = eng.on_lap_finished(141.2, 3.1)
    assert lap1_alert is not None
    assert lap1_alert.kind == "LAP1_SUMMARY"
    assert "Platz 8" in lap1_alert.radio_script
    assert "2 Plätze gutgemacht" in lap1_alert.radio_script

    # Checkered flag triggers RACE_FINISH with final position & best lap
    finish_alert = eng.process_live_frame(
        _make_race_frame(current_lap=10, completed_laps=10, position=6, flag_checkered=True, speed_kmh=140.0)
    )
    assert finish_alert is not None
    assert finish_alert.kind == "RACE_FINISH"
    assert "Platz 6" in finish_alert.radio_script
    assert "P6" not in finish_alert.radio_script


def test_overtake_requires_lap2_stability_and_incident_ignores_pitlane(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    # Start race on Lap 1 (P10)
    assert eng.process_live_frame(_make_race_frame(current_lap=1, position=10, speed_kmh=120.0)).kind == "RACE_START"

    # Lap 1 position flicker must NOT fire OVERTAKE_MADE
    assert eng.process_live_frame(_make_race_frame(current_lap=1, position=9, speed_kmh=160.0)) is None

    # Establish stable position on Lap 2 (P10)
    assert eng.process_live_frame(_make_race_frame(current_lap=2, position=10, speed_kmh=180.0)) is None
    # Brief overtake (< 5 s) must not fire yet
    assert eng.process_live_frame(_make_race_frame(current_lap=2, position=9, speed_kmh=185.0)) is None

    # Simulate 6 seconds held in P9 -> fires OVERTAKE_MADE with "Platz 9"
    eng._pending_position_since_mono -= 6.0
    ot_alert = eng.process_live_frame(_make_race_frame(current_lap=2, position=9, speed_kmh=190.0))
    assert ot_alert is not None
    assert ot_alert.kind == "OVERTAKE_MADE"
    assert "Platz 9" in ot_alert.radio_script

    # Pit-lane slowdown must NEVER fire INCIDENT_RECOVERY
    eng._race_start_mono -= 30.0
    eng._recent_high_speed_mono = eng._last_frame_mono
    assert (
        eng.process_live_frame(_make_race_frame(current_lap=3, position=9, speed_kmh=10.0, is_in_pit_lane=True))
        is None
    )

    # On-track sudden drop from >80 km/h to <20 km/h fires INCIDENT_RECOVERY
    eng.process_live_frame(_make_race_frame(current_lap=3, position=9, speed_kmh=150.0, is_in_pit_lane=False))
    rec_alert = eng.process_live_frame(_make_race_frame(current_lap=3, position=9, speed_kmh=8.0, is_in_pit_lane=False))
    assert rec_alert is not None
    assert rec_alert.kind == "INCIDENT_RECOVERY"


def test_radio_queue_deduplicates_repeated_scripts():
    q = PitRadioQueue(dedup_window_s=90.0)
    item1 = q.enqueue(kind="GAP_UPDATE", script="Platz 5. Nach vorn 1,4 Sekunden.", wav_path=None, audio_url=None)
    assert item1 is not None

    # Exact duplicate or punctuation/casing variation within dedup window is suppressed
    assert q.enqueue(kind="GAP_UPDATE", script="Platz 5. Nach vorn 1,4 Sekunden.", wav_path=None, audio_url=None) is None
    assert q.enqueue(kind="GAP_UPDATE", script="platz 5 — nach vorn 1,4 sekunden!", wav_path=None, audio_url=None) is None

    # Distinct new message goes through normally
    item2 = q.enqueue(kind="GAP_UPDATE", script="Platz 4. Nach vorn 0,9 Sekunden.", wav_path=None, audio_url=None)
    assert item2 is not None

    # Wheel mute/unmute acknowledgements bypass deduplication (always immediate)
    assert (
        q.enqueue(kind="WHEEL_RADIO_MUTED", script="Du bist auf dich allein gestellt.", wav_path=None, audio_url=None)
        is not None
    )
    assert (
        q.enqueue(kind="WHEEL_RADIO_MUTED", script="Du bist auf dich allein gestellt.", wav_path=None, audio_url=None)
        is not None
    )


def test_gt7_awd_traction_slip_and_weather_crossover_strategy(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    # 1. Verify GT7 UDP decoder computes AWD-safe traction slip (all 4 wheels faster than ground speed)
    buf = bytearray(296)
    struct.pack_into("<I", buf, 0x00, GT7_MAGIC)
    struct.pack_into("<f", buf, 0x4C, 30.0)  # Ground speed = 30.0 m/s (108 km/h)
    struct.pack_into("<B", buf, 0x91, 230)  # ~90% throttle
    struct.pack_into("<H", buf, 0x8E, 0x0001)  # car_on_track
    # All 4 tyres: radius = 0.33 m, spinning at 105 rad/s -> wheel surface speed = 34.65 m/s (~15.5% AWD slip!)
    for off in (0xA4, 0xA8, 0xAC, 0xB0):
        struct.pack_into("<f", buf, off, -105.0)
    for off in (0xB4, 0xB8, 0xBC, 0xC0):
        struct.pack_into("<f", buf, off, 0.33)

    parsed = parse_gt7_decrypted_packet(bytes(buf))
    assert parsed is not None
    assert parsed["accel_slip_pct"] is not None
    assert 14.0 <= parsed["accel_slip_pct"] <= 17.0

    # 2. Verify Strategy Engine detects Slick -> Inter crossover from moderate AWD slip + cooling slicks + pace drop
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))
    eng._dry_base_lap_s = 138.0
    eng._lap_times_s.append(141.0)  # +3.0s uniform pace drop on wet track
    for i in range(15):
        eng._accel_slip_samples.append(7.5)
        eng._tc_samples.append(1 if i % 3 == 0 else 0)  # ~33% TC activation

    wet_slick_frame = _make_race_frame(
        game="GranTurismo7",
        current_lap=6,
        speed_kmh=145.0,
        tyre_compound="RH",
        tyre_temp_fl=62.0,
        tyre_temp_fr=63.0,
        tyre_temp_rl=61.0,
        tyre_temp_rr=61.5,
        track_wetness_pct=None,  # No GT7 rain sensor -> physics estimator must kick in!
        accel_slip_pct=7.5,
        tc_active=True,
    )
    eng._last_frame = wet_slick_frame
    eng._last_frame_mono = 1e9
    st_inter = eng.get_state(lang="de")
    assert st_inter.wetness_source == "physics"
    assert st_inter.crossover_status == "switch_to_inters"
    assert st_inter.change_tyres_recommended is True

    # Deterministic Plan A/B/C prioritizes Intermediate switch as Plan A
    plan_inter = _build_deterministic_variants(st_inter, "", "de")
    assert plan_inter.recommended_plan == "Plan A"
    assert "Intermediate" in plan_inter.variants[0].title

    # Extreme AWD slip + continuous TC + heavy pace drop triggers Full Wets crossover
    eng._lap_times_s.append(144.5)
    eng._accel_slip_samples.clear()
    eng._tc_samples.clear()
    for _ in range(15):
        eng._accel_slip_samples.append(13.0)
        eng._tc_samples.append(1)
    st_wets = eng.get_state(lang="de")
    assert st_wets.crossover_status == "switch_to_wets"

    # 3. Verify drying track on Intermediates recommends switch back to Slicks
    eng.update_config(RaceConfigUpdate(weather_override="dry", tyre_compound_override="inter"))
    dry_inter_frame = _make_race_frame(
        current_lap=10,
        tyre_temp_fl=101.0,
        tyre_temp_fr=100.0,
        tyre_temp_rl=99.0,
        tyre_temp_rr=99.0,
        track_wetness_pct=5.0,
    )
    eng._last_frame = dry_inter_frame
    st_slicks = eng.get_state(lang="de")
    assert st_slicks.crossover_status == "switch_to_slicks"
    plan_slicks = _build_deterministic_variants(st_slicks, "", "de")
    assert "Slicks" in plan_slicks.variants[0].title


def test_put_race_config_immediately_recalculates_tactical_plan(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # Load a realistic demo race scenario (Spa GT3, fuel_save ~28.2L for 10 laps)
        sim_res = client.post("/api/race/simulate", json={"scenario": "fuel_save", "generate_audio": False})
        assert sim_res.status_code == 200

        # Toggle mandatory_pit_stops -> 1: Plan A MUST immediately switch to mandatory pit stop!
        r1 = client.put("/api/race/config", json={"mandatory_pit_stops": 1, "mandatory_tyre_change": True})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["mandatory_stops_remaining"] == 1
        assert d1["latest_tactical_plan"] is not None
        assert d1["latest_tactical_plan"]["variants"][0]["pit_window"] != "Kein Stopp"
        assert "Pflicht" in d1["last_tactical_trigger"] or "Strategie-Option" in d1["last_tactical_trigger"]

        # Toggle mandatory_pit_stops back -> 0: Plan A MUST immediately return to fuel-save (No Stop)!
        r0 = client.put("/api/race/config", json={"mandatory_pit_stops": 0, "mandatory_tyre_change": False})
        assert r0.status_code == 200
        d0 = r0.json()
        assert d0["mandatory_stops_remaining"] == 0
        assert d0["latest_tactical_plan"] is not None
        assert "Kein" in d0["latest_tactical_plan"]["variants"][0]["pit_window"]
        assert "Stopp" in d0["latest_tactical_plan"]["variants"][0]["pit_window"]

        # Manual Pitwall rain override immediately updates tactical plan to Intermediates/Wets
        rw = client.put("/api/race/config", json={"weather_override": "wet", "tyre_compound_override": "slick"})
        assert rw.status_code == 200
        dw = rw.json()
        assert dw["crossover_status"] == "switch_to_inters"
        assert dw["latest_tactical_plan"] is not None
        assert "Intermediate" in dw["latest_tactical_plan"]["variants"][0]["title"]


def test_gravel_spikes_and_high_speed_straights_do_not_corrupt_weather_or_call_full_wets(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    # Start race in GT7 (empty tyre_compound -> active_tyre_category MUST be 'unknown', never assumed 'slick'!)
    eng.process_live_frame(_make_race_frame(game="GranTurismo7", current_lap=1, total_laps=7, speed_kmh=90.0, tyre_compound=""))
    eng._race_start_mono -= 60.0  # Past 45s opening window

    # 1. Corner-exit traction zone samples on wet track (95 km/h, throttle 80%, gear 2, cool tyres 60 C)
    for _ in range(20):
        eng.process_live_frame(
            _make_race_frame(
                game="GranTurismo7",
                current_lap=2,
                completed_laps=1,
                total_laps=7,
                speed_kmh=95.0,
                throttle=80.0,
                gear="2",
                tyre_compound="",
                tyre_temp_fl=60.0,
                tyre_temp_fr=60.5,
                tyre_temp_rl=59.5,
                tyre_temp_rr=59.0,
                accel_slip_pct=8.0,
                tc_active=1,
            )
        )

    # 2. High-speed straight (225 km/h, gear 5, 0% slip) MUST NOT flush buffer back to "dry"!
    for _ in range(150):
        eng.process_live_frame(
            _make_race_frame(
                game="GranTurismo7",
                current_lap=2,
                completed_laps=1,
                total_laps=7,
                speed_kmh=225.0,
                throttle=100.0,
                gear="5",
                tyre_compound="",
                tyre_temp_fl=60.0,
                tyre_temp_fr=60.2,
                tyre_temp_rl=59.8,
                tyre_temp_rr=59.5,
                accel_slip_pct=0.0,
                tc_active=0,
            )
        )

    st_straight = eng.get_state(lang="de")
    assert st_straight.active_tyre_category == "unknown"
    assert st_straight.weather_condition in ("damp", "wet")
    assert st_straight.crossover_status == "switch_to_inters"
    assert "momentan sind Intermediates die richtigen Reifen" in st_straight.crossover_recommendation

    # 3. Gravel trap / off-track wheelspin spikes (42 km/h or 48% slip) MUST be ignored — NEVER call Full Wets!
    for _ in range(40):
        eng.process_live_frame(
            _make_race_frame(
                game="GranTurismo7",
                current_lap=3,
                completed_laps=2,
                total_laps=7,
                speed_kmh=75.0,
                throttle=90.0,
                gear="2",
                tyre_compound="",
                tyre_temp_fl=60.0,
                tyre_temp_fr=60.0,
                tyre_temp_rl=59.5,
                tyre_temp_rr=59.5,
                accel_slip_pct=48.0,
                tc_active=1,
            )
        )
    st_gravel = eng.get_state(lang="de")
    assert st_gravel.weather_condition != "heavy_rain"
    assert st_gravel.crossover_status != "switch_to_wets"

    # 4. After 20s sustained persistence, radio speaks neutral GT7 wording ("momentan sind Intermediates...")
    eng._pending_crossover_since_mono -= 25.0
    alert_w = eng.process_live_frame(
        _make_race_frame(
            game="GranTurismo7",
            current_lap=3,
            completed_laps=2,
            total_laps=7,
            speed_kmh=140.0,
            throttle=70.0,
            gear="3",
            tyre_compound="",
            tyre_temp_fl=60.0,
            tyre_temp_fr=60.0,
            tyre_temp_rl=59.5,
            tyre_temp_rr=59.5,
        )
    )
    assert alert_w is not None
    assert alert_w.kind == "WEATHER_CROSSOVER"
    assert "momentan sind Intermediates die richtigen Reifen" in alert_w.radio_script
    assert "Wechsel auf Intermediates" not in alert_w.radio_script

    # 5. Final 2 laps MUST suppress all weather crossover calls
    eng._last_crossover_announced = "optimal"
    eng._alert_cooldowns.clear()
    eng.update_config(RaceConfigUpdate(weather_override="heavy_rain", tyre_compound_override="slick"))
    final_lap_alert = eng.process_live_frame(
        _make_race_frame(
            game="GranTurismo7",
            current_lap=6,
            completed_laps=5,
            total_laps=7,
            speed_kmh=140.0,
        )
    )
    assert final_lap_alert is None


def test_no_empty_position_gap_update_and_silence_after_race_finish(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))
    eng._last_frame = _make_race_frame(
        game="GranTurismo7",
        current_lap=4,
        completed_laps=3,
        position=14,
        gap_ahead_s=None,
        gap_behind_s=None,
        tyre_temp_fl=62.0,
        tyre_temp_fr=62.0,
        tyre_temp_rl=61.0,
        tyre_temp_rr=61.0,
    )
    eng._last_frame_mono = time.monotonic()
    eng._lap1_summary_done = True

    # Without opponent gaps or overheating tyres, never emit bare "Platz 14."!
    assert eng.on_lap_finished(108.0, 3.5) is None

    # After checkered flag / RACE_FINISH, stay completely silent
    fin = eng.process_live_frame(_make_race_frame(current_lap=7, completed_laps=7, position=14, flag_checkered=True))
    assert fin is not None and fin.kind == "RACE_FINISH"
    assert eng.on_lap_finished(107.0, 3.5) is None
    assert eng.check_post_lap_tactical_trigger(7) is None
    assert eng.check_live_tactical_trigger(_make_race_frame(current_lap=8, flag_fcy=True)) is None


def test_non_blocking_telemetry_worker_and_spatial_gap_resilience(tmp_path: Path):
    # 1. Verify queue capacity & non-blocking alert dispatch (slow 0.4s callback must NOT stall frame ingestion)
    db = Database(tmp_path / "test.db")
    slicer = LapSlicer(db=db)
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    started_alerts: list[str] = []

    async def slow_alert(alert, muted: bool) -> None:
        started_alerts.append(alert.kind)
        await asyncio.sleep(0.4)

    rec = TelemetryUDPReceiver(lap_slicer=slicer, race_engine=eng, on_urgent_race_alert=slow_alert)
    assert rec._queue.maxsize >= 2048

    async def _run() -> float:
        worker = asyncio.create_task(rec._worker_loop())
        t0 = time.monotonic()
        for i in range(15):
            rec.inject_external_frame(
                _make_race_frame(
                    ts_ms=1_000_000 + i * 20,
                    current_lap=2,
                    flag_yellow=(i == 0),
                    speed_kmh=140.0,
                )
            )
        while not rec._queue.empty():
            await asyncio.sleep(0.01)
        elapsed = time.monotonic() - t0
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
        for t in list(rec._bg_tasks):
            t.cancel()
        return elapsed

    elapsed_s = asyncio.run(_run())
    assert elapsed_s < 0.25, f"Worker loop blocked on slow callback ({elapsed_s:.2f}s)"
    assert "FLAG_YELLOW" in started_alerts

    # 2. Verify spatial gap detector & global forward re-sync in align_lap_spatially_to_reference
    n = 500
    angles = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
    r = 600.0
    ref_dist = np.linspace(0.0, 2.0 * np.pi * r, n)
    ref_df = pd.DataFrame(
        {
            "dist_m": ref_dist,
            "lap_time_s": np.linspace(0.0, 100.0, n),
            "speed_kmh": np.full(n, 160.0),
            "pos_x": r * np.cos(angles),
            "pos_y": np.zeros(n),
            "pos_z": r * np.sin(angles),
        }
    )
    assert has_trace_spatial_gap(ref_df, max_step_m=100.0) is False

    # Construct a corrupted lap missing the first 450m (single huge 450m teleport right after Start/Finish!)
    keep_idx = np.concatenate(([0], np.arange(65, n)))
    corrupt_df = pd.DataFrame(
        {
            "dist_m": np.linspace(0.0, ref_dist[-1], len(keep_idx)),
            "lap_time_s": np.linspace(0.0, 102.0, len(keep_idx)),
            "speed_kmh": np.full(len(keep_idx), 155.0),
            "pos_x": r * np.cos(angles[keep_idx]),
            "pos_y": np.zeros(len(keep_idx)),
            "pos_z": r * np.sin(angles[keep_idx]),
        }
    )
    assert has_trace_spatial_gap(corrupt_df, max_step_m=100.0) is True

    aligned_lap, clean_ref = align_lap_spatially_to_reference(corrupt_df, ref_df)
    # After the initial gap (~500m), the aligned 2D coordinates must sit right on top of ref_df (< 10m error)!
    tail_err = np.hypot(
        aligned_lap["pos_x"].to_numpy()[100:] - clean_ref["pos_x"].to_numpy()[100:],
        aligned_lap["pos_z"].to_numpy()[100:] - clean_ref["pos_z"].to_numpy()[100:],
    )
    assert float(np.median(tail_err)) < 10.0


def test_same_race_restart_resets_finish_lock_and_restores_all_radio_and_tactics(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    # Race #1 starts and finishes on Red Bull Ring in BMW M6 GT3
    a_start1 = eng.process_live_frame(
        _make_race_frame(game="GranTurismo7", track_id="rbr", car_id="3218", current_lap=1, completed_laps=0, position=14, speed_kmh=95.0)
    )
    assert a_start1 is not None and a_start1.kind == "RACE_START"

    a_fin1 = eng.process_live_frame(
        _make_race_frame(game="GranTurismo7", track_id="rbr", car_id="3218", current_lap=7, completed_laps=7, position=14, flag_checkered=True, speed_kmh=120.0)
    )
    assert a_fin1 is not None and a_fin1.kind == "RACE_FINISH"
    assert eng._race_finish_announced is True

    # Race #2 restarts on the EXACT SAME track & car -> finish lock MUST auto-reset!
    a_start2 = eng.process_live_frame(
        _make_race_frame(game="GranTurismo7", track_id="rbr", car_id="3218", current_lap=1, completed_laps=0, position=16, flag_checkered=False, speed_kmh=90.0)
    )
    assert eng._race_finish_announced is False
    assert a_start2 is not None and a_start2.kind == "RACE_START"
    assert "Platz 16" in a_start2.radio_script

    # Lap 1 summary and Lap 2 auto-tactics both work again in Race #2
    eng._last_frame = _make_race_frame(game="GranTurismo7", track_id="rbr", car_id="3218", current_lap=2, completed_laps=1, position=13, speed_kmh=160.0)
    a_lap1 = eng.on_lap_finished(109.5, 3.6)
    assert a_lap1 is not None and a_lap1.kind == "LAP1_SUMMARY"
    assert eng.check_post_lap_tactical_trigger(2) is not None


def test_dry_compounds_and_combined_pit_stop_tyre_auto_selection_with_manual_truth(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race", tyre_compound_override="soft", weather_override="wet"))
    eng._last_frame = _make_race_frame(game="GranTurismo7", current_lap=4, completed_laps=3, tyre_compound="", speed_kmh=130.0)
    eng._last_frame_mono = time.monotonic()

    st_pre = eng.get_state(lang="de")
    assert st_pre.active_tyre_category == "slick"
    assert st_pre.tyre_compound == "Soft (RS)"
    assert st_pre.effective_tyre_compound == "soft"
    assert st_pre.crossover_status == "switch_to_inters"
    assert st_pre.tyre_compound_assumed_on_pit is False

    # Case A: Driver set Soft at start (>60s ago), boxes on Inter recommendation without tapping -> auto-assumes Inter!
    eng._manual_tyre_set_mono = time.monotonic() - 120.0
    eng._register_completed_pit_stop()
    st_post_auto = eng.get_state(lang="de")
    assert st_post_auto.effective_tyre_compound == "inter"
    assert st_post_auto.active_tyre_category == "inter"
    assert st_post_auto.tyre_compound == "Intermediates (IM)"
    assert st_post_auto.tyre_compound_assumed_on_pit is True
    assert st_post_auto.crossover_status == "optimal"

    # Case B: Driver manually taps 'wet' -> manual selection is 100% truth & clears pit-assumed flag!
    eng.update_config(RaceConfigUpdate(tyre_compound_override="wet"))
    st_manual = eng.get_state(lang="de")
    assert st_manual.effective_tyre_compound == "wet"
    assert st_manual.active_tyre_category == "wet"
    assert st_manual.tyre_compound == "Full Wets (W)"
    assert st_manual.tyre_compound_assumed_on_pit is False

    # Case C: Driver manually picks 'hard' inside the pit lane (<60s ago) -> pit exit MUST NOT overwrite it!
    eng._last_pit_count_mono = 0.0
    eng.update_config(RaceConfigUpdate(tyre_compound_override="hard", weather_override="wet"))
    eng._register_completed_pit_stop()
    st_protected = eng.get_state(lang="de")
    assert st_protected.effective_tyre_compound == "hard"
    assert st_protected.tyre_compound == "Hard (RH)"
    assert st_protected.tyre_compound_assumed_on_pit is False


def test_drying_track_pace_improvement_pauses_wear_and_gt7_start_pos1_settles(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    # 1. Session #43 drying-track lap progression (115.3 -> 104.5 -> 107.0 -> 105.7) MUST report 'improving'
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race", weather_override="damp", tyre_compound_override="inter"))
    eng._last_frame = _make_race_frame(
        game="GranTurismo7",
        current_lap=7,
        completed_laps=6,
        tyre_wear_fl=0.0,
        tyre_wear_fr=0.0,
        tyre_wear_rl=0.0,
        tyre_wear_rr=0.0,
    )
    eng._last_frame_mono = time.monotonic()
    eng._stint_lap_times = [115.3, 111.752, 110.042, 107.281, 104.474, 106.96, 105.671]

    st_dry = eng.get_state(lang="de")
    assert st_dry.tyre_deg_status == "improving"
    assert st_dry.tyre_deg_delta_s < -5.0
    assert st_dry.tyre_deg_rate_s_per_lap < -0.5
    assert "trocknet ab" in st_dry.tyre_recommendation

    # Once tyres genuinely fall off AFTER the true stint best (104.474 -> 106.2 -> 107.5), cliff still triggers!
    eng._stint_lap_times.extend([106.2, 107.5])
    st_cliff = eng.get_state(lang="de")
    assert st_cliff.tyre_deg_status == "cliff"
    assert st_cliff.stint_base_lap_s == 104.474

    # 2. GT7 transient position=1 glitch on rolling start waits 2s so true grid position (Platz 6) is announced!
    eng2 = RaceStrategyEngine()
    eng2.update_config(RaceConfigUpdate(mode="race"))
    f_glitch = _make_race_frame(
        game="GranTurismo7",
        current_lap=1,
        completed_laps=0,
        current_lap_time_s=0.4,
        position=1,
        opponents_count=16,
        speed_kmh=90.0,
    )
    assert eng2.process_live_frame(f_glitch) is None  # Waits instead of announcing false "Platz 1"

    f_real = _make_race_frame(
        game="GranTurismo7",
        current_lap=1,
        completed_laps=0,
        current_lap_time_s=1.0,
        position=6,
        opponents_count=16,
        speed_kmh=105.0,
    )
    start_alert = eng2.process_live_frame(f_real)
    assert start_alert is not None and start_alert.kind == "RACE_START"
    assert "Platz 6" in start_alert.radio_script


def test_no_pit_lane_or_post_pit_overtakes_and_race_finish_timer(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race"))

    # Lap 1 start on P5
    assert eng.process_live_frame(_make_race_frame(current_lap=1, position=5, speed_kmh=140.0)).kind == "RACE_START"
    eng.process_live_frame(_make_race_frame(current_lap=2, completed_laps=1, position=5, speed_kmh=160.0))

    # 1. Pit-lane speed (< 95 km/h) while losing places from P5 -> P11 must NEVER trigger OVERTAKE_LOST
    eng.process_live_frame(_make_race_frame(current_lap=3, completed_laps=2, position=11, speed_kmh=78.0))
    eng._pending_position_since_mono = time.monotonic() - 10.0
    assert eng.process_live_frame(_make_race_frame(current_lap=3, completed_laps=2, position=11, speed_kmh=78.0)) is None

    # 2. Pit stop & exit: 45s post-pit cooldown silently syncs position to P12 without OVERTAKE_LOST
    eng.process_live_frame(_make_race_frame(current_lap=3, completed_laps=2, position=12, speed_kmh=60.0, is_in_pit_lane=True))
    exit_alert = eng.process_live_frame(_make_race_frame(current_lap=4, completed_laps=3, position=12, speed_kmh=150.0, is_in_pit_lane=False))
    assert exit_alert is None or exit_alert.kind == "PIT_EXIT_REMINDER"
    # Even 10s later at 180 km/h changing P12 -> P10 (others pitting) stays silent during 45s cooldown
    eng.process_live_frame(_make_race_frame(current_lap=4, completed_laps=3, position=10, speed_kmh=180.0))
    eng._pending_position_since_mono = time.monotonic() - 10.0
    assert eng.process_live_frame(_make_race_frame(current_lap=4, completed_laps=3, position=10, speed_kmh=180.0)) is None

    # 3. Race Finish sets race_finished=True and tracks race_finished_ago_s for 2-min preflight auto-reopen
    fin = eng.process_live_frame(_make_race_frame(current_lap=10, completed_laps=10, position=8, flag_checkered=True, speed_kmh=140.0))
    assert fin is not None and fin.kind == "RACE_FINISH"
    eng._race_finished_mono = time.monotonic() - 125.0
    st = eng.get_state(lang="de")
    assert st.race_finished is True
    assert st.race_finished_ago_s is not None and st.race_finished_ago_s >= 120.0


def test_spa_dry_baseline_rain_cooling_and_dynamic_dry_compound_recommendation(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            tyre_compound_override="medium",
            distance_override_mode="laps",
            distance_override_value=23,
            pit_stop_loss_s=36.0,
        )
    )
    eng._race_start_mono = time.monotonic() - 300.0
    eng._est_track_length_m = 7004.0  # Spa-Francorchamps

    # 1. Dry stint on Mediums at ~81 C builds dry temperature baseline (like Session #44!)
    for i in range(25):
        eng.process_live_frame(
            _make_race_frame(
                game="GranTurismo7",
                current_lap=5,
                completed_laps=4,
                speed_kmh=130.0,
                throttle=80.0,
                gear="3",
                accel_slip_pct=1.8,
                tc_active=False,
                tyre_temp_fl=81.0,
                tyre_temp_fr=81.5,
                tyre_temp_rl=81.0,
                tyre_temp_rr=81.5,
                tyre_compound="",
            )
        )
    assert eng._dry_tyre_temp_c is not None and eng._dry_tyre_temp_c >= 79.0

    # 2. Rain hits on Spa: tyres cool from 81 C -> 73 C (-8 C relative drop) & GT3 TC works hard while raw slip stays moderate
    eng._tyre_temp_samples.clear()
    eng._accel_slip_samples.clear()
    eng._tc_samples.clear()
    for _ in range(20):
        eng.process_live_frame(
            _make_race_frame(
                game="GranTurismo7",
                current_lap=11,
                completed_laps=10,
                speed_kmh=115.0,
                throttle=80.0,
                gear="3",
                accel_slip_pct=4.2,
                tc_active=True,
                tyre_temp_fl=73.0,
                tyre_temp_fr=73.0,
                tyre_temp_rl=73.5,
                tyre_temp_rr=73.5,
                tyre_compound="",
            )
        )
    st_rain = eng.get_state(lang="de")
    assert st_rain.crossover_status == "switch_to_inters"
    # 12s persistence on slicks triggers concrete Mediums -> Intermediates box call
    eng._pending_crossover_since_mono = time.monotonic() - 13.0
    rain_alert = eng.process_live_frame(
        _make_race_frame(
            game="GranTurismo7",
            current_lap=11,
            completed_laps=10,
            speed_kmh=115.0,
            throttle=80.0,
            gear="3",
            accel_slip_pct=4.2,
            tc_active=True,
            tyre_temp_fl=73.0,
            tyre_temp_fr=73.0,
            tyre_temp_rl=73.5,
            tyre_temp_rr=73.5,
            tyre_compound="",
        )
    )
    assert rain_alert is not None and rain_alert.kind == "WEATHER_CROSSOVER"
    assert "Intermediates" in rain_alert.radio_script
    assert "Mediums" in rain_alert.radio_script

    # 3. Dynamic Inter -> Slick compound recommendation:
    # Earlier 7-lap Medium stint degraded (cliff) + 10 Spa laps (~70 km) remaining + 36s pit loss -> recommends HARD (RH)!
    eng._last_dry_stint_compound = "medium"
    eng._last_dry_stint_laps = 7
    eng._last_dry_stint_deg_status = "cliff"
    eng._last_dry_stint_deg_rate = 0.45
    eng.update_config(RaceConfigUpdate(tyre_compound_override="inter", weather_override="dry"))
    eng._last_frame = _make_race_frame(
        game="GranTurismo7",
        current_lap=14,
        completed_laps=13,
        total_laps=23,
        remaining_laps=10,
        session_time_left_s=0.0,
        speed_kmh=150.0,
        tyre_temp_fl=88.0,
        tyre_temp_fr=88.0,
        tyre_temp_rl=88.0,
        tyre_temp_rr=88.0,
    )
    st_hard = eng.get_state(lang="de")
    assert st_hard.crossover_status == "switch_to_slicks"
    assert st_hard.recommended_dry_compound == "hard"
    assert "Hard (RH)" in st_hard.crossover_recommendation

    # Short 3-lap sprint (~21 km) after a healthy 7-lap Medium stint -> recommends SOFT (RS)!
    eng._last_dry_stint_deg_status = "fresh"
    eng._last_dry_stint_deg_rate = 0.05
    eng._last_frame = _make_race_frame(
        game="GranTurismo7",
        current_lap=21,
        completed_laps=20,
        total_laps=23,
        remaining_laps=3,
        session_time_left_s=0.0,
        speed_kmh=150.0,
        tyre_temp_fl=88.0,
        tyre_temp_fr=88.0,
        tyre_temp_rl=88.0,
        tyre_temp_rr=88.0,
    )
    st_soft = eng.get_state(lang="de")
    assert st_soft.crossover_status == "switch_to_slicks"
    assert st_soft.recommended_dry_compound == "soft"
    assert "Soft (RS)" in st_soft.crossover_recommendation


def test_driver_selectable_tactical_plan_a_b_c_and_auto_toggle(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # Select Plan B via API
        r1 = client.post(
            "/api/race/tactics/select",
            json={"plan_code": "Plan B", "plan_title": "Full Push & Late Splash", "generate_audio": False},
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["state"]["selected_plan_code"] == "Plan B"
        assert body1["state"]["selected_plan_title"] == "Full Push & Late Splash"
        assert "Plan B" in body1["alert"]["radio_script"]

        # Clicking Plan B again toggles cleanly back to Auto recommendation
        r2 = client.post(
            "/api/race/tactics/select",
            json={"plan_code": "Plan B", "plan_title": "Full Push & Late Splash", "generate_audio": False},
        )
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["state"]["selected_plan_code"] == ""
        assert body2["state"]["selected_plan_title"] == ""


def test_pre_race_briefing_on_preflight_save_and_live_game_laps_override_stale_manual(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # 1. Saving Preflight in Standby immediately populates Plan A / B / C with Stint-1 tyre recommendation
        r = client.put(
            "/api/race/config",
            json={
                "mode": "race",
                "distance_override_mode": "time_min",
                "distance_override_value": 60,
                "mandatory_pit_stops": 1,
                "pit_stop_loss_s": 30,
            },
        )
        assert r.status_code == 200
        st = r.json()
        plan = st["latest_tactical_plan"]
        assert plan is not None
        assert plan["model_used"] == "pre-race-briefing"
        assert len(plan["variants"]) == 3
        assert "Medium (RM)" in plan["variants"][0]["tyre_action"]

        # Switching to 2 mandatory stops (3 x 20 min stints) shifts Stint-1 recommendation to Soft (RS)!
        r_2stops = client.put(
            "/api/race/config",
            json={
                "mode": "race",
                "distance_override_mode": "time_min",
                "distance_override_value": 60,
                "mandatory_pit_stops": 2,
                "pit_stop_loss_s": 30,
            },
        )
        assert r_2stops.status_code == 200
        assert "Soft (RS)" in r_2stops.json()["latest_tactical_plan"]["variants"][0]["tyre_action"]

        # Choosing Soft (RS) + Spa track generates Soft -> Hard early undercut as Plan A!
        r_soft = client.put(
            "/api/race/config",
            json={
                "mode": "race",
                "distance_override_mode": "time_min",
                "distance_override_value": 60,
                "mandatory_pit_stops": 1,
                "pit_stop_loss_s": 30,
                "tyre_compound_override": "soft",
                "preflight_track_name": "Circuit de Spa-Francorchamps",
                "preflight_track_length_m": 7004.0,
            },
        )
        assert r_soft.status_code == 200
        st_soft_plan = r_soft.json()
        assert st_soft_plan["track_name"] == "Circuit de Spa-Francorchamps"
        assert st_soft_plan["effective_tyre_compound"] == "soft"
        assert st_soft_plan["active_tyre_category"] == "slick"
        assert "Soft (RS) → Hard (RH)" in st_soft_plan["latest_tactical_plan"]["variants"][0]["title"]

        # Choosing Hard (RH) generates Hard -> Soft late overcut as Plan A!
        r_hard = client.put(
            "/api/race/config",
            json={"tyre_compound_override": "hard"},
        )
        assert r_hard.status_code == 200
        assert "Hard (RH) → Soft (RS)" in r_hard.json()["latest_tactical_plan"]["variants"][0]["title"]

        # Switching to 0 mandatory stops clears stale mandatory_tyre_change & exposes standby laps_remaining_in_race!
        r_nostop = client.put(
            "/api/race/config",
            json={
                "distance_override_mode": "laps",
                "distance_override_value": 15,
                "mandatory_pit_stops": 0,
                "mandatory_tyre_change": True,
            },
        )
        assert r_nostop.status_code == 200
        ns = r_nostop.json()
        assert ns["config"]["mandatory_tyre_change"] is False
        assert ns["laps_remaining_in_race"] == 15.0
        assert ns["distance_source"] == "manual_laps"

        # GT7 track picker endpoint returns recent + catalog arrays
        r_tracks = client.get("/api/race/tracks")
        assert r_tracks.status_code == 200
        assert "recent" in r_tracks.json() and "gt7_catalog" in r_tracks.json()

    # 2. Live game laps (e.g. GT7 7-lap race) automatically beat a stale manual Preflight override!
    eng = RaceStrategyEngine()
    eng.update_config(RaceConfigUpdate(mode="race", distance_override_mode="laps", distance_override_value=15))
    eng.process_live_frame(
        _make_race_frame(
            game="GranTurismo7",
            current_lap=1,
            total_laps=7,
            remaining_laps=7,
            session_time_left_s=0.0,
            speed_kmh=150.0,
        )
    )
    st_live = eng.get_state(lang="de")
    assert st_live.distance_source == "simhub_laps"
    assert st_live.laps_remaining_in_race == 7.0


def test_allowed_tyre_compounds_restrict_strategy_and_crossover(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    settings.update_ai_settings(AISettingsUpdate(language="de"))

    from app.race.tactical_advisor import _build_pre_race_briefing

    eng = RaceStrategyEngine()
    # 1. Locking an already selected starting tyre automatically falls back to an allowed compound
    eng.update_config(RaceConfigUpdate(mode="race", tyre_compound_override="soft"))
    cfg = eng.update_config(RaceConfigUpdate(allowed_tyre_compounds=["hard", "medium", "inter", "wet"]))
    assert cfg.allowed_tyre_compounds == ["hard", "medium", "inter", "wet"]
    assert cfg.tyre_compound_override == "medium"

    # 2. AI sanity check must reject locked compounds
    assert eng.apply_pre_race_ai_start_tyre("soft") is False
    assert eng.apply_pre_race_ai_start_tyre("hard") is True
    assert eng.config.tyre_compound_override == "hard"

    # 3. _recommend_dry_compound must never return locked Soft even on a short final stint
    short_frame = _make_race_frame(
        game="GranTurismo7",
        track_length_m=4000.0,
        session_time_left_s=0.0,
        remaining_laps=4,
        total_laps=10,
        current_lap=7,
    )
    rec, reason = eng._recommend_dry_compound(short_frame, is_de=True)
    assert rec == "medium"
    assert "Soft gesperrt" in reason

    # 4. Pre-race briefing must never mention locked Soft (RS) in Plan A/B/C
    eng.update_config(
        RaceConfigUpdate(
            distance_override_mode="time_min",
            distance_override_value=60,
            mandatory_pit_stops=1,
            tyre_compound_override="hard",
        )
    )
    briefing = _build_pre_race_briefing(eng.get_state(lang="de"), lang="de")
    for v in briefing.variants:
        assert "Soft (RS)" not in v.title
        assert "Soft (RS)" not in v.tyre_action

    # 5. Single allowed dry compound builds timing-based Plan A/B/C solely on Hard (RH)
    eng.update_config(RaceConfigUpdate(allowed_tyre_compounds=["hard", "inter"]))
    briefing_single = _build_pre_race_briefing(eng.get_state(lang="de"), lang="de")
    assert all("Hard (RH)" in v.title for v in briefing_single.variants)
    assert all("Medium (RM)" not in v.title and "Soft (RS)" not in v.title for v in briefing_single.variants)



