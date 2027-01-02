from __future__ import annotations

import asyncio
import math
from pathlib import Path

from fastapi.testclient import TestClient

from app.analysis.delta_engine import analyze_lap_comparison
from app.ingest.demo_generator import create_demo_session
from app.ingest.lap_slicer import LapSlicer
from app.main import create_app
from app.models import TelemetryFrame
from app.storage.db import Database
from app.storage.parquet_store import load_lap_trace


def test_demo_session_analysis_identifies_top_two_focus_corners(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db = Database(tmp_path / "test.db")
    sid = create_demo_session(db)

    session = db.get_session(sid)
    assert session is not None
    laps = db.list_laps(sid)
    assert len(laps) == 6

    # Lap 4 is clean PB, Lap 6 has deliberate mistakes in La Source & Bruxelles
    lap4 = next(l for l in laps if l.lap_number == 4)
    lap6 = next(l for l in laps if l.lap_number == 6)
    assert lap6.lap_time_s > lap4.lap_time_s

    row4 = db.get_lap_row(lap4.id)
    row6 = db.get_lap_row(lap6.id)
    assert row4 and row6

    comp = analyze_lap_comparison(
        session=session,
        lap=lap6,
        reference_lap=lap4,
        lap_df=load_lap_trace(row6["parquet_path"]),
        ref_df=load_lap_trace(row4["parquet_path"]),
        max_focus_corners=2,
    )

    assert len(comp.corners) >= 6
    assert len(comp.top_focus_corners) == 2
    focus_names = [c.name for c in comp.top_focus_corners]
    assert any("La Source" in name for name in focus_names)
    assert any("Bruxelles" in name for name in focus_names)

    la_source = next(c for c in comp.corners if "La Source" in c.name)
    assert la_source.time_loss_s > 0.15
    assert la_source.brake_point_delta_m is not None and la_source.brake_point_delta_m < -6.0
    assert la_source.coasting_s > 0.25
    assert any(iss.code == "EARLY_BRAKE" for iss in la_source.issues)


def test_gt7_coordinate_fallback_and_post_lap_trigger_only_once(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db = Database(tmp_path / "gt7.db")

    triggered_laps: list[int] = []

    async def on_lap(session_id: int, lap_id: int, muted: bool) -> None:
        triggered_laps.append(lap_id)

    slicer = LapSlicer(db=db, on_lap_completed=on_lap)

    async def simulate_gt7_lap():
        radius = 250.0  # ~1570m oval
        steps = 200
        # Lap 1: track_pos_pct intentionally 0 (GT7 fallback via 3D coords)
        for i in range(steps):
            theta = (i / steps) * 2.0 * math.pi
            frame = TelemetryFrame(
                ts_ms=1000 + i * 200,
                game="GranTurismo7",
                track_id="tsukuba",
                track_name="Tsukuba Circuit",
                track_length_m=0.0,
                car_id="gt3_rs",
                car_model="Porsche 911 GT3 RS",
                current_lap=1,
                completed_laps=0,
                current_lap_time_s=i * 0.2,
                track_pos_pct=0.0,
                pos_x=radius * math.cos(theta),
                pos_y=0.0,
                pos_z=radius * math.sin(theta),
                speed_kmh=140.0 + 30.0 * math.sin(theta * 2.0),
                throttle=90.0 if math.sin(theta * 2.0) >= 0 else 0.0,
                brake=0.0 if math.sin(theta * 2.0) >= 0 else 70.0,
                gear="4",
                is_lap_valid=True,
                is_in_pit=False,
                is_in_pit_lane=False,
            )
            await slicer.process_frame(frame)

        # Mid-lap: post-lap callback MUST NOT have fired yet!
        assert len(triggered_laps) == 0

        # Cross Start/Finish into Lap 2
        finish_frame = TelemetryFrame(
            ts_ms=1000 + steps * 200,
            game="GranTurismo7",
            track_id="tsukuba",
            track_name="Tsukuba Circuit",
            track_length_m=0.0,
            car_id="gt3_rs",
            car_model="Porsche 911 GT3 RS",
            current_lap=2,
            completed_laps=1,
            current_lap_time_s=0.1,
            last_lap_time_s=40.0,
            track_pos_pct=0.0,
            pos_x=radius,
            pos_y=0.0,
            pos_z=0.0,
            speed_kmh=150.0,
            throttle=100.0,
            gear="4",
            is_lap_valid=True,
        )
        await slicer.process_frame(finish_frame)

    asyncio.run(simulate_gt7_lap())
    assert len(triggered_laps) == 1
    sessions = db.list_sessions(game="GranTurismo7")
    assert len(sessions) == 1
    assert sessions[0].track_length_m > 1200.0


def test_fastapi_endpoints_end_to_end(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr("app.config.settings.gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        sessions = client.get("/api/sessions").json()
        assert len(sessions) == 1
        sid = sessions[0]["id"]

        laps = client.get(f"/api/sessions/{sid}/laps").json()
        assert len(laps) == 6
        lap6_id = laps[-1]["id"]

        comp = client.get(f"/api/laps/{lap6_id}/compare").json()
        assert comp["total_delta_s"] > 0.3
        assert len(comp["top_focus_corners"]) == 2
        assert len(comp["traces"]["dist_m"]) > 500

        debrief = client.post(f"/api/laps/{lap6_id}/debrief", json={}).json()
        assert debrief["radio_script"]
        assert debrief["detailed_markdown"]
        assert len(debrief["focus_corners"]) >= 1

        chat = client.post(
            "/api/coach/chat",
            json={"lap_id": lap6_id, "question": "Wo verliere ich am meisten Zeit?"},
        ).json()
        assert "answer" in chat and len(chat["answer"]) > 20


def test_ai_settings_api_and_pit_radio_dsp(tmp_path: Path, monkeypatch):
    import numpy as np
    from app.coach.pit_radio import apply_pit_radio_dsp
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        res = client.put(
            "/api/settings/ai",
            json={
                "ai_provider": "openai_compatible",
                "ai_api_key": "sk-test-secret-123456",
                "ai_base_url": "https://api.example.com/v1",
                "ai_model": "gpt-4o-mini",
                "tts_provider": "gemini",
                "tts_voice_gender": "female",
                "radio_effect_preset": "gt3",
                "radio_beep_enabled": True,
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ai_provider"] == "openai_compatible"
        assert data["ai_api_key_set"] is True
        assert "secret" not in data["ai_api_key_preview"]
        assert data["ai_base_url"] == "https://api.example.com/v1"
        assert data["tts_voice_gender"] == "female"
        assert data["tts_voice_name"] == "Kore"
        assert data["radio_effect_preset"] == "gt3"

    # Verify pit-radio DSP preserves valid 16-bit audio and adds start/end radio beeps
    sr = 24000
    t = np.linspace(0, 0.5, sr // 2, dtype=np.float32)
    sine_i16 = (np.sin(2.0 * np.pi * 600.0 * t) * 16000.0).astype(np.int16)

    dry = apply_pit_radio_dsp(sine_i16, sample_rate=sr, preset="off", beep_enabled=True)
    gt3 = apply_pit_radio_dsp(sine_i16, sample_rate=sr, preset="gt3", beep_enabled=True)
    heavy = apply_pit_radio_dsp(sine_i16, sample_rate=sr, preset="heavy", beep_enabled=False)

    assert len(dry) == len(sine_i16)
    assert len(gt3) > len(sine_i16)  # includes start chirp + end roger-beep + squelch
    assert len(heavy) == len(sine_i16)
    assert int(np.max(np.abs(gt3))) > 5000
    assert int(np.max(np.abs(heavy))) > 5000


def test_lap_export_import_and_session_delete(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        sessions = client.get("/api/sessions").json()
        sid = sessions[0]["id"]
        laps = client.get(f"/api/sessions/{sid}/laps").json()
        best_lap = next(l for l in laps if l["lap_number"] == 4)

        # Export lap
        exp = client.get(f"/api/laps/{best_lap['id']}/export?driver_label=ProDriver")
        assert exp.status_code == 200
        exported = exp.json()
        assert exported["driver_label"] == "ProDriver"
        assert len(exported["trace"]["dist_m"]) > 500

        # Import exported lap as reference
        imp = client.post("/api/laps/import", json=exported)
        assert imp.status_code == 200
        imp_data = imp.json()
        assert imp_data["lap_id"] != best_lap["id"]

        refs = client.get("/api/reference-laps").json()
        assert len(refs) == 1
        assert refs[0]["driver_label"] == "ProDriver"

        # Compare lap 6 against imported reference lap
        lap6 = next(l for l in laps if l["lap_number"] == 6)
        comp = client.get(f"/api/laps/{lap6['id']}/compare?reference_lap_id={imp_data['lap_id']}").json()
        assert comp["total_delta_s"] > 0.3

        # Delete imported session
        d = client.delete(f"/api/sessions/{imp_data['session_id']}")
        assert d.status_code == 200
        assert client.get("/api/reference-laps").json() == []


def test_car_garage_local_cache_and_endpoints(tmp_path: Path, monkeypatch):
    from app.coach.car_garage import make_car_slug
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    slug = make_car_slug("Porsche 992 GT3 R")
    assert slug == "porsche_992_gt3_r"

    # Seed a mock PNG in local car garage cache
    settings.car_images_dir.mkdir(parents=True, exist_ok=True)
    fake_png = b"\x89PNG\r\n\x1a\n" + b"0" * 200
    (settings.car_images_dir / f"{slug}.png").write_bytes(fake_png)

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        garage = client.get("/api/cars/garage").json()
        assert slug in garage

        img = client.get(f"/api/cars/image/{slug}")
        assert img.status_code == 200
        assert img.headers["content-type"] == "image/png"

        # Requesting generate without force returns instant local cache hit
        gen = client.post("/api/cars/generate", json={"car_model": "Porsche 992 GT3 R"}).json()
        assert gen["ok"] is True
        assert gen["cached"] is True

        # Deleting removes it cleanly
        assert client.delete(f"/api/cars/image/{slug}").json()["deleted"] is True
        assert client.get("/api/cars/garage").json() == {}


def test_race_mode_strategy_flags_and_fuel_math(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # Simulate BOX NOW scenario
        res_box = client.post("/api/race/simulate", json={"scenario": "box_now", "generate_audio": False})
        assert res_box.status_code == 200
        body = res_box.json()
        assert body["alert"]["kind"] == "BOX_NOW"
        assert body["state"]["fuel_status"] == "box_now"
        assert body["state"]["refuel_required_l"] > 10.0
        assert body["state"]["change_tyres_recommended"] is True

        # Simulate BLUE FLAG / faster car behind urgent alert
        res_blue = client.post("/api/race/simulate", json={"scenario": "blue_flag", "generate_audio": False})
        assert res_blue.status_code == 200
        blue_body = res_blue.json()
        assert blue_body["alert"]["kind"] == "FLAG_BLUE"
        assert blue_body["alert"]["urgent"] is True
        assert blue_body["state"]["faster_car_behind"] is True
        assert "BLUE" in blue_body["state"]["active_flags"]

        # Update manual distance override & target PSI
        cfg = client.put(
            "/api/race/config",
            json={"distance_override_mode": "laps", "distance_override_value": 15, "target_tyre_psi": 27.0},
        )
        assert cfg.status_code == 200
        assert cfg.json()["distance_source"] == "manual_laps"
        assert cfg.json()["config"]["target_tyre_psi"] == 27.0

        # Request tactical Plan A / B / C variants
        tactics = client.post(
            "/api/race/tactics",
            json={"focus_note": "Undercut prüfen", "generate_audio": False},
        )
        assert tactics.status_code == 200
        t_data = tactics.json()
        assert len(t_data["variants"]) == 3
        assert sum(1 for v in t_data["variants"] if v["recommended"]) == 1
        assert t_data["radio_summary"]


def test_auth_spectator_and_driver_login(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        # 1. Default: auth disabled -> full driver access
        me = client.get("/api/auth/me").json()
        assert me["auth_enabled"] is False
        assert me["can_edit"] is True

        # 2. Configure driver password + enable auth with public LAN spectator
        cfg = client.put(
            "/api/auth/config",
            json={
                "auth_enabled": True,
                "allow_public_spectator": True,
                "driver_username": "driver",
                "driver_password": "secret-race-password",
            },
        )
        assert cfg.status_code == 200

        # 3. Unauthenticated request is now read-only Spectator
        spec_me = client.get("/api/auth/me").json()
        assert spec_me["auth_enabled"] is True
        assert spec_me["role"] == "spectator"
        assert spec_me["can_edit"] is False

        sessions = client.get("/api/sessions")
        assert sessions.status_code == 200
        sid = sessions.json()[0]["id"]
        laps = client.get(f"/api/sessions/{sid}/laps").json()
        lap_id = laps[-1]["id"]

        assert client.get("/api/race/state").status_code == 200
        assert client.post(f"/api/laps/{lap_id}/debrief", json={}).status_code == 200

        # Mutating / paid endpoints must return 403 for Spectator
        assert client.get("/api/settings/ai").status_code == 403
        assert client.post("/api/sessions/demo").status_code == 403
        assert client.put("/api/race/config", json={"mode": "race"}).status_code == 403
        assert client.post("/api/coach/chat", json={"lap_id": lap_id, "question": "Test?"}).status_code == 403

        # 4. Login as Driver -> Bearer token unlocks full access
        login = client.post(
            "/api/auth/login",
            json={"username": "driver", "password": "secret-race-password"},
        )
        assert login.status_code == 200
        driver_headers = {"Authorization": f"Bearer {login.json()['token']}"}

        drv_me = client.get("/api/auth/me", headers=driver_headers).json()
        assert drv_me["role"] == "driver"
        assert drv_me["can_edit"] is True
        assert client.get("/api/settings/ai", headers=driver_headers).status_code == 200

        # 5. Disable public spectator & create dedicated spectator user
        client.put(
            "/api/auth/config",
            json={"allow_public_spectator": False},
            headers=driver_headers,
        )
        client.post(
            "/api/auth/users",
            json={"username": "spotter", "password": "spotter-pass", "role": "spectator"},
            headers=driver_headers,
        )

        # Unauthenticated now gets anonymous / 401
        anon_me = client.get("/api/auth/me").json()
        assert anon_me["role"] == "anonymous"
        assert client.get("/api/sessions").status_code == 401

        # Spotter login grants read access (200) but still blocks driver edits (403)
        spot_login = client.post(
            "/api/auth/login",
            json={"username": "spotter", "password": "spotter-pass"},
        )
        assert spot_login.status_code == 200
        spot_headers = {"Authorization": f"Bearer {spot_login.json()['token']}"}
        assert client.get("/api/sessions", headers=spot_headers).status_code == 200
        assert client.get("/api/settings/ai", headers=spot_headers).status_code == 403


def test_race_config_persistence_and_driver_session_assignment(tmp_path: Path, monkeypatch):
    from app.config import settings
    from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    # 1. RaceConfig survives mode switches & engine reload (persisted to data/race_config.json)
    eng1 = RaceStrategyEngine()
    eng1.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="time_min",
            distance_override_value=45.0,
            safety_margin_laps=1.5,
            target_tyre_psi=27.3,
            urgent_flag_radio_enabled=False,
            auto_tactics_enabled=False,
        )
    )
    # Switching back to analysis ('auto') must preserve all race settings
    eng1.update_config(RaceConfigUpdate(mode="auto"))

    eng2 = RaceStrategyEngine()
    assert eng2.config.mode == "auto"
    assert eng2.config.distance_override_mode == "time_min"
    assert eng2.config.distance_override_value == 45.0
    assert eng2.config.safety_margin_laps == 1.5
    assert eng2.config.target_tyre_psi == 27.3
    assert eng2.config.urgent_flag_radio_enabled is False
    assert eng2.config.auto_tactics_enabled is False

    # 2. Sessions assigned to logged-in driver + unassigned detection + driver filter
    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        # Initial seeded demo has no logged-in driver -> unassigned
        unassigned = client.get("/api/sessions?driver=__unassigned__").json()
        assert len(unassigned) == 1
        assert unassigned[0]["driver_label"] == ""

        # Enable auth & sign in as 'Christian'
        client.put(
            "/api/auth/config",
            json={
                "auth_enabled": True,
                "allow_public_spectator": True,
                "driver_username": "Christian",
                "driver_password": "pw-christian",
            },
        )
        tok = client.post(
            "/api/auth/login",
            json={"username": "Christian", "password": "pw-christian"},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # Creating a session while logged in assigns it to 'Christian'
        created = client.post("/api/sessions/demo", headers=headers).json()
        assert created["driver_label"] == "Christian"

        # Filter by driver returns only Christian's session
        only_christian = client.get("/api/sessions?driver=Christian", headers=headers).json()
        assert len(only_christian) == 1
        assert only_christian[0]["id"] == created["id"]

        # Driver list reports Christian and unassigned presence
        drv_meta = client.get("/api/sessions/drivers", headers=headers).json()
        assert "Christian" in drv_meta["drivers"]
        assert drv_meta["has_unassigned"] is True

        # Assign previously unassigned session to Christian via PATCH
        patched = client.patch(
            f"/api/sessions/{unassigned[0]['id']}/driver",
            json={"driver_label": "Christian"},
            headers=headers,
        )
        assert patched.status_code == 200
        assert patched.json()["driver_label"] == "Christian"
        assert client.get("/api/sessions?driver=__unassigned__", headers=headers).json() == []


def test_instant_wheel_udp_commands_in_standby(tmp_path: Path, monkeypatch):
    import json
    from app.config import settings
    from app.ingest.udp_receiver import TelemetryUDPReceiver
    from app.race.strategy_engine import RaceStrategyEngine

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    db = Database(tmp_path / "wheel.db")
    slicer = LapSlicer(db=db)
    race_engine = RaceStrategyEngine()
    race_engine.config.mode = "race"
    triggered: list[tuple[str, bool, bool]] = []

    async def on_tactic(reason: str, force_speak: bool, muted: bool) -> None:
        triggered.append((reason, force_speak, muted))

    receiver = TelemetryUDPReceiver(
        lap_slicer=slicer,
        race_engine=race_engine,
        on_live_tactical_trigger=on_tactic,
    )

    # 1. Instant ToggleRadioMute in Standby (zero telemetry frames sent)
    receiver.handle_datagram(
        json.dumps(
            {
                "type": "command",
                "command": "toggle_radio_mute",
                "radio_muted": True,
                "strategy_request_seq": 0,
            }
        ).encode("utf-8")
    )
    st = receiver.get_live_status()
    assert st.simhub_connected is False
    assert st.radio_muted_by_wheel is True
    assert st.wheel_event_id == 1
    assert st.wheel_event_kind == "toggle_radio_mute"
    assert "muted" in st.wheel_event_message.lower() or "stumm" in st.wheel_event_message.lower()
    queued_ack = receiver._command_queue.get_nowait()
    assert queued_ack["command"] == "toggle_radio_mute"
    assert queued_ack["alert"].kind == "WHEEL_RADIO_MUTED"

    # 2. Instant RequestStrategyUpdate in Standby -> queues callback & prevents duplicate trigger
    receiver.handle_datagram(
        json.dumps(
            {
                "type": "command",
                "command": "request_strategy_update",
                "radio_muted": False,
                "strategy_request_seq": 2,
            }
        ).encode("utf-8")
    )
    st2 = receiver.get_live_status()
    assert st2.radio_muted_by_wheel is False
    assert st2.wheel_event_id == 2
    assert st2.wheel_event_kind == "request_strategy_update"
    assert not receiver._command_queue.empty()

    # Subsequent telemetry frame carrying the same seq=2 MUST NOT double-trigger
    dup_frame = TelemetryFrame(strategy_request_seq=2)
    assert race_engine.check_live_tactical_trigger(dup_frame) is None


def test_pit_confirm_toggle_suppresses_nagging_and_resets_on_pit_exit(tmp_path: Path, monkeypatch):
    import json
    from app.config import settings
    from app.ingest.udp_receiver import TelemetryUDPReceiver
    from app.race.strategy_engine import RaceStrategyEngine

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    db = Database(tmp_path / "pitconfirm.db")
    slicer = LapSlicer(db=db)
    race_engine = RaceStrategyEngine()
    race_engine.simulate_demo_scenario("box_now")

    receiver = TelemetryUDPReceiver(lap_slicer=slicer, race_engine=race_engine)

    # 0. In Practice/Analysis mode, confirm_pit_stop MUST be ignored so coaching radio is never interrupted!
    race_engine.config.mode = "practice"
    receiver.handle_datagram(
        json.dumps(
            {
                "type": "command",
                "command": "confirm_pit_stop",
                "radio_muted": False,
                "strategy_request_seq": 0,
                "pit_confirmed": True,
            }
        ).encode("utf-8")
    )
    assert race_engine.get_state().pit_confirmed is False
    assert receiver.get_live_status().wheel_event_id == 0

    # Switch back to Race mode for Pit Confirm test
    race_engine.config.mode = "race"
    # 1. Wheel presses ConfirmPitStop -> checklist generated & pit_confirmed=True
    # Simulate a rapid flood of 20 packets in <1ms -> server-side rate-limit must accept only the 1st!
    for i in range(20):
        receiver.handle_datagram(
            json.dumps(
                {
                    "type": "command",
                    "command": "confirm_pit_stop",
                    "radio_muted": False,
                    "strategy_request_seq": 0,
                    "pit_confirmed": (i % 2 == 0),
                }
            ).encode("utf-8")
        )
    st = race_engine.get_state()
    assert st.pit_confirmed is True
    assert receiver.get_live_status().wheel_event_id == 1
    assert ("Pit confirmed" in st.pit_confirm_checklist or "Box bestätigt" in st.pit_confirm_checklist)
    assert ("liters" in st.pit_confirm_checklist or "Liter" in st.pit_confirm_checklist)

    # 2. While pit_confirmed=True, post-lap BOX_NOW nagging is suppressed
    assert race_engine.on_lap_finished(138.0, 3.2) is None

    # 3. Entering and then exiting pit lane auto-resets pit_confirmed=False
    race_engine.process_live_frame(TelemetryFrame(is_in_pit_lane=True, session_is_race=True))
    assert race_engine.get_state().pit_confirmed is True
    race_engine.process_live_frame(TelemetryFrame(is_in_pit_lane=False, is_in_pit=False, session_is_race=True))
    assert race_engine.get_state().pit_confirmed is False
    assert race_engine.get_state().pit_confirm_checklist == ""

    # 4. REST endpoint toggle works for Stay Out as well
    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        res_on = client.post("/api/race/pit-confirm", json={"confirmed": True, "generate_audio": False})
        assert res_on.status_code == 200
        assert res_on.json()["state"]["pit_confirmed"] is True

        res_off = client.post("/api/race/pit-confirm", json={"confirmed": False, "generate_audio": False})
        assert res_off.status_code == 200
        assert res_off.json()["state"]["pit_confirmed"] is False
        assert res_off.json()["alert"]["kind"] == "STAY_OUT"


def test_multi_driver_endurance_rig_swap_without_stealing(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # 1. Single-browser 3-driver endurance swap works even without login enabled
        for name in ("Christian", "Alex", "Jonas"):
            r = client.post("/api/auth/rig-drivers", json={"driver_name": name})
            assert r.status_code == 200

        sw = client.put("/api/auth/rig-driver", json={"driver_name": "Christian"})
        assert sw.status_code == 200
        assert sw.json()["active_rig_driver"] == "Christian"
        assert set(sw.json()["rig_drivers"]) >= {"Christian", "Alex", "Jonas"}

        s1 = client.post("/api/sessions/demo").json()
        assert s1["driver_label"] == "Christian"

        # Quick 1-click driver swap to Jonas in the same browser
        client.put("/api/auth/rig-driver", json={"driver_name": "Jonas"})
        s2 = client.post("/api/sessions/demo").json()
        assert s2["driver_label"] == "Jonas"
        assert client.get("/api/live").json()["active_rig_driver"] == "Jonas"

        # 2. Multi-browser login safety: when auth is enabled and Jonas is active at the rig,
        # Alex logging in from Browser 2 MUST NOT steal the active rig seat from Jonas!
        client.put(
            "/api/auth/config",
            json={
                "auth_enabled": True,
                "allow_public_spectator": True,
                "driver_username": "Christian",
                "driver_password": "password1234",
            },
        )
        tok_c = client.post("/api/auth/login", json={"username": "Christian", "password": "password1234"}).json()["token"]
        hdr_c = {"Authorization": f"Bearer {tok_c}"}
        client.post(
            "/api/auth/users",
            json={"username": "Alex", "password": "password2345", "role": "driver"},
            headers=hdr_c,
        )

        # Browser 2 logs in as Alex -> Jonas MUST remain active_rig_driver!
        tok_a = client.post("/api/auth/login", json={"username": "Alex", "password": "password2345"}).json()["token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        assert client.get("/api/auth/me", headers=hdr_a).json()["active_rig_driver"] == "Jonas"

        # Explicit driver swap to Alex changes seat cleanly
        assert (
            client.put("/api/auth/rig-driver", json={"driver_name": "Alex"}, headers=hdr_a).json()["active_rig_driver"]
            == "Alex"
        )
        s3 = client.post("/api/sessions/demo", headers=hdr_a).json()
        assert s3["driver_label"] == "Alex"


def test_gt7_car_and_track_signature_detection(tmp_path: Path, monkeypatch):
    import json
    import numpy as np
    from app.analysis.gt7_catalog import (
        _SIGNATURES_PATH,
        identify_gt7_track,
        is_placeholder_track,
        resolve_gt7_car,
    )
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)

    # 1. Numeric GT7 car IDs resolve to real vehicle names & classes
    car_gt3, cls_gt3 = resolve_gt7_car("3600", "3600", "")
    assert "Porsche" in car_gt3 and "992" in car_gt3
    assert cls_gt3 == "Gr.3"

    car_sf, cls_sf = resolve_gt7_car("3529", "3529", "")
    assert "SF23" in car_sf
    assert cls_sf == "Gr.X"

    assert is_placeholder_track("DT__261228082724", "DT__261228082724") is True
    assert is_placeholder_track("gt7_monza", "Autodromo Nazionale Monza") is False

    # 2. Coordinate path signature accurately distinguishes Monza vs Monza No Chicane
    sigs = json.loads(_SIGNATURES_PATH.read_text(encoding="utf-8"))["signatures"]
    monza = next(s for s in sigs if s["official_name"] == "Autodromo Nazionale Monza")
    pts = np.asarray(monza["path"], dtype=np.float64)
    # Add realistic +/-2m racing-line offset
    match = identify_gt7_track(pts[:, 0] + 1.5, pts[:, 1] - 1.5, lap_length_m=5756.0, full_lap=True)
    assert match is not None
    assert match.track_name == "Autodromo Nazionale Monza"
    assert abs(match.length_m - 5756.0) < 10.0

    # Partial mid-lap identification (~40 points) also succeeds live on Lap 1
    partial = identify_gt7_track(pts[:40, 0], pts[:40, 1], full_lap=False)
    assert partial is not None
    assert "Monza" in partial.track_name


def test_gt7_catalog_status_and_local_override_refresh(tmp_path: Path, monkeypatch):
    import json
    from app.analysis.gt7_catalog import (
        clear_gt7_catalog_cache,
        get_gt7_catalog_status,
        resolve_gt7_car,
    )
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    clear_gt7_catalog_cache()

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        st = client.get("/api/gt7/catalog").json()
        assert st["cars_count"] >= 500
        assert st["tracks_count"] >= 80
        assert st["using_local_override"] is False

    # Simulate a local updated gt7_cars.json written by the auto-updater with a brand-new car ID 9999
    override_cars = {
        "cars": {
            "9999": {
                "name": "Future Prototype '27",
                "full_name": "Porsche Future Prototype '27",
                "manufacturer": "Porsche",
                "category": "Gr.1",
            }
        }
    }
    (tmp_path / "gt7_cars.json").write_text(json.dumps(override_cars), encoding="utf-8")
    clear_gt7_catalog_cache()

    name, cls = resolve_gt7_car("9999", "9999", "")
    assert name == "Porsche Future Prototype '27"
    assert cls == "Gr.1"
    assert get_gt7_catalog_status()["using_local_override"] is True

    # Restore clean cache for any subsequent tests
    (tmp_path / "gt7_cars.json").unlink()
    clear_gt7_catalog_cache()


def test_sessions_sorted_by_started_at_and_date_range_filter(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    db = Database()
    s_old = db.create_session(
        game="GranTurismo7",
        track_id="gt7_monza",
        track_name="Monza Old",
        track_length_m=5756.0,
        car_id="3600",
        car_model="Porsche 911 GT3 R",
    )
    s_mid = db.create_session(
        game="GranTurismo7",
        track_id="gt7_monza",
        track_name="Monza Mid",
        track_length_m=5756.0,
        car_id="3600",
        car_model="Porsche 911 GT3 R",
    )
    s_new = db.create_session(
        game="GranTurismo7",
        track_id="gt7_monza",
        track_name="Monza New",
        track_length_m=5756.0,
        car_id="3600",
        car_model="Porsche 911 GT3 R",
    )
    # Set explicit started_at timestamps (make old have a newer updated_at to prove started_at wins!)
    with db._connect() as conn:
        conn.execute(
            "UPDATE sessions SET started_at = '2026-12-01T10:00:00+00:00', updated_at = '2026-12-28T20:00:00+00:00' WHERE id = ?",
            (s_old,),
        )
        conn.execute("UPDATE sessions SET started_at = '2026-12-20T14:30:00+00:00' WHERE id = ?", (s_mid,))
        conn.execute("UPDATE sessions SET started_at = '2026-12-28T09:00:00+00:00' WHERE id = ?", (s_new,))

    # Verify strict descending started_at sort
    all_sessions = db.list_sessions()
    assert [s.id for s in all_sessions] == [s_new, s_mid, s_old]

    # Verify 14-day date_from / date_to filter via API
    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        r = client.get("/api/sessions?date_from=2026-12-15&date_to=2026-12-28")
        assert r.status_code == 200
        ids = [s["id"] for s in r.json()]
        assert ids == [s_new, s_mid]


def test_gt7_high_fuel_multiplier_pause_resilience_and_no_tyre_wear(tmp_path: Path, monkeypatch):
    from app.config import settings
    from app.race.strategy_engine import RaceStrategyEngine

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    eng = RaceStrategyEngine()
    eng.config.mode = "race"

    # Simulate GT7 6x fuel burn (~17.3 L/lap across 4 laps, zero tyre wear & pressure telemetry)
    for burn in (17.63, 17.61, 17.16, 16.81):
        eng.on_lap_finished(112.0, burn)

    # Current tank: 15.5 L left -> ~0.9 laps remaining (NOT 4-5 laps!)
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            speed_kmh=220.0,
            fuel=15.5,
            max_fuel=100.0,
            tyre_temp_fl=78.0,
            tyre_temp_fr=77.0,
            tyre_temp_rl=74.0,
            tyre_temp_rr=74.0,
            tyre_wear_fl=0.0,
            tyre_wear_fr=0.0,
            tyre_wear_rl=0.0,
            tyre_wear_rr=0.0,
            tyre_press_fl=0.0,
            tyre_press_fr=0.0,
            tyre_press_rl=0.0,
            tyre_press_rr=0.0,
        )
    )

    # Simulate transient GT7 pause frame reporting fuel=0.0 & speed=0.0
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            speed_kmh=0.0,
            fuel=0.0,
            max_fuel=100.0,
            tyre_temp_fl=78.0,
            tyre_temp_fr=77.0,
            tyre_temp_rl=74.0,
            tyre_temp_rr=74.0,
        )
    )

    st = eng.get_state()
    assert abs(st.fuel_l - 15.5) < 0.05  # Pause fuel=0 did NOT corrupt tank level!
    assert 16.5 <= st.fuel_per_lap_l <= 18.0
    assert 0.8 <= st.fuel_laps_remaining <= 1.0  # Matches GT7's ~0.9 laps!
    assert st.fuel_status == "box_now"
    assert st.tyre_wear_available is False
    assert st.tyre_pressure_available is False
    assert ("estimated via lap times" in st.tyre_recommendation or "Rundenzeiten geschätzt" in st.tyre_recommendation)


def test_pace_based_tyre_degradation_and_mandatory_pit_stops(tmp_path: Path, monkeypatch):
    from app.config import settings
    from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine
    from app.race.tactical_advisor import TacticalAdvisorService
    from app.coach.gemini_coach import GeminiCoachService

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=12,
            mandatory_pit_stops=1,
            mandatory_tyre_change=True,
        )
    )

    # Plenty of fuel for all 12 laps (100L, 4 L/lap), zero GT7 wear sensor
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            current_lap=1,
            speed_kmh=220.0,
            fuel=95.0,
            max_fuel=100.0,
            tyre_temp_fl=80.0,
            tyre_temp_fr=80.0,
            tyre_temp_rl=78.0,
            tyre_temp_rr=78.0,
        )
    )

    # Simulate progressive tyre drop-off (+0.0 -> +0.2 -> +0.6 -> +1.2 -> +1.5s/lap -> CLIFF!)
    # Include a single traffic outlier (+7s) in lap 3 to ensure outlier filtering works cleanly
    for lt in (110.0, 110.2, 117.5, 110.8, 111.3, 111.6):
        eng.on_lap_finished(lt, 4.0)

    st = eng.get_state()
    assert st.tyre_wear_available is False
    assert st.stint_laps == 6
    assert st.stint_base_lap_s == 110.0
    assert st.tyre_deg_delta_s >= 1.1
    assert st.tyre_deg_status == "cliff"
    assert st.change_tyres_recommended is True
    assert st.mandatory_stops_remaining == 1
    assert st.pit_stops_remaining >= 1

    # Tactical advisor MUST NOT tell driver to "drive to finish without stopping" while mandatory stop is open!
    advisor = TacticalAdvisorService(GeminiCoachService())
    plan = advisor.generate_tactical_plans(st)
    assert len(plan.variants) == 3
    assert "Kein Stopp nötig" not in plan.variants[0].pit_window

    # Complete the pit stop (enter pit lane after racing -> exit pit lane) -> mandatory count +1 & stint resets!
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            is_in_pit_lane=True,
            speed_kmh=55.0,
            fuel=90.0,
            max_fuel=100.0,
        )
    )
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            is_in_pit_lane=False,
            speed_kmh=140.0,
            fuel=90.0,
            max_fuel=100.0,
        )
    )
    st_after = eng.get_state()
    assert st_after.pit_stops_completed == 1
    assert st_after.mandatory_stops_remaining == 0
    assert st_after.stint_laps == 0
    assert st_after.tyre_deg_status == "unknown"


