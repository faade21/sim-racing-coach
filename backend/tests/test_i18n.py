from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.analysis.delta_engine import analyze_lap_comparison
from app.analysis.sector_incident_analyzer import detect_lap_incident
from app.coach.gemini_coach import GeminiCoachService, _deterministic_fallback
from app.config import AISettingsUpdate, normalize_language, settings
from app.ingest.demo_generator import create_demo_session
from app.main import create_app
from app.models import TelemetryFrame
from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine
from app.race.tactical_advisor import TacticalAdvisorService
from app.storage.db import Database
from app.storage.parquet_store import load_lap_trace


def test_normalize_language_and_settings_persistence(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    assert normalize_language("de") == "de"
    assert normalize_language("de-DE") == "de"
    assert normalize_language("DE_at") == "de"
    assert normalize_language("en") == "en"
    assert normalize_language("en-US") == "en"
    assert normalize_language("fr-FR") == "en"
    assert normalize_language(None) == "en"
    assert normalize_language("") == "en"

    # Default backend language is English
    assert settings.get_language() == "en"
    assert settings.get_language("de-CH") == "de"

    # Persist switch to German and verify pit_radio_language stays in sync
    pub_de = settings.update_ai_settings(AISettingsUpdate(language="de"))
    assert pub_de.language == "de"
    assert settings.get_language() == "de"
    assert settings.pit_radio_language == "de"

    # Reload from disk into a fresh state
    settings._ai_state = None
    assert settings.get_language() == "de"

    # Switch back to English
    pub_en = settings.update_ai_settings(AISettingsUpdate(language="en"))
    assert pub_en.language == "en"
    assert settings.get_language() == "en"
    assert settings.pit_radio_language == "en"


def test_lap_comparison_and_incident_diagnostics_switch_between_de_and_en(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)

    db = Database(tmp_path / "i18n.db")
    sid = create_demo_session(db)
    session = db.get_session(sid)
    assert session is not None
    laps = db.list_laps(sid)
    lap4 = next(l for l in laps if l.lap_number == 4)
    lap6 = next(l for l in laps if l.lap_number == 6)
    row4 = db.get_lap_row(lap4.id)
    row6 = db.get_lap_row(lap6.id)
    assert row4 and row6

    df4 = load_lap_trace(row4["parquet_path"])
    df6 = load_lap_trace(row6["parquet_path"])

    comp_en = analyze_lap_comparison(
        session=session, lap=lap6, reference_lap=lap4, lap_df=df6, ref_df=df4, lang="en"
    )
    comp_de = analyze_lap_comparison(
        session=session, lap=lap6, reference_lap=lap4, lap_df=df6, ref_df=df4, lang="de"
    )

    en_labels = [iss.label for c in comp_en.top_focus_corners for iss in c.issues]
    de_labels = [iss.label for c in comp_de.top_focus_corners for iss in c.issues]
    assert any("braking" in lbl.lower() or "coasting" in lbl.lower() or "exit" in lbl.lower() for lbl in en_labels)
    assert any("gebremst" in lbl.lower() or "coasting" in lbl.lower() or "exit" in lbl.lower() or "ausgang" in lbl.lower() for lbl in de_labels)
    assert en_labels != de_labels

    # Incident details switch cleanly
    dist = np.arange(0.0, 4000.0, 2.0, dtype=np.float64)
    speed = np.full(len(dist), 180.0, dtype=np.float64)
    speed[(dist >= 1800.0) & (dist <= 1900.0)] = 10.0
    spin_df = pd.DataFrame({"dist_m": dist, "speed_kmh": speed})

    tag_en, detail_en, _, _ = detect_lap_incident(
        spin_df, lap_number=3, lap_time_s=115.0, is_outlap=False, is_inlap=False, lang="en"
    )
    tag_de, detail_de, _, _ = detect_lap_incident(
        spin_df, lap_number=3, lap_time_s=115.0, is_outlap=False, is_inlap=False, lang="de"
    )
    assert tag_en == "spin" and "Spin" in detail_en
    assert tag_de == "spin" and "Dreher" in detail_de


def test_coach_tactical_advisor_and_race_engine_localization(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    # 1. Coach deterministic fallback in EN vs DE
    db = Database(tmp_path / "coach_i18n.db")
    sid = create_demo_session(db)
    session = db.get_session(sid)
    assert session is not None
    laps = db.list_laps(sid)
    lap4 = next(l for l in laps if l.lap_number == 4)
    lap6 = next(l for l in laps if l.lap_number == 6)
    row4 = db.get_lap_row(lap4.id)
    row6 = db.get_lap_row(lap6.id)
    assert row4 and row6

    comp_en = analyze_lap_comparison(
        session=session,
        lap=lap6,
        reference_lap=lap4,
        lap_df=load_lap_trace(row6["parquet_path"]),
        ref_df=load_lap_trace(row4["parquet_path"]),
        lang="en",
    )
    comp_de = analyze_lap_comparison(
        session=session,
        lap=lap6,
        reference_lap=lap4,
        lap_df=load_lap_trace(row6["parquet_path"]),
        ref_df=load_lap_trace(row4["parquet_path"]),
        lang="de",
    )

    coach = GeminiCoachService()
    fb_en = coach.generate_lap_debrief(comp_en, lang="en")
    fb_de = coach.generate_lap_debrief(comp_de, lang="de")
    assert fb_en["radio_script"] != fb_de["radio_script"]
    assert "Biggest gains" in fb_en["headline"]
    assert "Größter Hebel" in fb_de["headline"]
    assert _deterministic_fallback(comp_en, lang="en")["headline"] != _deterministic_fallback(comp_de, lang="de")["headline"]

    # 2. RaceStrategyEngine + TacticalAdvisor in EN vs DE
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
        current_lap=4,
        completed_laps=3,
        fuel=30.0,
        max_fuel=100.0,
        speed_kmh=210.0,
    )
    eng.process_live_frame(frame)
    eng.on_lap_finished(110.0, 4.0, is_clean=True)
    eng.on_lap_finished(110.1, 4.0, is_clean=True)

    st_en = eng.get_state(lang="en")
    st_de = eng.get_state(lang="de")
    assert st_en.pit_recommendation != st_de.pit_recommendation

    confirm_en = eng.set_pit_confirmed(True, lang="en")
    assert "Pit confirmed" in confirm_en.radio_script
    confirm_de = eng.set_pit_confirmed(True, lang="de")
    assert "Box bestätigt" in confirm_de.radio_script

    advisor = TacticalAdvisorService(coach)
    tac_en = advisor.generate_tactical_plans(st_en, lang="en")
    tac_de = advisor.generate_tactical_plans(st_de, lang="de")
    assert len(tac_en.variants) == 3 and len(tac_de.variants) == 3
    assert all(v.risk_level in ("Low", "Medium", "High") for v in tac_en.variants)
    assert all(v.risk_level in ("Niedrig", "Mittel", "Hoch") for v in tac_de.variants)


def test_api_x_app_language_header_routes_to_de_and_en(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        # 1. Settings language update via REST
        r_put = client.put("/api/settings/ai", json={"language": "de"})
        assert r_put.status_code == 200
        assert r_put.json()["language"] == "de"

        # 2. X-App-Language header overrides backend setting per request
        sessions = client.get("/api/sessions").json()
        laps = client.get(f"/api/sessions/{sessions[0]['id']}/laps").json()
        lap_id = laps[-1]["id"]

        cmp_en = client.get(f"/api/laps/{lap_id}/compare", headers={"X-App-Language": "en"}).json()
        cmp_de = client.get(f"/api/laps/{lap_id}/compare", headers={"X-App-Language": "de"}).json()
        en_issues = [i["label"] for c in cmp_en["top_focus_corners"] for i in c["issues"]]
        de_issues = [i["label"] for c in cmp_de["top_focus_corners"] for i in c["issues"]]
        assert en_issues != de_issues

        # 3. Pit confirm alert respects X-App-Language header
        p_en = client.post("/api/race/pit-confirm", json={"confirmed": True}, headers={"X-App-Language": "en"}).json()
        assert "Pit confirmed" in p_en["alert"]["radio_script"]
        p_de = client.post("/api/race/pit-confirm", json={"confirmed": True}, headers={"X-App-Language": "de"}).json()
        assert "Box bestätigt" in p_de["alert"]["radio_script"]
