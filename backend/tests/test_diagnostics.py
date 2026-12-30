from __future__ import annotations

import io
import json
import logging
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AISettingsUpdate, GT7UDPSettingsUpdate, settings
from app.diagnostics import install_diagnostic_log_handler, redact_secrets_text
from app.main import create_app


def test_redact_secrets_text_strips_keys_tokens_and_private_ips():
    raw = (
        "Failed request to https://api.example.com?key=AIzaSySuperSecretKey1234567890 "
        "Authorization: Bearer tok_live_abc123456789 "
        "OpenAI=sk-proj1234567890abcdef PS5=192.168.178.42 local=127.0.0.1"
    )
    redacted = redact_secrets_text(raw)
    assert "AIzaSySuperSecretKey" not in redacted
    assert "tok_live_abc123456789" not in redacted
    assert "sk-proj1234567890abcdef" not in redacted
    assert "192.168.178.42" not in redacted
    assert "127.0.0.1" in redacted


def test_diagnostic_bundle_zip_endpoint_auth_contents_and_zero_secret_leakage(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    install_diagnostic_log_handler()
    secret_ai_key = "AIzaSyTestDiagnosticSecretKey987654321"
    secret_tts_key = "sk-testTtsSecretKey123456789012"
    secret_pw = "UltraSecretPassword99!"
    secret_ps5_ip = "192.168.178.77"

    settings.update_ai_settings(
        AISettingsUpdate(
            ai_api_key=secret_ai_key,
            tts_api_key=secret_tts_key,
            language="de",
        )
    )
    settings.update_gt7_udp_settings(
        GT7UDPSettingsUpdate(
            enabled=True,
            playstation_ip=secret_ps5_ip,
            forward_enabled=True,
            forward_host="192.168.178.55",
        )
    )

    app = create_app(start_udp=False, seed_demo=True)
    with TestClient(app) as client:
        # Configure driver login via first-setup so auth is active
        setup_res = client.post(
            "/api/auth/first-setup",
            json={
                "username": "Christian",
                "password": secret_pw,
                "auth_enabled": True,
                "allow_public_spectator": True,
                "language": "de",
                "ai_provider": "gemini",
                "ai_api_key": secret_ai_key,
                "installation_variant": "docker",
                "gt7_udp_enabled": True,
                "gt7_playstation_ip": secret_ps5_ip,
            },
        )
        assert setup_res.status_code == 200
        driver_token = setup_res.json()["token"]
        assert driver_token

        # Emit a log line containing sensitive values to prove log redaction works too
        monkeypatch.setenv("APP_BUILD_NUMBER", "42")
        monkeypatch.setenv("APP_GIT_SHA", "94cd571abcdef")
        monkeypatch.setenv("APP_BUILD_TIME", "2026-12-30T18:55:00Z")

        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        health_json = r_health.json()
        assert health_json["build_number"] == "42"
        assert health_json["git_sha"] == "94cd571"
        assert health_json["build_time"] == "2026-12-30T18:55:00Z"

        logging.getLogger("test.diag").info(
            "Simulated debug line key=%s Bearer %s ip=%s",
            secret_ai_key,
            driver_token,
            secret_ps5_ip,
        )

        # 1. Anonymous spectator must NOT be allowed to download diagnostic bundles
        r_unauth = client.get("/api/diagnostics/bundle")
        assert r_unauth.status_code in (401, 403)

        # 2. Authenticated driver downloads full diagnostic ZIP (with Parquet traces)
        headers = {"Authorization": f"Bearer {driver_token}"}
        r_zip = client.get("/api/diagnostics/bundle?include_traces=true", headers=headers)
        assert r_zip.status_code == 200
        assert "application/zip" in r_zip.headers["content-type"]
        assert "coach-diagnostic-" in r_zip.headers.get("content-disposition", "")

        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = set(zf.namelist())
            assert {
                "meta.json",
                "settings_sanitized.json",
                "race_state.json",
                "session_summary.json",
                "backend_recent.log",
            }.issubset(names)
            trace_entries = [n for n in names if n.startswith("traces/") and n.endswith(".parquet")]
            assert len(trace_entries) >= 1

            # Verify valid JSON payloads
            meta = json.loads(zf.read("meta.json").decode("utf-8"))
            assert meta["installation_variant"] == "docker"
            assert meta["build_number"] == "42"
            assert meta["git_sha"] == "94cd571"
            assert meta["build_time"] == "2026-12-30T18:55:00Z"
            sett = json.loads(zf.read("settings_sanitized.json").decode("utf-8"))
            assert sett["ai_settings"]["ai_api_key_set"] is True
            assert sett["gt7_udp"]["playstation_ip"] == "x.x.x.x"

            # STRICT ZERO-LEAK CHECK across every text file in the archive!
            for member in ("meta.json", "settings_sanitized.json", "race_state.json", "session_summary.json", "backend_recent.log"):
                txt = zf.read(member).decode("utf-8", errors="replace")
                assert secret_ai_key not in txt, f"AI key leaked in {member}"
                assert secret_tts_key not in txt, f"TTS key leaked in {member}"
                assert secret_pw not in txt, f"Password leaked in {member}"
                assert driver_token not in txt, f"Auth token leaked in {member}"
                assert secret_ps5_ip not in txt, f"PS5 IP leaked in {member}"
                assert "192.168.178.55" not in txt, f"Relay IP leaked in {member}"

        # 3. include_traces=false omits Parquet traces cleanly
        r_no_traces = client.get("/api/diagnostics/bundle?include_traces=false", headers=headers)
        assert r_no_traces.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_no_traces.content), "r") as zf:
            assert not any(n.startswith("traces/") for n in zf.namelist())
