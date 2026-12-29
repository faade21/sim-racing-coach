from __future__ import annotations

import json
import math
import socket
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from app.analysis.gt7_catalog import is_placeholder_track
from app.config import GT7UDPSettingsState, settings
from app.ingest.gt7_udp_receiver import (
    GT7_MAGIC,
    GT7NativeUDPReceiver,
    decrypt_gt7_packet,
    encrypt_gt7_packet_for_test,
    parse_gt7_decrypted_packet,
)
from app.ingest.lap_slicer import LapSlicer
from app.ingest.udp_receiver import TelemetryUDPReceiver
from app.main import create_app
from app.models import TelemetryFrame
from app.storage.db import Database


def _build_synthetic_gt7_plain(
    *,
    size: int = 296,
    packet_id: int = 100,
    pos: tuple[float, float, float] = (12.5, 1.2, -45.0),
    rpms: float = 6850.0,
    max_rpm: int = 8200,
    fuel: float = 42.5,
    max_fuel: float = 100.0,
    speed_mps: float = 50.0,
    current_lap: int = 2,
    total_laps: int = 10,
    last_lap_ms: int = 92450,
    best_lap_ms: int = 91800,
    position: int = 3,
    opponents: int = 16,
    flags: int = 0x0001,  # CarOnTrack
    gear_low_nibble: int = 4,
    throttle_byte: int = 255,
    brake_byte: int = 0,
    car_id: int = 3467,
    wheel_rad: float = 0.0,
    raw_throttle_byte: int = 0,
    actuated_brake_byte: int = 0,
) -> bytes:
    buf = bytearray(size)
    struct.pack_into("<I", buf, 0x00, GT7_MAGIC)
    struct.pack_into("<3f", buf, 0x04, *pos)
    struct.pack_into("<f", buf, 0x3C, rpms)
    struct.pack_into("<f", buf, 0x44, fuel)
    struct.pack_into("<f", buf, 0x48, max_fuel)
    struct.pack_into("<f", buf, 0x4C, speed_mps)
    struct.pack_into("<4f", buf, 0x60, 82.0, 84.5, 79.0, 80.5)
    struct.pack_into("<i", buf, 0x70, packet_id)
    struct.pack_into("<h", buf, 0x74, current_lap)
    struct.pack_into("<h", buf, 0x76, total_laps)
    struct.pack_into("<i", buf, 0x78, best_lap_ms)
    struct.pack_into("<i", buf, 0x7C, last_lap_ms)
    struct.pack_into("<h", buf, 0x84, position)
    struct.pack_into("<h", buf, 0x86, opponents)
    struct.pack_into("<H", buf, 0x8A, max_rpm)
    struct.pack_into("<H", buf, 0x8E, flags)
    buf[0x90] = gear_low_nibble & 0x0F
    buf[0x91] = throttle_byte
    buf[0x92] = brake_byte
    struct.pack_into("<i", buf, 0x124, car_id)
    if size >= 316:
        struct.pack_into("<f", buf, 0x128, wheel_rad)
    if size >= 344:
        buf[0x13C] = raw_throttle_byte & 0xFF
        buf[0x13D] = actuated_brake_byte & 0xFF
    return bytes(buf)


def test_gt7_salsa20_decrypt_and_parse_all_packet_types() -> None:
    for ptype, size in (("A", 296), ("B", 316), ("~", 344)):
        plain = _build_synthetic_gt7_plain(
            size=size,
            packet_id=42,
            speed_mps=55.0,
            flags=(1 << 0) | (1 << 11),  # CarOnTrack + TCSActive
            wheel_rad=math.radians(-32.5) if size >= 316 else 0.0,
        )
        wire = encrypt_gt7_packet_for_test(plain, packet_type=ptype, iv1=0xCAFEBABE)
        # Even if preferred_type doesn't match, auto-detection must decrypt cleanly
        dec = decrypt_gt7_packet(wire, preferred_type="A")
        assert dec is not None
        assert len(dec) == size

        parsed = parse_gt7_decrypted_packet(dec)
        assert parsed is not None
        assert parsed["packet_id"] == 42
        assert abs(parsed["speed_kmh"] - 198.0) < 0.01
        assert parsed["car_id"] == "3467"
        assert parsed["gear"] == "4"
        assert parsed["throttle"] == 100.0
        assert parsed["car_on_track"] is True
        assert parsed["is_paused"] is False
        assert parsed["tc_active"] is True
        assert parsed["last_lap_time_s"] == 92.45
        if size >= 316:
            assert abs(parsed["steer_deg"] - (-32.5)) < 0.05