def test_refuel_counts_mandatory_stop_and_fuelsave_beats_last_lap_splash(tmp_path: Path, monkeypatch):
    from app.coach.gemini_coach import GeminiCoachService
    from app.config import settings
    from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine
    from app.race.tactical_advisor import TacticalAdvisorService

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=10,
            mandatory_pit_stops=1,
        )
    )

    # Stint 1: 5 laps at 17 L/lap -> tank drops from 100L to 15L (GT7 omits IsInPitLane!)
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            current_lap=5,
            completed_laps=4,
            speed_kmh=210.0,
            fuel=15.0,
            max_fuel=100.0,
        )
    )
    for _ in range(4):
        eng.on_lap_finished(112.0, 17.0)

    # Pit stop on Lap 6: tank suddenly fills from 15L -> 64L (NO IsInPitLane flag sent!)
    # 4 laps left in 10-lap race -> needs ~68L at full push, missing only ~4-6L!
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            current_lap=6,
            completed_laps=5,
            is_in_pit_lane=False,
            speed_kmh=180.0,
            fuel=64.0,
            max_fuel=100.0,
        )
    )

    st = eng.get_state()
    # 1. Refuel jump MUST have automatically counted the completed mandatory pit stop!
    assert st.pit_stops_completed == 1
    assert st.mandatory_stops_remaining == 0

    # 2. Missing ~4-6L over 4 laps MUST recommend FUEL SAVE (target L/lap), NOT an extra pit stop!
    assert st.fuel_status == "fuel_save"
    assert st.fuel_save_possible is True
    assert st.pit_stops_remaining == 0
    assert st.fuel_target_per_lap_l is not None and 14.5 <= st.fuel_target_per_lap_l <= 16.0
    assert 0.5 <= st.fuel_save_per_lap_l <= 2.5
    assert ("SAVE FUEL" in st.pit_recommendation or "SPRIT SPAREN" in st.pit_recommendation)

    # 3. Tactical advisor MUST make Plan A = Fuel Save (recommended=True), NOT splash-and-dash!
    plan = TacticalAdvisorService(GeminiCoachService()).generate_tactical_plans(st)
    assert plan.recommended_plan == "Plan A"
    assert ("Fuel Save" in plan.variants[0].title or "Sprit sparen" in plan.variants[0].title)
    assert plan.variants[0].recommended is True


