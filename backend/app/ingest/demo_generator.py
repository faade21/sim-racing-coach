from __future__ import annotations

import math
import numpy as np
import pandas as pd

from app.ingest.lap_slicer import GRID_STEP_M
from app.storage.db import Database
from app.storage.parquet_store import save_lap_trace


# Closed-loop Spa-Francorchamps-inspired GT3 circuit (~7000 m, 9 signature braking/corner zones)
TRACK_LENGTH_M = 7000.0

CORNER_SPECS = [
    # (name, brake_start_m, apex_m, exit_m, apex_speed_kmh, peak_brake, steer_sign, steer_deg)
    ("T1 La Source", 265, 385, 500, 68, 96, 1, 88),
    ("T2-4 Eau Rouge / Raidillon", 1040, 1155, 1300, 212, 20, -1, 24),
    ("T5-7 Les Combes", 2340, 2485, 2670, 114, 92, 1, 64),
    ("T8 Bruxelles", 3040, 3185, 3340, 86, 88, 1, 78),
    ("T10 Pouhon", 3870, 4025, 4190, 168, 52, -1, 46),
    ("T12-13 Fagnes", 4640, 4795, 4960, 122, 82, 1, 58),
    ("T14-15 Stavelot", 5220, 5355, 5500, 134, 72, 1, 52),
    ("T18-19 Bus Stop Chicane", 6450, 6615, 6780, 62, 98, 1, 92),
]