def test_gt7_native_flags_drop_paused_and_loading_frames() -> None:
    emitted: list[TelemetryFrame] = []
    rx = GT7NativeUDPReceiver(on_frame=emitted.append)
    rx._cfg = GT7UDPSettingsState(enabled=True, forward_enabled=False)

    # 1. Active on-track frame -> emitted
    p1 = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(packet_id=10, flags=(1 << 0), current_lap=2),
        packet_type="A",
    )
    rx.handle_raw_datagram(p1, ("192.168.1.50", 33739))
    assert len(emitted) == 1
    assert emitted[0].game == "GranTurismo7"
    assert emitted[0].track_id == "GT7_NATIVE"
    assert is_placeholder_track(emitted[0].track_id, emitted[0].track_name) is True
    assert emitted[0].car_id == "3467"

    # 2. Paused frame (CarOnTrack + Paused) -> NOT emitted, status flags updated
    p2 = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(packet_id=11, flags=(1 << 0) | (1 << 1), fuel=0.0),
        packet_type="A",
    )
    rx.handle_raw_datagram(p2, ("192.168.1.50", 33739))
    assert len(emitted) == 1
    status = rx.get_status_dict()
    assert status["is_paused"] is True
    assert status["connected"] is True

    # 3. Loading screen frame -> NOT emitted
    p3 = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(packet_id=12, flags=(1 << 2)),
        packet_type="A",
    )
    rx.handle_raw_datagram(p3, ("192.168.1.50", 33739))
    assert len(emitted) == 1

    # 4. Unpaused back on track -> emitted cleanly
    p4 = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(packet_id=13, flags=(1 << 0) | (1 << 11), fuel=41.8, size=316, wheel_rad=math.radians(18.0)),
        packet_type="B",
    )
    rx.handle_raw_datagram(p4, ("192.168.1.50", 33739))
    assert len(emitted) == 2
    assert abs(emitted[1].fuel - 41.8) < 0.01
    assert emitted[1].tc_active == 1
    assert emitted[1].steer_angle_deg is not None and abs(emitted[1].steer_angle_deg - 18.0) < 0.1


def test_gt7_zero_copy_udp_relay_forwards_exact_raw_bytes() -> None:
    emitted: list[TelemetryFrame] = []
    rx = GT7NativeUDPReceiver(on_frame=emitted.append)

    # Bind an ephemeral local UDP socket simulating SimHub listening on forward_port
    sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sink.bind(("127.0.0.1", 0))
    sink.settimeout(1.0)
    sink_port = sink.getsockname()[1]

    try:
        rx._cfg = GT7UDPSettingsState(
            enabled=True,
            listen_port=33740,
            forward_enabled=True,
            forward_host="127.0.0.1",
            forward_port=sink_port,
        )
        wire = encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=316, packet_id=77, flags=(1 << 0)),
            packet_type="B",
            iv1=0x11223344,
        )
        rx.handle_raw_datagram(wire, ("192.168.1.50", 33739))

        relayed, _ = sink.recvfrom(4096)
        assert relayed == wire
        assert len(emitted) == 1
        assert rx.get_status_dict()["total_forwarded"] == 1
    finally:
        sink.close()


def test_gt7_relay_self_loop_guard_blocks_same_port_loopback() -> None:
    rx = GT7NativeUDPReceiver(on_frame=lambda _f: None)
    rx._cfg = GT7UDPSettingsState(
        enabled=True,
        listen_port=33740,
        forward_enabled=True,
        forward_host="127.0.0.1",
        forward_port=33740,
    )
    wire = encrypt_gt7_packet_for_test(_build_synthetic_gt7_plain(packet_id=5), packet_type="A")
    rx.handle_raw_datagram(wire)
    assert rx.get_status_dict()["total_forwarded"] == 0


