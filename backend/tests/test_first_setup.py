from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AISettingsUpdate, settings
from app.main import create_app
from app.reset_password import main as reset_password_main


def test_first_run_setup_wizard_flow_validation_and_lockdown(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        # 1. Brand-new empty installation requires first-run setup
        me0 = client.get("/api/auth/me").json()
        assert me0["setup_required"] is True
        assert me0["setup_completed"] is False

        # 2. Validation rejects short username (<2), short password (<10), and missing GT7 IP
        r_short_user = client.post(
            "/api/auth/first-setup",
            json={"username": "A", "password": "secret12345", "auth_enabled": True},
        )
        assert r_short_user.status_code == 400

        r_short_pw = client.post(
            "/api/auth/first-setup",
            json={"username": "Christian", "password": "123456789", "auth_enabled": True},
        )
        assert r_short_pw.status_code == 400

        r_missing_ps5 = client.post(
            "/api/auth/first-setup",
            json={
                "username": "Christian",
                "password": "secret12345",
                "auth_enabled": True,
                "installation_variant": "docker",
                "gt7_udp_enabled": True,
                "gt7_playstation_ip": "",
            },
        )
        assert r_missing_ps5.status_code == 400

        # 3. Valid complete setup configures account, AI provider/key, language, and GT7 UDP atomically
        r_ok = client.post(
            "/api/auth/first-setup",
            json={
                "username": "Christian",
                "password": "secret12345",
                "auth_enabled": True,
                "allow_public_spectator": True,
                "language": "de",
                "ai_provider": "gemini",
                "ai_api_key": "AIzaSy-test-first-setup-key",
                "installation_variant": "docker",
                "gt7_udp_enabled": True,
                "gt7_playstation_ip": "192.168.178.42",
                "gt7_relay_enabled": True,
                "gt7_relay_target_host": "192.168.178.20",
            },
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        token = body["token"]
        assert token
        assert body["auth"]["setup_required"] is False
        assert body["auth"]["setup_completed"] is True
        assert body["auth"]["active_rig_driver"] == "Christian"
        assert body["auth"]["installation_variant"] == "docker"

        # 4. Authenticated GET /api/auth/me works with the newly issued token
        hdr = {"Authorization": f"Bearer {token}"}
        me1 = client.get("/api/auth/me", headers=hdr).json()
        assert me1["authenticated"] is True
        assert me1["username"] == "Christian"
        assert me1["role"] == "driver"
        assert me1["setup_required"] is False

        # 5. AI & GT7 UDP settings were persisted cleanly
        ai_cfg = client.get("/api/settings/ai", headers=hdr).json()
        assert ai_cfg["ai_provider"] == "gemini"
        assert ai_cfg["ai_api_key_set"] is True
        assert ai_cfg["language"] == "de"

        gt7_cfg = client.get("/api/settings/gt7-udp", headers=hdr).json()
        assert gt7_cfg["enabled"] is True
        assert gt7_cfg["playstation_ip"] == "192.168.178.42"
        assert gt7_cfg["forward_enabled"] is True
        assert gt7_cfg["forward_host"] == "192.168.178.20"

        # 6. Anonymous client CANNOT re-run first-setup once completed!
        r_anon = client.post(
            "/api/auth/first-setup",
            json={"username": "attacker", "password": "hacked12345", "auth_enabled": True},
        )
        assert r_anon.status_code == 403


def test_existing_installation_never_triggers_setup_wizard(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    # Simulate an existing installation that already saved an AI API key before v1.0
    settings.update_ai_settings(AISettingsUpdate(ai_api_key="AIzaSy-existing-user-key"))

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        me = client.get("/api/auth/me").json()
        assert me["setup_required"] is False
        assert me["setup_completed"] is True


def test_password_reset_cli_updates_password_and_preserves_data(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "_ai_state", None, raising=False)
    monkeypatch.setattr(settings, "_gt7_udp_state", None, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")

    app = create_app(start_udp=False, seed_demo=False)
    with TestClient(app) as client:
        r_setup = client.post(
            "/api/auth/first-setup",
            json={
                "username": "Christian",
                "password": "oldpassword",
                "auth_enabled": True,
                "allow_public_spectator": False,
                "installation_variant": "local",
            },
        )
        assert r_setup.status_code == 200
        old_token = r_setup.json()["token"]

        # Reject < 5 char password via CLI
        assert reset_password_main(["Christian", "1234"]) == 1

        # Reset password via CLI
        assert reset_password_main(["Christian", "newsecret99"]) == 0

    # Fresh app instance picks up updated auth.json & revoked session
    app2 = create_app(start_udp=False, seed_demo=False)
    with TestClient(app2) as client2:
        # Old token was revoked
        me_old = client2.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).json()
        assert me_old["authenticated"] is False

        # Old password rejected, new password works!
        assert client2.post("/api/auth/login", json={"username": "Christian", "password": "oldpassword"}).status_code == 401
        r_new = client2.post("/api/auth/login", json={"username": "Christian", "password": "newsecret99"})
        assert r_new.status_code == 200
        assert r_new.json()["username"] == "Christian"

        # --disable-auth disables login protection while preserving Christian in users/rig_drivers
        assert reset_password_main(["--disable-auth"]) == 0

    app3 = create_app(start_udp=False, seed_demo=False)
    with TestClient(app3) as client3:
        me_open = client3.get("/api/auth/me").json()
        assert me_open["auth_enabled"] is False
        assert me_open["can_edit"] is True
        assert me_open["active_rig_driver"] == "Christian"
        assert any(u["username"] == "Christian" for u in me_open["users"])