def test_early_lap2_full_race_stop_reduction_vs_pit_loss(tmp_path: Path, monkeypatch):
    from app.coach.gemini_coach import GeminiCoachService
    from app.config import settings
    from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine
    from app.race.tactical_advisor import TacticalAdvisorService

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    eng = RaceStrategyEngine()
    eng.update_config(
        RaceConfigUpdate(
            mode="race",
            distance_override_mode="laps",
            distance_override_value=12,
            mandatory_pit_stops=1,
            pit_stop_loss_s=28.0,
        )
    )

    # Lap 2 of 12 (10 laps remaining), 100L tank, currently 81L left, burning 19.0 L/lap:
    # Full push needs ~209L total -> 81L + 96L (1 stop) = 177L -> would require 2 STOPS!
    # Early fuel-save target for 1 STOP: 177L / 10.15 = 17.44 L/lap (-8.2% burn!)
    # Pace cost ~4.2s over 10 laps vs 28s pit stop -> +23.8s NET GAIN!
    eng.process_live_frame(
        TelemetryFrame(
            game="GranTurismo7",
            track_id="gt7_monza",
            car_id="3600",
            session_is_race=True,
            current_lap=2,
            completed_laps=1,
            speed_kmh=230.0,
            fuel=81.0,
            max_fuel=100.0,
        )
    )
    eng.on_lap_finished(111.5, 19.0)

    st = eng.get_state()
    assert st.fuel_save_possible is True
    assert st.fuel_save_target_stops == 1  # Reduces 2 stops -> 1 stop right on Lap 2!
    assert st.pit_stops_remaining == 1
    assert st.fuel_target_per_lap_l is not None and 17.0 <= st.fuel_target_per_lap_l <= 17.8
    assert st.fuel_save_net_gain_s > 15.0
    assert st.fuel_status == "fuel_save"
    assert ("1 vs 2 stops" in st.pit_recommendation or "1 statt 2 Stopps" in st.pit_recommendation)

    plan = TacticalAdvisorService(GeminiCoachService()).generate_tactical_plans(st)
    assert plan.recommended_plan == "Plan A"
    assert ("1-stop instead of 2" in plan.variants[0].title or "1-Stopp statt 2" in plan.variants[0].title)


