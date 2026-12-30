from __future__ import annotations

import struct
from pathlib import Path

from fastapi.testclient import TestClient

from app.coach.radio_queue import PitRadioQueue
from app.config import AISettingsUpdate, settings
from app.ingest.gt7_udp_receiver import GT7_MAGIC, parse_gt7_decrypted_packet
from app.main import create_app
from app.models import TelemetryFrame
from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine, format_position_speech
from app.race.tactical_advisor import _build_deterministic_variants, _sanitize_radio_position_de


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