def test_simhub_receiver_ignores_gt7_when_native_active_but_keeps_acc_and_commands(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "test.db")
    slicer = LapSlicer(db=db)
    native_active = True
    udp = TelemetryUDPReceiver(
        lap_slicer=slicer,
        should_ignore_simhub_gt7=lambda: native_active,
    )

    # 1. SimHub-relayed GT7 telemetry must be ignored while native GT7 is active
    gt7_simhub_pkt = json.dumps(
        {
            "game": "GranTurismo7",
            "track_id": "DT__123",
            "car_id": "3467",
            "speed_kmh": 180.0,
        }
    ).encode("utf-8")
    udp.handle_datagram(gt7_simhub_pkt)
    assert udp._total_packets == 0

    # 2. ACC telemetry on SimHub still passes through normally
    acc_pkt = json.dumps(
        {
            "game": "AssettoCorsaCompetizione",
            "track_id": "spa",
            "car_id": "porsche_992_gt3_r",
            "speed_kmh": 240.0,
        }
    ).encode("utf-8")
    udp.handle_datagram(acc_pkt)
    assert udp._total_packets == 1
    assert udp._last_frame is not None
    assert udp._last_frame.game == "AssettoCorsaCompetizione"

    # 3. Wheel button command from SimHub still works even while native GT7 is active!
    cmd_pkt = json.dumps(
        {
            "type": "command",
            "command": "toggle_radio_mute",
            "radio_muted": True,
        }
    ).encode("utf-8")
    udp.handle_datagram(cmd_pkt)
    assert udp._wheel_radio_muted is True
    assert udp._wheel_event_kind == "toggle_radio_mute"


def test_gt7_udp_settings_api_roundtrip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    app = create_app(start_udp=False, seed_demo=False)
    client = TestClient(app)

    r0 = client.get("/api/settings/gt7-udp")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["enabled"] is False
    assert d0["listen_port"] == 33740
    assert d0["forward_port"] == 33741

    r1 = client.put(
        "/api/settings/gt7-udp",
        json={
            "enabled": False,
            "playstation_ip": "192.168.178.55",
            "heartbeat_port": 33739,
            "listen_port": 33740,
            "packet_type": "B",
            "forward_enabled": True,
            "forward_host": "127.0.0.1",
            "forward_port": 33741,
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["playstation_ip"] == "192.168.178.55"
    assert d1["packet_type"] == "B"
    assert d1["forward_enabled"] is True
    assert d1["forward_port"] == 33741

    # Verify persisted to disk
    r2 = client.get("/api/settings/gt7-udp")
    assert r2.status_code == 200
    assert r2.json()["playstation_ip"] == "192.168.178.55"
    assert r2.json()["packet_type"] == "B"


def test_gt7_extended_packet_tilde_extracts_abs_and_tcs() -> None:
    emitted: list[TelemetryFrame] = []
    rx = GT7NativeUDPReceiver(on_frame=emitted.append)
    rx._cfg = GT7UDPSettingsState(enabled=True, forward_enabled=False, packet_type="~")

    # 1. Hard braking with ABS modulation (driver brake 0x92=240 vs actuated 0x13D=175)
    abs_wire = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(
            size=344,
            packet_id=200,
            flags=(1 << 0),
            brake_byte=240,
            actuated_brake_byte=175,
            throttle_byte=0,
            raw_throttle_byte=0,
        ),
        packet_type="~",
    )
    rx.handle_raw_datagram(abs_wire)
    assert len(emitted) == 1
    assert emitted[0].abs_active == 1
    assert emitted[0].tc_active == 0

    # 2. Braking WITHOUT ABS (actuated brake == driver brake) AND TCS cutting throttle (raw 240 -> game 140)
    tcs_wire = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(
            size=344,
            packet_id=201,
            flags=(1 << 0),
            brake_byte=180,
            actuated_brake_byte=180,
            throttle_byte=140,
            raw_throttle_byte=240,
        ),
        packet_type="~",
    )
    rx.handle_raw_datagram(tcs_wire)
    assert len(emitted) == 2
    assert emitted[1].abs_active == 0
    assert emitted[1].tc_active == 1

    # 3. Replay / unpopulated 0x13D == 0 must NEVER trigger false ABS
    zero_wire = encrypt_gt7_packet_for_test(
        _build_synthetic_gt7_plain(
            size=344,
            packet_id=202,
            flags=(1 << 0),
            brake_byte=200,
            actuated_brake_byte=0,
        ),
        packet_type="~",
    )
    rx.handle_raw_datagram(zero_wire)
    assert len(emitted) == 3
    assert emitted[2].abs_active == 0