def test_local_piper_tts_lazy_lifecycle_dsp_and_gemini_fallback(tmp_path: Path, monkeypatch):
    import io
    import wave
    import numpy as np
    from app.coach.local_models import LocalModelManager
    from app.coach.pit_radio import PitRadioService
    from app.config import AISettingsUpdate, resolve_voice_name, settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    # 1. Generic LocalModelManager lazy-loads once and unloads cleanly
    mgr = LocalModelManager(idle_timeout_s=60.0)
    loads = {"n": 0}

    def _loader():
        loads["n"] += 1
        return {"id": loads["n"]}

    m1 = mgr.get_or_load("tts:test", _loader)
    m2 = mgr.get_or_load("tts:test", _loader)
    assert m1 is m2 and loads["n"] == 1
    assert mgr.is_loaded("tts:test") is True
    assert mgr.unload("tts:test") is True
    assert mgr.is_loaded("tts:test") is False

    # 2. Voice preset resolution for local_piper respects language & gender
    assert resolve_voice_name("local_piper", "male", "", lang="de") == "de_DE-thorsten-medium"
    assert resolve_voice_name("local_piper", "female", "", lang="de") == "de_DE-kerstin-medium"
    assert resolve_voice_name("local_piper", "male", "", lang="en") == "en_US-joe-medium"
    assert resolve_voice_name("local_piper", "female", "", lang="en") == "en_US-kristin-medium"

    # Build a valid 22050 Hz mono PCM WAV fixture as mocked Piper output
    seen_scales: list[float] = []

    def _fake_piper_wav(text: str, voice_name: str, *, length_scale: float = 0.87):
        seen_scales.append(length_scale)
        sr = 22050
        t = np.linspace(0.0, 0.25, int(sr * 0.25), endpoint=False, dtype=np.float32)
        pcm = (np.sin(2.0 * np.pi * 440.0 * t) * 12000.0).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())
        return buf.getvalue(), "audio/wav"

    radio = PitRadioService()
    monkeypatch.setattr(radio.piper, "is_available", lambda: True)
    monkeypatch.setattr(radio.piper, "synthesize_wav_bytes", _fake_piper_wav)

    # 3. Direct local_piper synthesis runs through GT3 DSP without any API key and applies speech rate
    settings.update_ai_settings(
        AISettingsUpdate(
            tts_provider="local_piper",
            tts_voice_gender="male",
            tts_speech_rate="fast",
            language="de",
            radio_effect_preset="gt3",
            radio_beep_enabled=True,
        )
    )
    out = radio.synthesize_radio_wav("Box diese Runde.", filename_stem="test_local_piper", lang="de")
    assert out is not None and out.exists() and out.stat().st_size > 1000
    assert radio.last_tts_backend == "local_piper"
    assert seen_scales and abs(seen_scales[-1] - 0.80) < 0.01

    # 4. Automatic Piper fallback kicks in when Gemini hits 429 / returns None
    settings.update_ai_settings(AISettingsUpdate(tts_provider="gemini", language="de"))
    monkeypatch.setattr(radio, "_synthesize_gemini", lambda text, voice: None)
    out_fb = radio.synthesize_radio_wav("Gelbe Flagge Sektor eins.", filename_stem="test_piper_fb", lang="de")
    assert out_fb is not None and out_fb.exists()
    assert radio.last_tts_backend == "local_piper_fallback"

    # 5. Status endpoint responds cleanly
    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        r = client.get("/api/radio/local-tts/status?lang=de")
        assert r.status_code == 200
        body = r.json()
        assert body["voice"] == "de_DE-thorsten-medium"
        assert "status" in body


