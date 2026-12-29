from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.analysis.corner_detector import detect_corners
from app.analysis.lovely_track_data import (
    clear_lovely_track_cache,
    get_lovely_track_data_status,
    lookup_lovely_track_data,
)
from app.analysis.sector_incident_analyzer import lookup_sector_splits
from app.config import settings


def _seed_local_lovely_cache(tmp_path: Path) -> None:
    tdir = tmp_path / "track_data"
    (tdir / "lmu").mkdir(parents=True, exist_ok=True)
    (tdir / "assettocorsacompetizione").mkdir(parents=True, exist_ok=True)

    manifest = {
        "tracks": {
            "lmu": [
                {
                    "trackName": "Circuit de Spa-Francorchamps",
                    "trackId": "circuit de spa-francorchamps",
                    "path": "lmu/circuit-de-spa-francorchamps.json",
                },
                {
                    "trackName": "Circuit de Spa-Francorchamps - Endurance",
                    "trackId": "circuit de spa-francorchamps endurance",
                    "path": "lmu/circuit-de-spa-francorchamps-endurance.json",
                },
            ],
            "assettocorsacompetizione": [
                {
                    "trackName": "Brands Hatch",
                    "trackId": "brands_hatch",
                    "path": "assettocorsacompetizione/brands-hatch.json",
                }
            ],
        }
    }
    (tdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    spa_json = {
        "name": "Circuit de Spa-Francorchamps",
        "trackId": "circuit de spa-francorchamps",
        "length": 6981,
        "pitentry": 0.973,
        "pitexit": 0.03,
        "turn": [
            {"number": 1, "name": "La Source", "start": 0.03, "marker": 0.045, "end": 0.06, "direction": 1},
            {"number": 2, "name": "2", "start": 0.08, "marker": 0.095, "end": 0.11, "direction": 1},
            {"number": 3, "name": "Eau Rouge", "start": 0.13, "marker": 0.14, "end": 0.15, "direction": 0},
            {"number": 4, "name": "Raidillon", "start": 0.155, "marker": 0.17, "end": 0.185, "direction": 1},
            {"number": 5, "name": "Les Combes", "start": 0.32, "marker": 0.34, "end": 0.36, "direction": 1},
            {"number": 18, "name": "Bus Stop", "start": 0.935, "marker": 0.955, "end": 0.975, "direction": 1},
        ],
        "straight": [
            {"name": "Kemmel Straight", "start": 0.19, "end": 0.31},
        ],
        "sector": [
            {"name": "1", "marker": 0.312},
            {"name": "2", "marker": 0.721},
            {"name": "3", "marker": 1.0},
        ],
    }
    (tdir / "lmu" / "circuit-de-spa-francorchamps.json").write_text(json.dumps(spa_json), encoding="utf-8")


def test_stage1_official_lovely_track_data_cross_sim_gt7_and_variant_guards(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clear_lovely_track_cache()
    _seed_local_lovely_cache(tmp_path)

    # 1. GT7 Spa-Francorchamps matches LMU official Spa JSON (exact turn numbers 1, 2, 3, 4, 5, 18!)
    td = lookup_lovely_track_data(
        game="GranTurismo7",
        track_id="gt7_circuit_de_spa_francorchamps",
        track_name="Circuit de Spa-Francorchamps",
        track_length_m=6938.0,
        allow_network=False,
    )
    assert td is not None
    assert td.sim == "lmu"
    assert [t.number for t in td.turns] == [1, 2, 3, 4, 5, 18]
    assert td.sector_splits == (0.312, 0.721)
    assert lookup_sector_splits("gt7_circuit_de_spa_francorchamps", "Circuit de Spa-Francorchamps", "GranTurismo7") == (0.312, 0.721)

    # 2. Reverse GT7 layout MUST NEVER match forward official track!
    rev = lookup_lovely_track_data(
        game="GranTurismo7",
        track_id="gt7_spa_reverse",
        track_name="Circuit de Spa-Francorchamps - Reverse",
        track_length_m=6938.0,
        allow_network=False,
    )
    assert rev is None

    # 3. Length mismatch guard (>12% difference, e.g. 1944m Indy vs 6981m GP) rejects mismatch
    wrong_len = lookup_lovely_track_data(
        game="GranTurismo7",
        track_id="gt7_circuit_de_spa_francorchamps",
        track_name="Circuit de Spa-Francorchamps",
        track_length_m=2100.0,
        allow_network=False,
    )
    assert wrong_len is None

    # 4. detect_corners Stage 1 preserves EVERY official turn (even full-throttle T2/T3 Eau Rouge!)
    dist = np.arange(0.0, 6940.0, 2.0, dtype=np.float64)
    n = len(dist)
    speed = np.full(n, 250.0, dtype=np.float64)
    brake = np.zeros(n, dtype=np.float64)
    throttle = np.full(n, 100.0, dtype=np.float64)
    # Only brake for La Source (~310m) & Bus Stop (~6630m) — Eau Rouge stays 100% full throttle!
    speed[(dist >= 250.0) & (dist <= 380.0)] = 75.0
    brake[(dist >= 160.0) & (dist <= 290.0)] = 95.0
    speed[(dist >= 6550.0) & (dist <= 6700.0)] = 65.0
    brake[(dist >= 6450.0) & (dist <= 6580.0)] = 95.0

    ref_df = pd.DataFrame(
        {
            "dist_m": dist,
            "speed_kmh": speed,
            "brake": brake,
            "throttle": throttle,
            "pos_x": np.zeros(n),
            "pos_y": np.zeros(n),
            "pos_z": np.zeros(n),
        }
    )

    corners = detect_corners(
        ref_df,
        track_id="gt7_circuit_de_spa_francorchamps",
        track_name="Circuit de Spa-Francorchamps",
        game="GranTurismo7",
        allow_network=False,
    )
    assert [c.corner_index for c in corners] == [1, 2, 3, 4, 5, 18]
    assert corners[0].name == "T1 La Source"
    assert corners[1].name == "T2"
    assert corners[2].name == "T3 Eau Rouge"
    # Braking zone before La Source (~160m) must be captured inside T1!
    assert corners[0].start_m <= 180.0

    st = get_lovely_track_data_status()
    assert st["manifest_tracks_count"] == 3
    assert st["cached_tracks_count"] == 1


def test_telemetry_candidate_selection_prefers_aligned_fia_over_shifted_sim(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clear_lovely_track_cache()

    tdir = tmp_path / "track_data"
    (tdir / "lmu").mkdir(parents=True, exist_ok=True)
    (tdir / "assettocorsa").mkdir(parents=True, exist_ok=True)

    manifest = {
        "tracks": {
            "lmu": [
                {
                    "trackName": "Circuit de Spa-Francorchamps",
                    "trackId": "circuit de spa-francorchamps",
                    "path": "lmu/spa.json",
                }
            ],
            "assettocorsa": [
                {
                    "trackName": "Circuit de Spa-Francorchamps",
                    "trackId": "spa",
                    "path": "assettocorsa/spa.json",
                }
            ],
        }
    }
    (tdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # Shifted LMU file (~1.8% early, like real LMU Spa vs GT7 Spa)
    lmu_spa = {
        "name": "Circuit de Spa-Francorchamps",
        "length": 6981,
        "turn": [
            {"number": 1, "name": "La Source", "start": 0.030, "marker": 0.040, "end": 0.050},
            {"number": 7, "name": "Les Combes", "start": 0.320, "marker": 0.330, "end": 0.340},
            {"number": 10, "name": "Bruxelles", "start": 0.405, "marker": 0.420, "end": 0.435},
            {"number": 12, "name": "Pouhon", "start": 0.515, "marker": 0.530, "end": 0.545},
            {"number": 19, "name": "Chicane", "start": 0.935, "marker": 0.948, "end": 0.958},
        ],
    }
    # Accurate FIA AC file (includes an unnumbered Kemmel kink that must be skipped!)
    ac_spa = {
        "name": "Circuit de Spa-Francorchamps",
        "length": 6942,
        "turn": [
            {"number": 1, "name": "La Source", "start": 0.049, "marker": 0.057, "end": 0.067},
            {"name": "Kemmel", "start": 0.222, "marker": 0.231, "end": 0.235},  # unnumbered kink
            {"number": 5, "name": "Les Combes", "start": 0.339, "marker": 0.349, "end": 0.358},
            {"number": 8, "name": "Bruxelles", "start": 0.423, "marker": 0.438, "end": 0.455},
            {"number": 10, "name": "Pouhon", "start": 0.536, "marker": 0.553, "end": 0.568},
            {"number": 18, "name": "Chicane", "start": 0.955, "marker": 0.966, "end": 0.975},
        ],
    }
    (tdir / "lmu" / "spa.json").write_text(json.dumps(lmu_spa), encoding="utf-8")
    (tdir / "assettocorsa" / "spa.json").write_text(json.dumps(ac_spa), encoding="utf-8")

    # Build a synthetic GT7 Spa lap whose speed minima match the FIA AC coordinates
    dist = np.arange(0.0, 6940.0, 2.0, dtype=np.float64)
    n = len(dist)
    speed = np.full(n, 240.0, dtype=np.float64)
    brake = np.zeros(n, dtype=np.float64)
    throttle = np.full(n, 100.0, dtype=np.float64)
    for pct, vmin in [(0.056, 70.0), (0.348, 105.0), (0.439, 90.0), (0.552, 145.0), (0.966, 65.0)]:
        center = pct * 6940.0
        mask = np.abs(dist - center) <= 45.0
        speed[mask] = vmin + (240.0 - vmin) * (np.abs(dist[mask] - center) / 45.0) ** 2
        bmask = (dist >= center - 120.0) & (dist <= center - 10.0)
        brake[bmask] = 90.0

    ref_df = pd.DataFrame(
        {
            "dist_m": dist,
            "speed_kmh": speed,
            "brake": brake,
            "throttle": throttle,
            "pos_x": np.zeros(n),
            "pos_y": np.zeros(n),
            "pos_z": np.zeros(n),
        }
    )

    corners = detect_corners(
        ref_df,
        track_id="gt7_circuit_de_spa_francorchamps",
        track_name="Circuit de Spa-Francorchamps",
        game="GranTurismo7",
        allow_network=False,
    )
    # Must pick the aligned FIA AC file (numbers 1, 5, 8, 10, 18) and skip unnumbered Kemmel!
    assert [c.corner_index for c in corners] == [1, 5, 8, 10, 18]
    assert abs(corners[0].apex_m - 0.056 * 6940.0) < 20.0
    assert abs(corners[-1].apex_m - 0.966 * 6940.0) < 20.0


def test_start_finish_offset_calibration_aligns_shifted_single_source(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clear_lovely_track_cache()

    tdir = tmp_path / "track_data"
    (tdir / "assettocorsa").mkdir(parents=True, exist_ok=True)
    manifest = {
        "tracks": {
            "assettocorsa": [
                {
                    "trackName": "Autodromo Nazionale Monza",
                    "trackId": "monza",
                    "path": "assettocorsa/monza.json",
                }
            ]
        }
    }
    (tdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # Official Monza markers shifted by -0.026 relative to GT7 telemetry
    monza_json = {
        "name": "Autodromo Nazionale Monza",
        "length": 5793,
        "turn": [
            {"number": 1, "name": "Rettifilo", "start": 0.090, "marker": 0.098, "end": 0.108},
            {"number": 4, "name": "Roggia", "start": 0.365, "marker": 0.374, "end": 0.384},
            {"number": 6, "name": "Lesmo 1", "start": 0.514, "marker": 0.522, "end": 0.532},
            {"number": 7, "name": "Lesmo 2", "start": 0.602, "marker": 0.612, "end": 0.622},
            {"number": 8, "name": "Ascari", "start": 0.735, "marker": 0.744, "end": 0.754},
            {"number": 11, "name": "Parabolica", "start": 0.896, "marker": 0.905, "end": 0.916},
        ],
    }
    (tdir / "assettocorsa" / "monza.json").write_text(json.dumps(monza_json), encoding="utf-8")

    dist = np.arange(0.0, 5754.0, 2.0, dtype=np.float64)
    n = len(dist)
    speed = np.full(n, 270.0, dtype=np.float64)
    brake = np.zeros(n, dtype=np.float64)
    throttle = np.full(n, 100.0, dtype=np.float64)
    # Telemetry has every real corner shifted by +0.026 (+150m)
    for base_pct, vmin in [(0.098, 55.0), (0.374, 70.0), (0.522, 95.0), (0.612, 100.0), (0.744, 130.0), (0.905, 135.0)]:
        center = (base_pct + 0.026) * 5754.0
        mask = np.abs(dist - center) <= 40.0
        speed[mask] = vmin + (270.0 - vmin) * (np.abs(dist[mask] - center) / 40.0) ** 2
        bmask = (dist >= center - 110.0) & (dist <= center - 10.0)
        brake[bmask] = 95.0

    ref_df = pd.DataFrame(
        {
            "dist_m": dist,
            "speed_kmh": speed,
            "brake": brake,
            "throttle": throttle,
            "pos_x": np.zeros(n),
            "pos_y": np.zeros(n),
            "pos_z": np.zeros(n),
        }
    )

    corners = detect_corners(
        ref_df,
        track_id="gt7_autodromo_nazionale_monza",
        track_name="Autodromo Nazionale Monza",
        game="GranTurismo7",
        allow_network=False,
    )
    assert [c.corner_index for c in corners] == [1, 4, 6, 7, 8, 11]
    # After automatic +2.6% shift calibration, T1 Rettifilo & T11 Parabolica must land within 20m of true apex!
    assert abs(corners[0].apex_m - (0.098 + 0.026) * 5754.0) < 20.0
    assert abs(corners[-1].apex_m - (0.905 + 0.026) * 5754.0) < 20.0


def test_stage2_2d_curvature_detects_full_throttle_and_tight_fantasy_corners(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    clear_lovely_track_cache()

    # Build a synthetic ~2200m rounded rectangle fantasy track (4 distinct 90° corners, R=40m -> kappa=0.025 rad/m)
    # where 2 corners are braking hairpins AND 2 corners are taken 100% FULL THROTTLE!
    pts_x: list[float] = []
    pts_z: list[float] = []
    R = 40.0
    L = 460.0
    step = 2.0

    def _add_line(x0: float, z0: float, x1: float, z1: float) -> None:
        length = float(np.hypot(x1 - x0, z1 - z0))
        cnt = max(2, int(length / step))
        for t in np.linspace(0.0, 1.0, cnt, endpoint=False):
            pts_x.append(x0 + (x1 - x0) * t)
            pts_z.append(z0 + (z1 - z0) * t)

    def _add_arc(cx: float, cz: float, a0: float, a1: float) -> None:
        arc_len = abs(a1 - a0) * R
        cnt = max(4, int(arc_len / step))
        for a in np.linspace(a0, a1, cnt, endpoint=False):
            pts_x.append(cx + R * np.cos(a))
            pts_z.append(cz + R * np.sin(a))

    # Build 4-corner closed loop
    _add_line(0.0, 0.0, L, 0.0)
    _add_arc(L, R, -np.pi / 2, 0.0)
    _add_line(L + R, R, L + R, R + L)
    _add_arc(L, R + L, 0.0, np.pi / 2)
    _add_line(L, 2 * R + L, 0.0, 2 * R + L)
    _add_arc(0.0, R + L, np.pi / 2, np.pi)
    _add_line(-R, R + L, -R, R)
    _add_arc(0.0, R, np.pi, 1.5 * np.pi)

    px = np.array(pts_x, dtype=np.float64)
    pz = np.array(pts_z, dtype=np.float64)
    ds = np.hypot(np.diff(px), np.diff(pz))
    dist = np.concatenate([[0.0], np.cumsum(ds)])
    n = len(dist)

    # Constant 180 km/h full throttle everywhere EXCEPT slight dip at corner 1 & 3 -> corners 2 & 4 are 100% full throttle!
    speed = np.full(n, 180.0, dtype=np.float64)
    brake = np.zeros(n, dtype=np.float64)
    throttle = np.full(n, 100.0, dtype=np.float64)
    speed[(dist >= 460.0) & (dist <= 530.0)] = 110.0
    brake[(dist >= 420.0) & (dist <= 475.0)] = 85.0

    ref_df = pd.DataFrame(
        {
            "dist_m": dist,
            "speed_kmh": speed,
            "brake": brake,
            "throttle": throttle,
            "pos_x": px,
            "pos_y": np.zeros(n),
            "pos_z": pz,
        }
    )

    corners = detect_corners(
        ref_df,
        track_id="gt7_fantasy_circuit",
        track_name="Eiger Fantasy Loop",
        game="GranTurismo7",
        allow_network=False,
    )
    # Must detect ALL 4 geometric corners (including the full-throttle ones where speed never dropped!)
    assert len(corners) >= 4