def test_gt7_race_pit_cutscene_sets_pit_lane_while_user_pause_does_not(tmp_path: Path) -> None:
    emitted: list[TelemetryFrame] = []
    rx = GT7NativeUDPReceiver(on_frame=emitted.append)
    rx._cfg = GT7UDPSettingsState(enabled=True, forward_enabled=False, packet_type="~")

    # 1. Driving on track on Lap 4 at pit entry
    rx.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=300, current_lap=4, pos=(0.0, 0.0, 0.0), speed_mps=25.0, fuel=40.0, flags=(1 << 0)),
            packet_type="~",
        )
    )
    assert len(emitted) == 1
    assert emitted[-1].is_in_pit_lane is False

    # 2. User presses PAUSE (Paused bit set!) and resumes -> must NOT set is_in_pit_lane!
    rx.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=301, current_lap=4, pos=(0.0, 0.0, 0.0), speed_mps=19.0, fuel=40.0, flags=(1 << 0) | (1 << 1)),
            packet_type="~",
        )
    )
    rx.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=302, current_lap=4, pos=(2.0, 0.0, 0.0), speed_mps=19.0, fuel=40.0, flags=(1 << 0)),
            packet_type="~",
        )
    )
    assert len(emitted) == 2
    assert emitted[-1].is_in_pit_lane is False

    # 3. Genuine GT7 tyre-only pit-stop cutscene (NO Pause, NO refueling!): Loading flips for ~10s, car teleports 120m to pit exit at 78 km/h
    rx.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=303, current_lap=4, pos=(2.0, 0.0, 0.0), speed_mps=0.0, fuel=40.0, flags=(1 << 2)),
            packet_type="~",
        )
    )
    # Simulate 10 seconds elapsed during cutscene
    rx._cutscene_started_mono -= 10.0
    rx.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=304, current_lap=5, pos=(125.0, 0.0, 0.0), speed_mps=21.7, fuel=40.0, flags=(1 << 0)),
            packet_type="~",
        )
    )
    assert len(emitted) == 3
    assert emitted[-1].is_in_pit_lane is True

    # 4. Long mid-race pit-cutscene teleport (900m on Lap 4->5 at 78 km/h) must NOT split LapSlicer session!
    db = Database(db_path=tmp_path / "cutscene.db")
    slicer = LapSlicer(db=db)
    prev_f = TelemetryFrame(ts_ms=1000, game="GranTurismo7", track_id="GT7_NATIVE", current_lap=4, completed_laps=3, pos_x=0.0, pos_z=0.0, speed_kmh=80.0, fuel=40.0)
    curr_f = TelemetryFrame(ts_ms=15000, game="GranTurismo7", track_id="GT7_NATIVE", current_lap=5, completed_laps=4, pos_x=900.0, pos_z=0.0, speed_kmh=78.0, fuel=40.0)
    restarted, reason = slicer._is_session_restart_or_gap(prev_f, curr_f, now_mono=20.0)
    assert restarted is False, f"Unexpected split: {reason}"


def test_bidirectional_remote_simhub_heartbeat_audio_and_switch_game(tmp_path: Path, monkeypatch) -> None:
    # Bind an ephemeral local UDP socket to capture outgoing SimHub feedback packets (normally port 20778)
    fb_sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    fb_sink.bind(("127.0.0.1", 0))
    fb_sink.settimeout(1.0)
    fb_port = fb_sink.getsockname()[1]

    try:
        monkeypatch.setattr(settings, "data_dir", tmp_path)
        monkeypatch.setattr(settings, "simhub_feedback_port", fb_port)
        monkeypatch.setattr(settings, "_ai_state", None, raising=False)
        monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)

        db = Database(db_path=tmp_path / "remote.db")
        slicer = LapSlicer(db=db)
        udp = TelemetryUDPReceiver(lap_slicer=slicer)

        # 1. Remote SimHub plugin sends simhub_status heartbeat
        hb = json.dumps(
            {
                "type": "simhub_status",
                "running": True,
                "active_game": "AssettoCorsaCompetizione",
                "windows_audio_enabled": True,
                "radio_muted": False,
            }
        ).encode("utf-8")
        udp.handle_datagram(hb, ("127.0.0.1", 55000))

        assert udp.is_simhub_plugin_online() is True
        assert udp.get_simhub_plugin_game() == "AssettoCorsaCompetizione"
        assert udp.is_plugin_handling_audio() is True
        assert udp.simhub_peer_host == "127.0.0.1"

        # Alive reply must arrive immediately on feedback port
        pkt1, _ = fb_sink.recvfrom(2048)
        assert b"alive=1" in pkt1

        # 2. Outgoing pit radio feedback includes audio_url & audio_seq for Windows plugin playback
        udp.send_simhub_feedback(
            tip="Box jetzt!",
            delta="BOX_NOW",
            audio_url="/api/audio/box_now.wav",
            audio_seq=7,
        )
        pkt2, _ = fb_sink.recvfrom(2048)
        txt2 = pkt2.decode("utf-8")
        assert "tip=Box jetzt!" in txt2
        assert "audio_url=/api/audio/box_now.wav" in txt2
        assert "audio_seq=7" in txt2

        # 3. Remote switch_game command sent via UDP feedback (Docker mode with no local SimHubWPF.exe)
        import app.api.routes as routes_mod

        monkeypatch.setattr(routes_mod, "_find_simhub_exe", lambda: None)
        app = create_app(start_udp=False, seed_demo=False)
        # Simulate plugin heartbeat directly on the app's receiver via router closure? Test via direct API + helper:
        assert udp.send_simhub_switch_game("IRacing") is True
        pkt3, _ = fb_sink.recvfrom(2048)
        assert "switch_game=IRacing" in pkt3.decode("utf-8")
    finally:
        fb_sink.close()