def test_gemini_tts_cascade_cooldown_and_content_cache(tmp_path: Path, monkeypatch):
    import sys
    import types
    import numpy as np
    from app.coach.pit_radio import PitRadioService
    from app.config import AISettingsUpdate, settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    settings.update_ai_settings(
        AISettingsUpdate(
            ai_api_key="test-key-123",
            tts_provider="gemini",
            tts_model="gemini-3.8-flash-lite-tts",
            language="de",
            radio_effect_preset="gt3",
            radio_beep_enabled=True,
        )
    )

    pcm_bytes = (np.zeros(4000, dtype=np.int16)).tobytes()
    attempted_models: list[str] = []
    fail_models: set[str] = {"gemini-3.8-flash-lite-tts"}

    class _FakeInlineData:
        data = pcm_bytes
        mime_type = "audio/pcm"

    class _FakePart:
        inline_data = _FakeInlineData()

    class _FakeContent:
        parts = [_FakePart()]

    class _FakeCandidate:
        content = _FakeContent()

    class _FakeResponse:
        candidates = [_FakeCandidate()]

    class _FakeModels:
        def generate_content(self, *, model, contents, config):
            attempted_models.append(model)
            if model in fail_models:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded")
            return _FakeResponse()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.models = _FakeModels()

    fake_genai = types.ModuleType("google.genai")
    fake_genai.Client = _FakeClient  # type: ignore[attr-defined]
    fake_types = types.ModuleType("google.genai.types")
    for name in ("GenerateContentConfig", "SpeechConfig", "VoiceConfig", "PrebuiltVoiceConfig"):
        setattr(fake_types, name, lambda **kw: kw)
    fake_genai.types = fake_types  # type: ignore[attr-defined]
    fake_google = sys.modules.get("google") or types.ModuleType("google")
    monkeypatch.setattr(fake_google, "genai", fake_genai, raising=False)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    radio = PitRadioService()

    def _fake_piper_wav(text: str, voice_name: str, *, length_scale: float = 0.87):
        return pcm_bytes, "audio/pcm"

    monkeypatch.setattr(radio.piper, "is_available", lambda: True)
    monkeypatch.setattr(radio.piper, "synthesize_wav_bytes", _fake_piper_wav)

    # 1. Normal call on configured model succeeds and is cached
    fail_models.clear()
    wav1 = radio.synthesize_radio_wav("Box bestätigt, wir warten auf dich.", filename_stem="call1", lang="de")
    assert wav1 is not None and wav1.exists()
    assert radio.last_tts_backend == "gemini"
    assert radio.last_gemini_model == "gemini-3.8-flash-lite-tts"
    assert attempted_models == ["gemini-3.8-flash-lite-tts"]

    # 2. Second call with IDENTICAL text: served directly from content-hash cache (0 new API calls!)
    wav2 = radio.synthesize_radio_wav("Box bestätigt, wir warten auf dich.", filename_stem="call2", lang="de")
    assert wav2 == wav1
    assert radio.last_tts_backend == "cache"
    assert len(attempted_models) == 1

    # 3. On 429, configured model enters cooldown and falls back directly to local Piper (no model cascade)
    fail_models.add("gemini-3.8-flash-lite-tts")
    wav3 = radio.synthesize_radio_wav("Achtung Boxeneinfahrt, Tempo runter.", filename_stem="call3", lang="de")
    assert wav3 is not None and wav3.exists()
    assert radio.last_tts_backend == "local_piper_fallback"
    assert attempted_models == ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-lite-tts"]

    # 4. Subsequent call during cooldown skips Gemini API completely and uses local Piper immediately
    wav4 = radio.synthesize_radio_wav("Gelbe Flagge Sektor zwei.", filename_stem="call4", lang="de")
    assert wav4 is not None and wav4.exists()
    assert radio.last_tts_backend == "local_piper_fallback"
    assert len(attempted_models) == 2


