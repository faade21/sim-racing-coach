from __future__ import annotations

import copy
from pathlib import Path

from fastapi.testclient import TestClient

from app.analysis.lap_integrity import compute_lap_data_hash
from app.config import settings
from app.main import create_app


def test_lap_export_includes_v2_hash_and_import_rejects_missing_or_tampered_data(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        sessions = client.get("/api/sessions").json()
        laps = client.get(f"/api/sessions/{sessions[0]['id']}/laps").json()
        best_lap = next(l for l in laps if l["lap_number"] == 4)

        exp = client.get(f"/api/laps/{best_lap['id']}/export")
        assert exp.status_code == 200
        exported = exp.json()
        assert exported["format_version"] == 2
        assert len(exported["data_hash"]) == 64
        assert exported["recorded_at"]

        # 1. Missing data_hash is strictly rejected (Option B)
        no_hash = copy.deepcopy(exported)
        no_hash.pop("data_hash")
        r_missing = client.post("/api/laps/import", json=no_hash, headers={"X-App-Language": "de"})
        assert r_missing.status_code == 400
        assert "data_hash" in r_missing.json()["detail"]

        # 2. Tampering with lap_time_s without updating hash is rejected
        tampered_time = copy.deepcopy(exported)
        tampered_time["lap_time_s"] = exported["lap_time_s"] - 1.5
        r_tamp1 = client.post("/api/laps/import", json=tampered_time, headers={"X-App-Language": "en"})
        assert r_tamp1.status_code == 400
        assert "checksum" in r_tamp1.json()["detail"].lower()

        # 3. Tampering with a single telemetry speed point is rejected
        tampered_trace = copy.deepcopy(exported)
        tampered_trace["trace"]["speed_kmh"][100] += 15.0
        r_tamp2 = client.post("/api/laps/import", json=tampered_trace)
        assert r_tamp2.status_code == 400

        # 4. Even if an attacker recomputes the hash after faking an impossible lap time,
        #    Layer 2 physical plausibility validation rejects it!
        fake_resigned = copy.deepcopy(exported)
        fake_resigned["lap_time_s"] = 45.0  # Physically impossible for a 7 km Spa speed trace
        fake_resigned["data_hash"] = compute_lap_data_hash(fake_resigned)
        r_phys = client.post("/api/laps/import", json=fake_resigned, headers={"X-App-Language": "en"})
        assert r_phys.status_code == 400

        # 5. Editing mutable user notes/driver_label keeps the hash valid and preserves recorded_at!
        edited_meta = copy.deepcopy(exported)
        edited_meta["driver_label"] = "Shared Benchmark"
        edited_meta["reference_notes"] = "Racing Soft, TC 1, BB -1"
        r_ok = client.post("/api/laps/import", json=edited_meta)
        assert r_ok.status_code == 200
        refs = client.get("/api/reference-laps").json()
        assert len(refs) == 1
        assert refs[0]["reference_notes"] == "Racing Soft, TC 1, BB -1"
        assert refs[0]["created_at"] == exported["recorded_at"]