def test_portable_parquet_path_fallback_between_windows_and_linux(tmp_path: Path, monkeypatch) -> None:
    import pandas as pd
    from app.storage.parquet_store import load_lap_trace, save_lap_trace

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    df = pd.DataFrame({"dist_m": [0.0, 2.0, 4.0], "speed_kmh": [100.0, 105.0, 110.0]})
    saved = save_lap_trace(99, 3, df)
    assert saved.exists()

    # Simulate loading a Windows-recorded DB path inside Linux/Docker and vice versa
    win_foreign_path = r"C:\Users\other_pc\coach\data\laps\\" + saved.name
    posix_foreign_path = "/opt/old_server/data/laps/" + saved.name

    loaded_from_win = load_lap_trace(win_foreign_path)
    loaded_from_posix = load_lap_trace(posix_foreign_path)
    assert list(loaded_from_win["speed_kmh"]) == [100.0, 105.0, 110.0]
    assert list(loaded_from_posix["speed_kmh"]) == [100.0, 105.0, 110.0]


def test_docker_remote_simhub_active_game_does_not_fallback_to_gt7(tmp_path: Path, monkeypatch) -> None:
    import app.api.routes as routes_mod
    from app.api.routes import build_api_router
    from app.coach.gemini_coach import GeminiCoachService
    from app.coach.pit_radio import PitRadioService
    from app.config import GT7UDPSettingsUpdate
    from fastapi import FastAPI

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(routes_mod, "_find_simhub_exe", lambda: None)

    # Enable GT7 native UDP in standby (PS5 not driving on track!)
    settings.update_gt7_udp_settings(GT7UDPSettingsUpdate(enabled=True, playstation_ip="10.10.30.94"))

    db = Database(db_path=tmp_path / "docker_live.db")
    slicer = LapSlicer(db=db)
    udp = TelemetryUDPReceiver(lap_slicer=slicer)
    gt7 = GT7NativeUDPReceiver(
        on_frame=lambda f: None if udp.is_simhub_on_non_gt7_game() else udp.inject_external_frame(f)
    )
    gt7._cfg = settings.get_gt7_udp_settings()

    # Remote SimHub plugin on Gaming PC reports ACC active via simhub_status heartbeat
    hb = json.dumps(
        {
            "type": "simhub_status",
            "running": True,
            "active_game": "AssettoCorsaCompetizione",
            "windows_audio_enabled": False,
        }
    ).encode("utf-8")
    udp.handle_datagram(hb, ("10.10.10.50", 54321))

    # Even if someone else turns on the PS5 and drives GT7 live on track, ACC must NOT be hijacked!
    gt7.handle_raw_datagram(
        encrypt_gt7_packet_for_test(
            _build_synthetic_gt7_plain(size=344, packet_id=501, flags=(1 << 0), speed_mps=60.0),
            packet_type="~",
        ),
        ("10.10.30.94", 33739),
    )
    assert udp._total_packets == 0  # GT7 packet ignored while SimHub is on ACC!

    app = FastAPI()
    app.include_router(build_api_router(db, udp, GeminiCoachService(), PitRadioService(), gt7_udp=gt7))
    client = TestClient(app)

    resp = client.get("/api/live")
    assert resp.status_code == 200
    data = resp.json()
    assert data["simhub_running"] is True
    assert data["plugin_installed"] is True
    assert data["gt7_native_enabled"] is True
    assert data["gt7_native_connected"] is False
    assert data["simhub_active_game"] == "AssettoCorsaCompetizione"