def test_google_cloud_tts_chirp3_synthesis_and_cache(tmp_path: Path, monkeypatch):
    import base64
    import io
    import wave
    import httpx
    import numpy as np
    from app.coach.pit_radio import PitRadioService
    from app.config import AISettingsUpdate, resolve_voice_name, settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    assert resolve_voice_name("google_cloud_tts", "male", "", lang="de") == "de-DE-Chirp3-HD-Charon"
    assert resolve_voice_name("google_cloud_tts", "female", "", lang="de") == "de-DE-Chirp3-HD-Kore"
    assert resolve_voice_name("google_cloud_tts", "male", "", lang="en") == "en-US-Chirp3-HD-Charon"

    settings.update_ai_settings(
        AISettingsUpdate(
            ai_api_key="cloud-api-key",
            tts_provider="google_cloud_tts",
            tts_voice_gender="male",
            language="de",
            radio_effect_preset="gt3",
            radio_beep_enabled=True,
        )
    )

    # Create valid 24kHz WAV payload encoded as base64 like Google Cloud TTS LINEAR16
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes((np.zeros(4800, dtype=np.int16)).tobytes())
    b64_wav = base64.b64encode(buf.getvalue()).decode("ascii")

    captured: list[dict] = []

    class _FakeResp:
        status_code = 200
        text = "ok"

        def json(self):
            return {"audioContent": b64_wav}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            captured.append({"url": url, "headers": headers, "json": json})
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    radio = PitRadioService()
    wav1 = radio.synthesize_radio_wav("Box diese Runde für Softs.", filename_stem="gcloud_1", lang="de")
    assert wav1 is not None and wav1.exists() and wav1.stat().st_size > 1000
    assert radio.last_tts_backend == "google_cloud_tts"
    assert len(captured) == 1
    assert captured[0]["url"] == "https://texttospeech.googleapis.com/v1/text:synthesize"
    assert captured[0]["headers"]["X-Goog-Api-Key"] == "cloud-api-key"
    assert captured[0]["json"]["voice"] == {"languageCode": "de-DE", "name": "de-DE-Chirp3-HD-Charon"}

    # Second identical call hits content-hash cache (0 HTTP calls)
    wav2 = radio.synthesize_radio_wav("Box diese Runde für Softs.", filename_stem="gcloud_2", lang="de")
    assert wav2 == wav1
    assert radio.last_tts_backend == "cache"
    assert len(captured) == 1


