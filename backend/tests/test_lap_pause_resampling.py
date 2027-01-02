from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np

from app.ingest.lap_slicer import LapSlicer
from app.models import TelemetryFrame
from app.storage.db import Database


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


def test_lazy_session_persistence_prevents_empty_gt7_native_ghost_sessions(tmp_path: Path, monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db = Database(tmp_path / "coach.db")
    slicer = LapSlicer(db=db)

    async def _run() -> None:
        base_ts = 1_700_000_000_000
        # 1. Brief car #3657 presence (aborted before completing Lap 1) -> MUST NOT persist a 0-lap ghost session!
        for i in range(25):
            await slicer.process_frame(
                TelemetryFrame(
                    ts_ms=base_ts + i * 50,
                    game="GranTurismo7",
                    track_id="GT7_NATIVE",
                    track_name="GT7_NATIVE",
                    car_id="3657",
                    car_model="3657",
                    current_lap=1,
                    completed_laps=0,
                    current_lap_time_s=i * 0.05,
                    speed_kmh=80.0,
                    pos_x=float(i * 1.1),
                    pos_z=0.0,
                )
            )
        assert db.list_sessions() == []
        assert slicer.current_car_model == "3657"

        # 2. Switch to car #3600 and complete 1 real lap (90s, 3000m loop) -> ONLY 1 session persisted!
        t_start = base_ts + 10_000
        for i in range(120):
            ang = (i / 120.0) * 2.0 * np.pi
            r = 480.0  # circumference ~3016m
            await slicer.process_frame(
                TelemetryFrame(
                    ts_ms=t_start + i * 750,
                    game="GranTurismo7",
                    track_id="GT7_NATIVE",
                    track_name="GT7_NATIVE",
                    track_length_m=3016.0,
                    car_id="3600",
                    car_model="AMG GT3",
                    current_lap=1,
                    completed_laps=0,
                    current_lap_time_s=i * 0.75,
                    track_pos_pct=i / 120.0,
                    speed_kmh=120.0,
                    pos_x=float(r * np.cos(ang)),
                    pos_z=float(r * np.sin(ang)),
                )
            )
        # Cross Start/Finish into Lap 2
        lap_id = await slicer.process_frame(
            TelemetryFrame(
                ts_ms=t_start + 120 * 750,
                game="GranTurismo7",
                track_id="GT7_NATIVE",
                track_name="GT7_NATIVE",
                track_length_m=3016.0,
                car_id="3600",
                car_model="AMG GT3",
                current_lap=2,
                completed_laps=1,
                current_lap_time_s=0.0,
                last_lap_time_s=90.0,
                track_pos_pct=0.01,
                speed_kmh=120.0,
                pos_x=480.0,
                pos_z=0.0,
            )
        )
        assert lap_id is not None

    asyncio.run(_run())
    sessions = db.list_sessions()
    assert len(sessions) == 1
    assert sessions[0].car_id == "3600"
    assert sessions[0].lap_count == 1


def test_cleanup_empty_sessions_removes_orphaned_ghosts_but_keeps_real_sessions(tmp_path: Path) -> None:
    db = Database(tmp_path / "coach.db")
    ghost_id = db.create_session(
        game="GranTurismo7",
        track_id="GT7_NATIVE",
        track_name="GT7_NATIVE",
        track_length_m=0.0,
        car_id="3657",
        car_model="3657",
    )
    real_id = db.create_session(
        game="GranTurismo7",
        track_id="gt7_red_bull_ring",
        track_name="Red Bull Ring",
        track_length_m=4318.0,
        car_id="3600",
        car_model="AMG GT3",
    )
    db.insert_lap(
        session_id=real_id,
        lap_number=1,
        lap_time_s=92.1,
        s1_s=29.5,
        s2_s=32.1,
        s3_s=30.5,
        is_valid=True,
        is_outlap=False,
        is_inlap=False,
        max_speed_kmh=255.0,
        avg_tyre_temp_c=70.0,
        max_tyre_temp_c=78.0,
        fuel_used=2.1,
        parquet_path=str(tmp_path / "lap1.parquet"),
    )

    removed = db.cleanup_empty_sessions()
    assert removed == 1
    remaining_ids = [s.id for s in db.list_sessions()]
    assert ghost_id not in remaining_ids
    assert real_id in remaining_ids


def test_car_garage_blocks_and_hides_unresolved_numeric_gt7_car_ids(tmp_path: Path, monkeypatch) -> None:
    from app.coach.car_garage import CarGarageService, is_unresolved_car_name
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    assert is_unresolved_car_name("3657") is True
    assert is_unresolved_car_name("GT7_Car_3657") is True
    assert is_unresolved_car_name("UnknownCar") is True
    assert is_unresolved_car_name("Honda HRC Prelude Gr.3") is False

    # Seed both an accidental numeric car image (3657.png) and a real car image
    img_dir = settings.car_images_dir
    img_dir.mkdir(parents=True, exist_ok=True)
    (img_dir / "3657.png").write_bytes(b"x" * 256)
    (img_dir / "mercedes_amg_gt3_16.png").write_bytes(b"y" * 256)

    garage = CarGarageService()
    urls = garage.list_garage_urls()
    assert "3657" not in urls
    assert "mercedes_amg_gt3_16" in urls

    res = garage.generate_car_image(car_model="3657", car_id="3657")
    assert res["ok"] is False
    assert res["image_url"] is None
    assert "Katalog" in res["message"]


def test_rename_user_migrates_sessions_and_preserves_active_login_token(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # 1. Enable auth with initial account 'driver' + a 2nd account 'spotter'
        r_cfg = client.put(
            "/api/auth/config",
            json={
                "auth_enabled": True,
                "allow_public_spectator": True,
                "driver_username": "driver",
                "driver_password": "secret-password-1",
            },
        )
        assert r_cfg.status_code == 200

        r_login = client.post("/api/auth/login", json={"username": "driver", "password": "secret-password-1"})
        assert r_login.status_code == 200
        token = r_login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        assert (
            client.post(
                "/api/auth/users",
                json={"username": "spotter", "password": "spotter-pass-2", "role": "spectator"},
                headers=headers,
            ).status_code
            == 200
        )

        # Seed a historical session belonging to 'driver'
        db = Database()
        sid = db.create_session(
            game="GranTurismo7",
            track_id="gt7_spa",
            track_name="Spa",
            track_length_m=6938.0,
            car_id="3600",
            car_model="AMG GT3",
            driver_label="driver",
        )

        # 2. Collision with existing 'spotter' must return 409
        r_dup = client.patch("/api/auth/users/driver", json={"new_username": "Spotter"}, headers=headers)
        assert r_dup.status_code == 409

        # 3. Rename 'driver' -> 'Christian'
        r_ren = client.patch("/api/auth/users/driver", json={"new_username": "Christian"}, headers=headers)
        assert r_ren.status_code == 200
        me = r_ren.json()
        assert me["authenticated"] is True
        assert me["username"] == "Christian"
        assert me["active_rig_driver"] == "Christian"
        assert "Christian" in me["rig_drivers"]
        assert "driver" not in [d.lower() for d in me["rig_drivers"]]

        # Existing token STILL works without re-login!
        r_me = client.get("/api/auth/me", headers=headers)
        assert r_me.status_code == 200
        assert r_me.json()["username"] == "Christian"

        # Historical session migrated cleanly!
        sess = db.get_session(sid)
        assert sess is not None and sess.driver_label == "Christian"

        # Case-only rename 'Christian' -> 'christian' succeeds
        r_case = client.patch("/api/auth/users/Christian", json={"new_username": "christian"}, headers=headers)
        assert r_case.status_code == 200
        assert r_case.json()["username"] == "christian"
        sess2 = db.get_session(sid)
        assert sess2 is not None and sess2.driver_label == "christian"

        # Old login fails, new login works with unchanged password
        assert client.post("/api/auth/login", json={"username": "driver", "password": "secret-password-1"}).status_code == 401
        assert client.post("/api/auth/login", json={"username": "christian", "password": "secret-password-1"}).status_code == 200


def test_gt7_rolling_start_and_pre_race_resets_always_start_at_lap_1(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db = Database(tmp_path / "test.db")
    slicer = LapSlicer(db=db)

    def _gt7_frame(ts_ms: int, cur_lap: int, comp_laps: int, lap_t: float, x: float, z: float, last_lap_s: float = 0.0) -> TelemetryFrame:
        return TelemetryFrame(
            ts_ms=ts_ms,
            game="GranTurismo7",
            session_type="Race",
            track_id="GT7_NATIVE",
            track_name="GT7_NATIVE",
            car_id="3218",
            car_model="3218",
            current_lap=cur_lap,
            completed_laps=comp_laps,
            current_lap_time_s=lap_t,
            last_lap_time_s=last_lap_s,
            speed_kmh=160.0,
            pos_x=x,
            pos_y=0.0,
            pos_z=z,
            fuel=80.0,
            max_fuel=100.0,
        )

    async def _run():
        ts = 1_000_000
        # 1. Pre-race rolling approach (current_lap=0, 6s) + 2 pre-race teleport resets (previously inflated lap to #3/#5!)
        for reset_idx in range(2):
            for i in range(45):
                ts += 100
                await slicer.process_frame(_gt7_frame(ts, 0, 0, i * 0.1, float(reset_idx * 300 + i * 2), 0.0))

        # Short discarded pre-start approach (< 15s) crossing Start/Finish (0 -> 1)
        for i in range(50):
            ts += 100
            await slicer.process_frame(_gt7_frame(ts, 0, 0, i * 0.1, float(1000 + i * 4), 0.0))

        # Real Lap 1: first frame still carries current_lap=0 (1-frame GT7 lag), remaining frames carry current_lap=1
        for i in range(180):
            ts += 500
            cur_l = 0 if i == 0 else 1
            ang = (i / 180.0) * 2.0 * np.pi
            await slicer.process_frame(
                _gt7_frame(ts, cur_l, 0, i * 0.5, 400.0 * float(np.cos(ang)), 400.0 * float(np.sin(ang)))
            )

        # Cross Start/Finish into Lap 2 -> finishes Lap 1!
        for i in range(180):
            ts += 500
            ang = (i / 180.0) * 2.0 * np.pi
            await slicer.process_frame(
                _gt7_frame(
                    ts,
                    2,
                    1,
                    i * 0.5,
                    400.0 * float(np.cos(ang)),
                    400.0 * float(np.sin(ang)),
                    last_lap_s=90.0 if i == 0 else 0.0,
                )
            )

        # Cross Start/Finish into Lap 3 -> finishes Lap 2!
        ts += 500
        await slicer.process_frame(_gt7_frame(ts, 3, 2, 0.1, 400.0, 0.0, last_lap_s=89.5))

    asyncio.run(_run())
    sessions = db.list_sessions()
    assert len(sessions) == 1
    laps = db.list_laps(sessions[0].id)
    assert [l.lap_number for l in laps] == [1, 2]


def test_offset_start_finish_lap1_excluded_from_pb_and_repaired_retroactively(tmp_path: Path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db = Database(tmp_path / "test.db")
    slicer = LapSlicer(db=db)

    def _frame(ts_ms: int, cur_lap: int, comp_laps: int, lap_t: float, x: float, z: float, last_lap_s: float = 0.0) -> TelemetryFrame:
        return TelemetryFrame(
            ts_ms=ts_ms,
            game="GranTurismo7",
            session_type="Race",
            track_id="gt7_spa_24h",
            track_name="Circuit de Spa-Francorchamps",
            track_length_m=7004.0,
            car_id="3218",
            car_model="BMW M6 GT3",
            current_lap=cur_lap,
            completed_laps=comp_laps,
            current_lap_time_s=lap_t,
            last_lap_time_s=last_lap_s,
            speed_kmh=170.0,
            pos_x=x,
            pos_y=0.0,
            pos_z=z,
            fuel=80.0,
            max_fuel=100.0,
        )

    async def _run():
        ts = 2_000_000
        # Lap 1: Spa 24h offset start (starts at angle 0.8 rad instead of 0.0 -> ~600m open start/finish gap & ~129.5s!)
        for i in range(160):
            ts += 500
            ang = 0.8 + (i / 160.0) * (2.0 * np.pi - 0.8)
            await slicer.process_frame(_frame(ts, 1, 0, i * 0.5, 1114.0 * float(np.cos(ang)), 1114.0 * float(np.sin(ang))))
        # Lap 2: full closed lap (143.0s)
        for i in range(200):
            ts += 500
            ang = (i / 200.0) * 2.0 * np.pi
            await slicer.process_frame(
                _frame(
                    ts,
                    2,
                    1,
                    i * 0.5,
                    1114.0 * float(np.cos(ang)),
                    1114.0 * float(np.sin(ang)),
                    last_lap_s=129.53 if i == 0 else 0.0,
                )
            )
        # Lap 3 trigger -> saves Lap 2
        ts += 500
        await slicer.process_frame(_frame(ts, 3, 2, 0.2, 1114.0, 0.0, last_lap_s=143.0))

    asyncio.run(_run())
    sessions = db.list_sessions()
    assert len(sessions) == 1
    laps = db.list_laps(sessions[0].id)
    assert len(laps) == 2
    assert laps[0].lap_number == 1
    assert laps[0].is_valid is False
    assert laps[0].is_outlap is True
    assert laps[0].incident_tag == "short_start_lap"
    assert laps[1].lap_number == 2
    assert laps[1].is_valid is True

    # Retroactive startup repair test (like existing Session #44!)
    sid2 = db.create_session(
        game="GranTurismo7",
        track_id="gt7_spa_24h",
        track_name="Circuit de Spa-Francorchamps",
        track_length_m=7004.0,
        car_id="3218",
        car_model="BMW M6 GT3",
    )
    db.insert_lap(
        session_id=sid2, lap_number=1, lap_time_s=129.53,
        s1_s=36.99, s2_s=55.06, s3_s=37.48,
        is_valid=True, is_outlap=False, is_inlap=False,
        max_speed_kmh=260.0, avg_tyre_temp_c=73.5, max_tyre_temp_c=78.0,
        fuel_used=3.0, parquet_path="",
    )
    db.insert_lap(
        session_id=sid2, lap_number=2, lap_time_s=143.68,
        s1_s=49.68, s2_s=55.69, s3_s=38.31,
        is_valid=True, is_outlap=False, is_inlap=False,
        incident_tag="off_track",
        max_speed_kmh=265.0, avg_tyre_temp_c=80.0, max_tyre_temp_c=84.0,
        fuel_used=3.2, parquet_path="",
    )
    db.insert_lap(
        session_id=sid2, lap_number=3, lap_time_s=140.03,
        s1_s=48.97, s2_s=55.60, s3_s=35.46,
        is_valid=True, is_outlap=False, is_inlap=False,
        incident_tag="off_track",
        max_speed_kmh=268.0, avg_tyre_temp_c=81.0, max_tyre_temp_c=85.0,
        fuel_used=3.2, parquet_path="",
    )

    fixed = db.repair_short_start_laps()
    assert fixed == 1
    repaired_laps = db.list_laps(sid2)
    assert repaired_laps[0].is_valid is False
    assert repaired_laps[0].is_outlap is True
    assert repaired_laps[0].incident_tag == "short_start_lap"
    assert repaired_laps[2].is_valid is True
    assert repaired_laps[2].incident_tag == ""