def _build_track_xy(dist_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Accurate recognizable Circuit de Spa-Francorchamps top-down silhouette (North up).
    Orientation: Start/Finish (NW) -> La Source hairpin (N) -> SE down to Eau Rouge/Raidillon ->
    long Kemmel Straight (SE) -> Les Combes (E) -> Bruxelles hairpin -> Pouhon (S-SW) ->
    Fagnes -> Stavelot (S) -> sweeping Blanchimont back NW -> Bus Stop Chicane -> Start/Finish.
    """
    waypoints = np.array(
        [
            [235.0, 745.0],   # 0.000 Start / Finish
            [175.0, 830.0],   # 0.040 Approach La Source (NW)
            [162.0, 868.0],   # 0.055 T1 La Source Hairpin Apex (right-hander)
            [210.0, 855.0],   # 0.075 La Source Exit
            [305.0, 725.0],   # 0.125 Downhill toward Eau Rouge
            [355.0, 650.0],   # 0.155 Eau Rouge bottom (left)
            [385.0, 625.0],   # 0.165 Raidillon crest (right-left)
            [435.0, 560.0],   # 0.195 Kemmel Straight start
            [560.0, 425.0],   # 0.275 Kemmel Straight mid
            [695.0, 315.0],   # 0.345 Braking for Les Combes (SE)
            [735.0, 332.0],   # 0.355 T5 Les Combes right
            [760.0, 300.0],   # 0.375 T6 Malmedy left
            [795.0, 295.0],   # 0.395 T7 Malmedy right exit
            [755.0, 225.0],   # 0.435 Approach Bruxelles
            [695.0, 212.0],   # 0.455 T8 Bruxelles Hairpin (right 180 deg)
            [665.0, 260.0],   # 0.485 Exit Bruxelles toward Speakers Corner
            [610.0, 275.0],   # 0.515 T9 Speakers Corner (left)
            [565.0, 215.0],   # 0.545 Downhill into Pouhon
            [500.0, 168.0],   # 0.575 T10 Pouhon Apex 1 (fast double-left)
            [495.0, 122.0],   # 0.605 T11 Pouhon Apex 2
            [555.0, 95.0],    # 0.640 Straight to Fagnes
            [625.0, 108.0],   # 0.685 T12 Fagnes right
            [650.0, 75.0],    # 0.710 T13 Fagnes left
            [690.0, 62.0],    # 0.740 Approach Stavelot
            [665.0, 18.0],    # 0.765 T14 Stavelot right
            [580.0, 38.0],    # 0.800 Paul Frère
            [455.0, 155.0],   # 0.845 Approach Blanchimont
            [355.0, 295.0],   # 0.880 Blanchimont 1 (fast left)
            [305.0, 445.0],   # 0.910 Blanchimont 2
            [270.0, 580.0],   # 0.935 Braking for Bus Stop Chicane
            [305.0, 615.0],   # 0.948 T18 Bus Stop Right
            [260.0, 650.0],   # 0.962 T19 Bus Stop Left
            [268.0, 695.0],   # 0.980 Pit exit / Final straight
            [235.0, 745.0],   # 1.000 Back to Start / Finish
        ],
        dtype=np.float64,
    )
    diffs = np.diff(waypoints, axis=0)
    seg_len = np.hypot(diffs[:, 0], diffs[:, 1])
    cum = np.concatenate(([0.0], np.cumsum(seg_len)))
    cum = cum / cum[-1] * TRACK_LENGTH_M
    x = np.interp(dist_m, cum, waypoints[:, 0])
    y = np.interp(dist_m, cum, waypoints[:, 1])
    # Gentle smoothing to keep corners crisp without kinks
    kernel = np.ones(9) / 9.0
    x_pad = np.concatenate((x[-4:], x, x[:4]))
    y_pad = np.concatenate((y[-4:], y, y[:4]))
    return np.convolve(x_pad, kernel, mode="valid"), np.convolve(y_pad, kernel, mode="valid")


def _synthesize_lap(
    *,
    lap_idx: int,
    rng: np.random.Generator,
    mistakes: dict[int, dict[str, float]],
    base_tyre_temp: float,
) -> pd.DataFrame:
    dist_m = np.arange(0.0, TRACK_LENGTH_M, GRID_STEP_M, dtype=np.float64)
    n = len(dist_m)
    track_x, track_y = _build_track_xy(dist_m)

    speed = np.full(n, 258.0, dtype=np.float64)
    throttle = np.full(n, 100.0, dtype=np.float64)
    brake = np.zeros(n, dtype=np.float64)
    steer = np.zeros(n, dtype=np.float64)
    abs_active = np.zeros(n, dtype=int)
    tc_active = np.zeros(n, dtype=int)

    for idx, (_name, b_start, apex, exit_m, apex_v, peak_b, s_sign, s_deg) in enumerate(CORNER_SPECS):
        m = mistakes.get(idx, {})
        early_brake_m = m.get("early_brake_m", 0.0)
        coast_extra_m = m.get("coast_extra_m", 0.0)
        apex_drop_kmh = m.get("apex_drop_kmh", 0.0)
        throttle_delay_m = m.get("throttle_delay_m", 0.0)
        abs_burst = m.get("abs_burst", 0.0)
        tc_burst = m.get("tc_burst", 0.0)
        abrupt_release = m.get("abrupt_release", 0.0)

        eff_b_start = b_start - early_brake_m
        eff_apex_v = max(45.0, apex_v - apex_drop_kmh)

        # Braking & deceleration curve
        brake_end = apex - coast_extra_m
        for i in range(n):
            d = dist_m[i]
            if eff_b_start <= d <= exit_m + 240:
                if d < apex:
                    prog = (d - eff_b_start) / max(apex - eff_b_start, 1.0)
                    # Smooth speed transition down to apex
                    entry_v = 252.0 if peak_b > 75 else 242.0
                    target_v = entry_v - (entry_v - eff_apex_v) * (1.0 - (1.0 - prog) ** 2.1)
                    speed[i] = min(speed[i], target_v)

                    # Braking profile
                    if d < brake_end:
                        b_prog = (d - eff_b_start) / max(brake_end - eff_b_start, 1.0)
                        if b_prog < 0.25:
                            b_val = peak_b * (b_prog / 0.25)
                        elif b_prog < 0.65:
                            b_val = peak_b
                        else:
                            # Trail braking vs abrupt release
                            tail = (b_prog - 0.65) / 0.35
                            if abrupt_release > 0.5:
                                b_val = peak_b * max(0.0, 1.0 - tail * 2.8)
                            else:
                                b_val = peak_b * (1.0 - tail ** 1.15)
                        brake[i] = max(brake[i], b_val)
                        throttle[i] = 0.0
                        if abs_burst > 0 and 0.28 < b_prog < (0.28 + abs_burst):
                            abs_active[i] = 1
                    else:
                        # Coasting window (neither brake nor throttle)
                        brake[i] = 0.0
                        throttle[i] = 0.0
                else:
                    # Corner exit acceleration
                    accel_span = (exit_m + 240) - apex
                    e_prog = (d - apex) / max(accel_span, 1.0)
                    delay_prog = throttle_delay_m / max(accel_span, 1.0)
                    if e_prog < delay_prog:
                        throttle[i] = 0.0
                        speed[i] = min(speed[i], eff_apex_v + 2.0)
                    else:
                        eff_e = (e_prog - delay_prog) / max(1.0 - delay_prog, 0.05)
                        throttle[i] = min(100.0, 28.0 + 72.0 * (eff_e ** 0.7))
                        accel_v = eff_apex_v + (258.0 - eff_apex_v) * (eff_e ** 0.82)
                        speed[i] = min(speed[i], accel_v)
                        if tc_burst > 0 and 0.05 < eff_e < (0.05 + tc_burst):
                            tc_active[i] = 1

                # Steering bell curve centered near apex
                sigma = max((exit_m - b_start) * 0.32, 35.0)
                steer[i] += s_sign * s_deg * math.exp(-0.5 * ((d - apex) / sigma) ** 2)

    # Small realistic driver micro-variations
    speed = np.clip(speed + rng.normal(0.0, 0.45, size=n), 40.0, 272.0)
    throttle = np.clip(throttle + rng.normal(0.0, 0.4, size=n), 0.0, 100.0)
    brake = np.clip(brake + np.where(brake > 1.0, rng.normal(0.0, 0.6, size=n), 0.0), 0.0, 100.0)

    # Integrate exact lap time from speed profile: dt = ds / v
    v_ms = np.maximum(speed / 3.6, 5.0)
    dt = np.concatenate(([0.0], GRID_STEP_M / ((v_ms[:-1] + v_ms[1:]) * 0.5)))
    lap_time = np.cumsum(dt)

    # Gear & RPM mapping
    gear_bins = [0, 88, 128, 168, 206, 238, 400]
    gear_num = np.digitize(speed, gear_bins).clip(1, 6)
    rpms = 4800.0 + (speed % 42.0) / 42.0 * 3400.0

    # Lateral / longitudinal G estimates
    accel_surge_g = np.gradient(v_ms, lap_time) / 9.81
    accel_sway_g = np.clip(steer / 45.0 * (speed / 140.0), -2.4, 2.4)

    # Tyre & brake temperatures (FL heats up more over stint)
    fl_bias = 3.5 + lap_idx * 1.4
    tyre_fl = base_tyre_temp + fl_bias + np.abs(accel_sway_g) * 2.2
    tyre_fr = base_tyre_temp + lap_idx * 0.7 + np.abs(accel_sway_g) * 1.4
    tyre_rl = base_tyre_temp - 1.5 + lap_idx * 0.8 + tc_active * 4.5
    tyre_rr = base_tyre_temp - 2.0 + lap_idx * 0.6 + tc_active * 3.8

    brake_heat = 310.0 + brake * 3.2

    return pd.DataFrame(
        {
            "dist_m": dist_m,
            "lap_time_s": lap_time,
            "speed_kmh": speed,
            "throttle": throttle,
            "brake": brake,
            "clutch": np.zeros(n),
            "gear_num": gear_num,
            "rpms": rpms,
            "steer_deg": steer,
            "accel_surge_g": np.clip(accel_surge_g, -2.5, 1.5),
            "accel_sway_g": accel_sway_g,
            "abs_active": abs_active,
            "tc_active": tc_active,
            "pos_x": track_x,
            "pos_y": np.zeros(n),
            "pos_z": -track_y,
            "tyre_temp_fl": tyre_fl,
            "tyre_temp_fr": tyre_fr,
            "tyre_temp_rl": tyre_rl,
            "tyre_temp_rr": tyre_rr,
            "brake_temp_fl": brake_heat + 18.0,
            "brake_temp_fr": brake_heat + 12.0,
            "brake_temp_rl": brake_heat - 25.0,
            "brake_temp_rr": brake_heat - 28.0,
        }
    )


def seed_demo_session_if_empty(db: Database) -> int | None:
    if db.has_any_sessions():
        return None
    return create_demo_session(db)


def create_demo_session(db: Database, driver_label: str = "") -> int:
    rng = np.random.default_rng(42)
    session_id = db.create_session(
        game="AssettoCorsaCompetizione",
        track_id="spa_2024",
        track_name="Circuit de Spa-Francorchamps",
        track_length_m=TRACK_LENGTH_M,
        car_id="porsche_992_gt3_r",
        car_model="Porsche 992 GT3 R",
        car_class="GT3",
        session_type="Practice",
        is_demo=True,
        driver_label=driver_label,
    )

    lap_profiles: list[tuple[int, dict[int, dict[str, float]]]] = [
        # Lap 1: Warmup lap (cautious)
        (
            1,
            {
                0: {"early_brake_m": 16, "coast_extra_m": 18, "apex_drop_kmh": 5},
                3: {"early_brake_m": 12, "apex_drop_kmh": 4},
                7: {"early_brake_m": 14, "throttle_delay_m": 16},
            },
        ),
        # Lap 2: Getting up to pace
        (
            2,
            {
                0: {"early_brake_m": 8, "coast_extra_m": 10, "apex_drop_kmh": 3},
                2: {"early_brake_m": 7, "abrupt_release": 1},
                7: {"early_brake_m": 9, "throttle_delay_m": 10},
            },
        ),
        # Lap 3: Solid lap with minor Bus Stop loss
        (
            3,
            {
                3: {"apex_drop_kmh": 2.5, "tc_burst": 0.14},
                7: {"early_brake_m": 6, "coast_extra_m": 8},
            },
        ),
        # Lap 4: Clean Session Personal Best (Reference)
        (4, {}),
        # Lap 5: Slight push error at Les Combes & Pouhon
        (
            5,
            {
                2: {"abs_burst": 0.35, "apex_drop_kmh": 4.5, "throttle_delay_m": 12},
                4: {"early_brake_m": 10, "apex_drop_kmh": 5.0},
            },
        ),
        # Lap 6: Latest lap — clear coaching opportunities in La Source (T1) & Bruxelles (T8)
        (
            6,
            {
                0: {
                    "early_brake_m": 14.0,
                    "coast_extra_m": 22.0,
                    "apex_drop_kmh": 4.8,
                    "throttle_delay_m": 14.0,
                    "abrupt_release": 1.0,
                },
                3: {
                    "early_brake_m": 4.0,
                    "apex_drop_kmh": 5.5,
                    "abs_burst": 0.42,
                    "tc_burst": 0.24,
                    "throttle_delay_m": 12.0,
                },
                7: {
                    "early_brake_m": 6.0,
                    "throttle_delay_m": 10.0,
                },
            },
        ),
    ]

    for lap_num, mistakes in lap_profiles:
        df = _synthesize_lap(
            lap_idx=lap_num,
            rng=rng,
            mistakes=mistakes,
            base_tyre_temp=79.0 + lap_num * 1.1,
        )
        total_time = float(df["lap_time_s"].iloc[-1])
        s1_idx = int(len(df) * 0.31)
        s2_idx = int(len(df) * 0.72)
        s1 = float(df["lap_time_s"].iloc[s1_idx])
        s2 = float(df["lap_time_s"].iloc[s2_idx] - s1)
        s3 = float(total_time - s1 - s2)

        parquet_path = save_lap_trace(session_id, lap_num, df)
        tyre_vals = df[["tyre_temp_fl", "tyre_temp_fr", "tyre_temp_rl", "tyre_temp_rr"]].to_numpy()
        db.insert_lap(
            session_id=session_id,
            lap_number=lap_num,
            lap_time_s=round(total_time, 3),
            s1_s=round(s1, 3),
            s2_s=round(s2, 3),
            s3_s=round(s3, 3),
            is_valid=True,
            is_outlap=False,
            is_inlap=False,
            max_speed_kmh=round(float(df["speed_kmh"].max()), 1),
            avg_tyre_temp_c=round(float(np.mean(tyre_vals)), 1),
            max_tyre_temp_c=round(float(np.max(tyre_vals)), 1),
            fuel_used=3.25,
            parquet_path=str(parquet_path),
        )

    return session_id