def test_normalize_speech_text_for_tts():
    from app.coach.pit_radio import normalize_speech_text

    de = normalize_speech_text(
        "Runde 4 - +0.658s vs. Ref: 0.08s. Bremse ca. 10-15m später, spare 15–20s (noch 2.4L, −15%, 2.1 L/Runde), 44,5 und 27.3 PSI bei 1:48.520.",
        "de",
    )
    assert "Runde 4, plus 0 Komma 66 Sekunden" in de
    assert "gegenüber Referenz 0 Komma 0 8 Sekunden" in de
    assert "circa 10 bis 15 Meter" in de
    assert "15 bis 20 Sekunden" in de
    assert "minus 15%" in de
    assert "2 Komma 4 Liter" in de
    assert "2 Komma 1 Liter pro Runde" in de
    assert "44 Komma 5" in de
    assert "27 Komma 3 PSI" in de
    assert "1 Minute 48 Komma 52" in de

    de_ord = normalize_speech_text(
        "Im 5. Gang durch die 2. Kurve, in der 3. Runde auf dem 4. Platz. Runde 5. Weiter so!",
        "de",
    )
    assert "Im fünften Gang" in de_ord
    assert "die zweite Kurve" in de_ord
    assert "in der dritten Runde" in de_ord
    assert "auf dem vierten Platz" in de_ord
    assert "Runde 5. Weiter so!" in de_ord

    en = normalize_speech_text("Lap 4 - -0.240s vs. Ref: 0.84s. Brake 10-15m later, 2.4L left (2.1 L/lap).", "en")
    assert "Lap 4, minus 0.24 seconds" in en
    assert "versus reference 0.84 seconds" in en
    assert "10 to 15 meters" in en
    assert "2.4 liters" in en
    assert "2.1 liters per lap" in en
