from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, JSONResponse
from pydantic import BaseModel

from app.analysis.delta_engine import analyze_lap_comparison
from app.analysis.lap_integrity import compute_lap_data_hash, verify_lap_import_integrity
from app.analysis.gt7_catalog import get_gt7_catalog_status, list_gt7_tracks, refresh_gt7_catalog
from app.analysis.lovely_track_data import get_lovely_track_data_status, refresh_lovely_track_data
from app.auth import (
    ActiveRigDriverRequest,
    AuthManager,
    AuthMeResponse,
    AuthSetupRequest,
    CreateUserRequest,
    FirstSetupRequest,
    LoginRequest,
    RenameUserRequest,
    RigDriverNameRequest,
)
from app.coach.car_garage import CarGarageService
from app.coach.gemini_coach import GeminiCoachService
from app.coach.pit_radio import PitRadioService
from app.config import (
    AISettingsPublic,
    AISettingsUpdate,
    GT7UDPSettingsUpdate,
    PROJECT_ROOT,
    chmod_private,
    resolve_voice_name,
    settings,
)
from app.ingest.demo_generator import create_demo_session
from app.ingest.gt7_udp_receiver import GT7NativeUDPReceiver
from app.ingest.udp_receiver import TelemetryUDPReceiver
from app.race.strategy_engine import RaceConfigUpdate, RaceStrategyEngine, RaceStrategyState
from app.version import get_build_info
from app.race.tactical_advisor import TacticalAdvisorService, TacticalPlanResponse
from app.models import (
    ChatRequest,
    ChatResponse,
    CoachDebriefResponse,
    LapComparisonResponse,
    LapSummary,
    LiveStatus,
    SessionSummary,
)
from app.storage.db import Database
from app.storage.parquet_store import load_lap_trace, resolve_lap_trace_path, save_lap_trace

logger = logging.getLogger(__name__)


class RadioToggleRequest(BaseModel):
    enabled: bool


class ApiKeyUpdateRequest(BaseModel):
    gemini_api_key: str


class RadioTestRequest(BaseModel):
    sample_text: str = ""
    play_locally: bool = False
    lang: Optional[str] = None


class DebriefRequest(BaseModel):
    reference_lap_id: Optional[int] = None
    reference_mode: str = "session_best"
    force_refresh: bool = False
    generate_audio: bool = False
    play_locally: bool = False


class LapImportPayload(BaseModel):
    format_version: int = 2
    data_hash: Optional[str] = None
    recorded_at: str = ""
    driver_label: str = "Importierte Referenz"
    reference_notes: str = ""
    game: str = "Unknown"
    track_id: str = ""
    track_name: str = ""
    track_length_m: float = 0.0
    car_id: str = ""
    car_model: str = ""
    car_class: str = ""
    lap_number: int = 1
    lap_time_s: float
    s1_s: Optional[float] = None
    s2_s: Optional[float] = None
    s3_s: Optional[float] = None
    max_speed_kmh: float = 0.0
    avg_tyre_temp_c: float = 0.0
    max_tyre_temp_c: float = 0.0
    trace: dict[str, list]


class PromoteReferenceRequest(BaseModel):
    driver_label: str = ""
    reference_notes: str = ""


class UpdateReferenceRequest(BaseModel):
    driver_label: Optional[str] = None
    reference_notes: Optional[str] = None


class CarImageRequest(BaseModel):
    car_model: str
    car_id: str = ""
    car_class: str = ""
    force: bool = False


class RaceSimulateRequest(BaseModel):
    scenario: str = "pit_window"
    generate_audio: bool = False


class TacticalPlanRequest(BaseModel):
    focus_note: str = ""
    generate_audio: bool = False


class SelectTacticalPlanRequest(BaseModel):
    plan_code: str = ""
    plan_title: str = ""
    generate_audio: bool = False


class PitConfirmRequest(BaseModel):
    confirmed: bool = True
    generate_audio: bool = False


class SessionDriverUpdateRequest(BaseModel):
    driver_label: str = ""


class SimHubSwitchGameRequest(BaseModel):
    game: str
    force: bool = False


_SIMHUB_GAME_MAP: dict[str, tuple[str, str]] = {
    "assettocorsacompetizione": ("AssettoCorsaCompetizione", "Assetto Corsa Competizione"),
    "acc": ("AssettoCorsaCompetizione", "Assetto Corsa Competizione"),
    "iracing": ("IRacing", "iRacing"),
    "lmu": ("LMU", "Le Mans Ultimate"),
    "lemansultimate": ("LMU", "Le Mans Ultimate"),
    "granturismo7": ("GranTurismo7", "Gran Turismo 7"),
    "gt7": ("GranTurismo7", "Gran Turismo 7"),
}


def _find_simhub_exe() -> Optional[Path]:
    candidates = [
        Path(r"C:\Program Files (x86)\SimHub\SimHubWPF.exe"),
        Path(r"C:\Program Files\SimHub\SimHubWPF.exe"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def build_api_router(
    db: Database,
    receiver: TelemetryUDPReceiver,
    coach: GeminiCoachService,
    radio: PitRadioService,
    race_engine: Optional[RaceStrategyEngine] = None,
    auth_manager: Optional[AuthManager] = None,
    gt7_udp: Optional[GT7NativeUDPReceiver] = None,
) -> APIRouter:
    router = APIRouter(prefix="/api")
    garage = CarGarageService()
    race = race_engine or RaceStrategyEngine()
    tactical_advisor = TacticalAdvisorService(coach)
    auth = auth_manager or AuthManager()

    def _resolve_req_lang(request: Request, explicit: Optional[str] = None) -> str:
        raw = explicit or request.query_params.get("lang") or request.headers.get("x-app-language")
        return settings.get_language(raw)

    def _resolve_comparison(
        lap_id: int,
        reference_lap_id: Optional[int] = None,
        reference_mode: str = "session_best",
        lang: Optional[str] = None,
    ) -> LapComparisonResponse:
        lap_row = db.get_lap_row(lap_id)
        if not lap_row:
            raise HTTPException(status_code=404, detail="Runde nicht gefunden.")

        session = db.get_session(lap_row["session_id"])
        if not session:
            raise HTTPException(status_code=404, detail="Session nicht gefunden.")

        laps = db.list_laps(session.id)
        lap_map = {l.id: l for l in laps}
        lap_summary = lap_map.get(lap_id)
        if not lap_summary:
            raise HTTPException(status_code=404, detail="Runden-Metadaten nicht gefunden.")

        ref_id = reference_lap_id
        if ref_id is None:
            ref_id = db.get_best_reference_lap_id(
                session.id,
                exclude_lap_id=None,
                all_time=(reference_mode == "all_time_best"),
            )
        if ref_id is None:
            ref_id = lap_id

        ref_row = db.get_lap_row(ref_id)
        if not ref_row:
            raise HTTPException(status_code=404, detail="Referenzrunde nicht gefunden.")

        ref_summary = lap_map.get(ref_id)
        if not ref_summary:
            ref_laps = db.list_laps(ref_row["session_id"])
            ref_summary = next((l for l in ref_laps if l.id == ref_id), lap_summary)

        lap_df = load_lap_trace(lap_row["parquet_path"])
        ref_df = load_lap_trace(ref_row["parquet_path"])

        return analyze_lap_comparison(
            session=session,
            lap=lap_summary,
            reference_lap=ref_summary,
            lap_df=lap_df,
            ref_df=ref_df,
            max_focus_corners=settings.get_ai_settings().pit_radio_max_focus_corners,
            session_laps=laps,
            lang=lang,
        )

    @router.get("/health")
    def health() -> dict:
        build = get_build_info()
        return {
            "status": "ok",
            "version": build["version"],
            "build_number": build["build_number"],
            "git_sha": build["git_sha"],
            "build_time": build["build_time"],
            "gemini_configured": settings.has_valid_ai_key(),
        }

    _simhub_proc_cache: dict[str, object] = {"ts": 0.0, "running": False}
    _simhub_log_cache: dict[str, object] = {"mtime": 0.0, "size": 0, "game": ""}
    _simhub_switch_hint: dict[str, object] = {"ts": 0.0, "game": ""}

    def _is_simhub_process_running() -> bool:
        now = time.monotonic()
        if now - float(_simhub_proc_cache["ts"]) < 4.0:
            return bool(_simhub_proc_cache["running"])
        running = False
        try:
            import subprocess
            import sys as _sys

            if _sys.platform == "win32":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                out = subprocess.run(
                    ["tasklist", "/FI", "IMAGENAME eq SimHubWPF.exe", "/NH"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    creationflags=creationflags,
                )
                running = "simhubwpf.exe" in (out.stdout or "").lower()
        except Exception:
            running = False
        _simhub_proc_cache["ts"] = now
        _simhub_proc_cache["running"] = running
        return running

    def _read_simhub_active_game_from_log() -> str:
        # Short optimistic hint right after user clicks a tile in GameSwitcherModal
        if time.monotonic() - float(_simhub_switch_hint["ts"]) < 8.0 and _simhub_switch_hint["game"]:
            return str(_simhub_switch_hint["game"])
        exe = _find_simhub_exe()
        if exe is None:
            return ""
        log_path = exe.parent / "Logs" / "SimHub.txt"
        try:
            st = log_path.stat()
            if st.st_mtime == _simhub_log_cache["mtime"] and st.st_size == _simhub_log_cache["size"]:
                return str(_simhub_log_cache["game"])
            with log_path.open("rb") as f:
                if st.st_size > 131072:
                    f.seek(-131072, 2)
                tail = f.read().decode("utf-8", errors="ignore")
            matches = re.findall(
                r"(?:\(Re\)Starting\s+([A-Za-z0-9_]+)\s+Game Manager|([A-Za-z0-9_]+)\s+game manager created)",
                tail,
            )
            game_name = ""
            if matches:
                last_m = matches[-1]
                game_name = (last_m[0] or last_m[1] or "").strip()
            _simhub_log_cache["mtime"] = st.st_mtime
            _simhub_log_cache["size"] = st.st_size
            _simhub_log_cache["game"] = game_name
            return game_name
        except Exception:
            return ""

    @router.post("/simhub/switch-game")
    def switch_simhub_game(req: SimHubSwitchGameRequest, request: Request) -> dict:
        import subprocess

        auth.require_driver(request)
        key = re.sub(r"[^a-z0-9]", "", (req.game or "").lower())
        entry = _SIMHUB_GAME_MAP.get(key)
        if not entry:
            raise HTTPException(status_code=400, detail=f"Unbekannter Simulator: {req.game}")
        game_code, display_name = entry

        status = receiver.get_live_status()
        if status.simhub_connected and status.speed_kmh > 15.0 and not req.force:
            raise HTTPException(
                status_code=409,
                detail="Fahrzeug bewegt sich gerade – Wechsel abgebrochen (oder explizit bestätigen).",
            )

        exe = _find_simhub_exe()
        plugin_online = receiver.is_simhub_plugin_online()
        is_remote_plugin = plugin_online and receiver.simhub_peer_host not in ("127.0.0.1", "localhost")

        # Bidirectional Remote/Docker switch: send switch_game over UDP 20778 to the connected SimHub plugin!
        if (exe is None and plugin_online) or is_remote_plugin:
            receiver.send_simhub_switch_game(game_code)
            _simhub_switch_hint["ts"] = time.monotonic()
            _simhub_switch_hint["game"] = game_code
            return {
                "ok": True,
                "game_code": game_code,
                "display_name": display_name,
                "via": "udp_plugin",
                "message": f"SimHub (Remote-Plugin) wechselt auf {display_name}...",
            }

        if exe is None:
            raise HTTPException(
                status_code=404,
                detail="SimHubWPF.exe lokal nicht gefunden und kein Remote-SimHub-Plugin verbunden.",
            )

        # Auto-adjust LMU code if SimHub PluginsData uses 'LeMansUltimate' on this machine
        if game_code == "LMU" and (exe.parent / "PluginsData" / "LeMansUltimate").exists():
            game_code = "LeMansUltimate"

        try:
            subprocess.Popen(
                [str(exe), "-switchgame", game_code],
                cwd=str(exe.parent),
                shell=False,
            )
            _simhub_switch_hint["ts"] = time.monotonic()
            _simhub_switch_hint["game"] = game_code
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"SimHub-Wechsel fehlgeschlagen: {exc}") from exc

        return {
            "ok": True,
            "game_code": game_code,
            "display_name": display_name,
            "message": f"SimHub wechselt auf {display_name}...",
        }

    @router.get("/simhub/game-logo/{game}")
    def get_simhub_game_logo(game: str, request: Request) -> FileResponse:
        """Serves locally installed SimHub game banners via strict 4-game whitelist (no logos committed to Git)."""
        auth.require_read_access(request)
        key = re.sub(r"[^a-z0-9]", "", (game or "").lower())
        logo_candidates: dict[str, tuple[str, ...]] = {
            "assettocorsacompetizione": ("805550.jpg", "AssettoCorsaCompetizione.jpg", "AssettoCorsaCompetizione.png"),
            "acc": ("805550.jpg", "AssettoCorsaCompetizione.jpg", "AssettoCorsaCompetizione.png"),
            "iracing": ("iRacing.jpg", "IRacing.png"),
            "lmu": ("2399420.jpg", "LMU.jpg", "LeMansUltimate.jpg"),
            "lemansultimate": ("2399420.jpg", "LMU.jpg", "LeMansUltimate.jpg"),
            "granturismo7": ("GranTurismo7.jpg", "GranTurismo7.png"),
            "gt7": ("GranTurismo7.jpg", "GranTurismo7.png"),
        }
        candidates = logo_candidates.get(key)
        if not candidates:
            raise HTTPException(status_code=404, detail="Unbekannter Simulator.")

        exe = _find_simhub_exe()
        if exe is None:
            raise HTTPException(status_code=404, detail="SimHub nicht lokal installiert.")

        logos_dir = exe.parent / "Logos"
        for fname in candidates:
            target = logos_dir / fname
            if target.exists() and target.is_file():
                media = "image/png" if target.suffix.lower() == ".png" else "image/jpeg"
                return FileResponse(
                    str(target),
                    media_type=media,
                    headers={"Cache-Control": "public, max-age=86400"},
                )
        raise HTTPException(status_code=404, detail="Lokales SimHub-Logo nicht gefunden.")

    @router.get("/gt7/catalog")
    def gt7_catalog_status(request: Request) -> dict:
        auth.require_read_access(request)
        return get_gt7_catalog_status()

    @router.post("/gt7/catalog/refresh")
    def gt7_catalog_refresh(request: Request) -> dict:
        auth.require_driver(request)
        res = refresh_gt7_catalog(force=True)
        backfilled = 0
        if res.get("ok"):
            backfilled = db.backfill_gt7_sessions()
        res["backfilled_sessions"] = backfilled
        return res

    @router.get("/tracks/catalog")
    def track_data_catalog_status(request: Request) -> dict:
        auth.require_read_access(request)
        return get_lovely_track_data_status()

    @router.post("/tracks/catalog/refresh")
    def track_data_catalog_refresh(request: Request) -> dict:
        auth.require_driver(request)
        return refresh_lovely_track_data(force=True)

    # --- Auth & Spectator / Driver Mode ---
    @router.get("/auth/me", response_model=AuthMeResponse)
    def auth_me(request: Request) -> AuthMeResponse:
        return auth.get_me(request)

    @router.post("/auth/login")
    def auth_login(req: LoginRequest, request: Request) -> dict:
        client_ip = request.client.host if request.client else ""
        return auth.login(req.username, req.password, client_ip=client_ip)

    @router.post("/auth/logout")
    def auth_logout(request: Request) -> dict:
        auth.logout(request)
        return {"ok": True}

    @router.put("/auth/config", response_model=AuthMeResponse)
    def auth_configure(req: AuthSetupRequest, request: Request) -> AuthMeResponse:
        return auth.configure(req, request)

    @router.post("/auth/first-setup")
    async def auth_first_setup(req: FirstSetupRequest, request: Request) -> dict:
        # Validate GT7 IPs before mutating anything if GT7 Direct UDP was requested
        ps_ip = req.gt7_playstation_ip.strip()
        relay_host = req.gt7_relay_target_host.strip()
        if req.gt7_udp_enabled and not ps_ip:
            raise HTTPException(
                status_code=400,
                detail="Bitte die PlayStation-IP-Adresse angeben, wenn GT7 Direkt-UDP aktiviert ist.",
            )
        if req.gt7_udp_enabled and req.gt7_relay_enabled and not relay_host:
            raise HTTPException(
                status_code=400,
                detail="Bitte die Ziel-IP für das 1:1 UDP-Relay angeben.",
            )

        me, token = auth.complete_first_setup(req, request)

        # Apply language + AI provider & optional token with sensible pre-filled defaults
        ai_update_kwargs: dict = {
            "language": req.language,
            "ai_provider": req.ai_provider,
            "ai_model": "gemini-3.8-flash" if req.ai_provider == "gemini" else "gpt-4o-mini",
            "ai_base_url": "" if req.ai_provider == "gemini" else "https://api.openai.com/v1",
            "tts_provider": req.ai_provider,
            "tts_model": "gemini-2.5-flash-preview-tts" if req.ai_provider == "gemini" else "tts-1",
            "tts_voice_name": "Charon" if req.ai_provider == "gemini" else "onyx",
        }
        if req.ai_api_key.strip():
            ai_update_kwargs["ai_api_key"] = req.ai_api_key.strip()
        settings.update_ai_settings(AISettingsUpdate(**ai_update_kwargs))

        # Apply GT7 Direct UDP settings when chosen during setup
        if req.gt7_udp_enabled:
            updated_gt7 = settings.update_gt7_udp_settings(
                GT7UDPSettingsUpdate(
                    enabled=True,
                    playstation_ip=ps_ip,
                    heartbeat_port=33739,
                    listen_port=33740,
                    packet_type="~",
                    forward_enabled=bool(req.gt7_relay_enabled),
                    forward_host=relay_host if req.gt7_relay_enabled else "127.0.0.1",
                    forward_port=33741,
                )
            )
            if gt7_udp is not None:
                try:
                    await gt7_udp.reconfigure(updated_gt7)
                except Exception as exc:
                    logger.warning("GT7 UDP reconfigure during first-setup failed: %s", exc)

        return {"token": token, "auth": me.model_dump()}

    @router.post("/auth/users", response_model=AuthMeResponse)
    def auth_add_user(req: CreateUserRequest, request: Request) -> AuthMeResponse:
        return auth.add_user(req, request)

    @router.patch("/auth/users/{username}", response_model=AuthMeResponse)
    def auth_rename_user(username: str, req: RenameUserRequest, request: Request) -> AuthMeResponse:
        me, old_name, new_name = auth.rename_user(username, req.new_username, request)
        renamed_n = db.rename_driver_label(old_name, new_name)
        logger.info("Renamed user '%s' -> '%s' (%s session(s) migrated)", old_name, new_name, renamed_n)
        return me

    @router.delete("/auth/users/{username}", response_model=AuthMeResponse)
    def auth_delete_user(username: str, request: Request) -> AuthMeResponse:
        return auth.delete_user(username, request)

    @router.put("/auth/rig-driver", response_model=AuthMeResponse)
    def set_active_rig_driver(req: ActiveRigDriverRequest, request: Request) -> AuthMeResponse:
        return auth.set_active_rig_driver(req.driver_name, request)

    @router.post("/auth/rig-drivers", response_model=AuthMeResponse)
    def add_rig_driver(req: RigDriverNameRequest, request: Request) -> AuthMeResponse:
        return auth.add_rig_driver(req.driver_name, request)

    @router.delete("/auth/rig-drivers/{driver_name}", response_model=AuthMeResponse)
    def remove_rig_driver(driver_name: str, request: Request) -> AuthMeResponse:
        return auth.remove_rig_driver(driver_name, request)

    @router.get("/live", response_model=LiveStatus)
    def live_status(request: Request) -> LiveStatus:
        auth.require_read_access(request)
        status = receiver.get_live_status()
        gt7_cfg = settings.get_gt7_udp_settings()
        gt7_enabled = gt7_udp.is_enabled if gt7_udp is not None else gt7_cfg.enabled
        gt7_connected = gt7_udp.is_connected if gt7_udp is not None else False
        gt7_relay_active = bool(gt7_enabled and gt7_cfg.forward_enabled and gt7_connected)

        plugin_online = receiver.is_simhub_plugin_online()
        simhub_on_non_gt7 = receiver.is_simhub_on_non_gt7_game()
        gt7_effective_connected = False if simhub_on_non_gt7 else gt7_connected
        gt7_on_track = False if simhub_on_non_gt7 else (gt7_udp.is_car_on_track if gt7_udp is not None else False)

        status.gt7_native_enabled = gt7_enabled
        status.gt7_native_connected = gt7_effective_connected
        status.gt7_relay_active = bool(gt7_enabled and gt7_cfg.forward_enabled and gt7_connected)

        running = True if (plugin_online or (status.simhub_connected and not gt7_effective_connected)) else _is_simhub_process_running()
        status.simhub_running = running
        if plugin_online:
            status.plugin_installed = True

        switch_hint_active = (
            time.monotonic() - float(_simhub_switch_hint["ts"]) < 8.0 and bool(_simhub_switch_hint["game"])
        )
        if simhub_on_non_gt7:
            status.simhub_active_game = (
                str(_simhub_switch_hint["game"])
                if switch_hint_active
                else receiver.get_simhub_plugin_game()
            )
        elif gt7_effective_connected and (gt7_on_track or not plugin_online):
            status.simhub_active_game = "GranTurismo7"
        elif status.simhub_connected and status.game:
            status.simhub_active_game = status.game
        elif switch_hint_active:
            status.simhub_active_game = str(_simhub_switch_hint["game"])
        elif plugin_online and receiver.get_simhub_plugin_game():
            status.simhub_active_game = receiver.get_simhub_plugin_game()
        elif running and status.plugin_installed:
            status.simhub_active_game = _read_simhub_active_game_from_log()
        else:
            status.simhub_active_game = ""
        return status

    @router.post("/live/radio")
    def toggle_radio(req: RadioToggleRequest, request: Request) -> dict:
        auth.require_driver(request)
        receiver.radio_enabled = req.enabled
        settings.update_ai_settings(AISettingsUpdate(pit_radio_enabled=req.enabled))
        return {"radio_enabled": receiver.radio_enabled}

    @router.get("/settings/gt7-udp")
    def get_gt7_udp_settings(request: Request) -> dict:
        auth.require_driver(request)
        if gt7_udp is not None:
            return gt7_udp.get_status_dict()
        cfg = settings.get_gt7_udp_settings()
        return {
            **cfg.model_dump(),
            "listening": False,
            "connected": False,
            "packets_per_sec": 0.0,
            "forwarded_per_sec": 0.0,
            "total_packets": 0,
            "total_forwarded": 0,
            "last_packet_size": 0,
            "last_sender_ip": "",
            "car_on_track": False,
            "is_paused": False,
            "is_loading": False,
            "error": "",
        }

    @router.put("/settings/gt7-udp")
    async def update_gt7_udp_settings(req: GT7UDPSettingsUpdate, request: Request) -> dict:
        auth.require_driver(request)
        updated = settings.update_gt7_udp_settings(req)
        if gt7_udp is not None:
            await gt7_udp.reconfigure(updated)
            return gt7_udp.get_status_dict()
        return {
            **updated.model_dump(),
            "listening": False,
            "connected": False,
            "packets_per_sec": 0.0,
            "forwarded_per_sec": 0.0,
            "total_packets": 0,
            "total_forwarded": 0,
            "last_packet_size": 0,
            "last_sender_ip": "",
            "car_on_track": False,
            "is_paused": False,
            "is_loading": False,
            "error": "",
        }

    @router.get("/settings/ai", response_model=AISettingsPublic)
    def get_ai_settings(request: Request) -> AISettingsPublic:
        auth.require_driver(request)
        return settings.get_public_ai_settings()

    @router.put("/settings/ai", response_model=AISettingsPublic)
    async def update_ai_settings(req: AISettingsUpdate, request: Request) -> AISettingsPublic:
        auth.require_driver(request)
        try:
            updated = settings.update_ai_settings(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        receiver.radio_enabled = updated.pit_radio_enabled
        if updated.tts_provider == "local_piper" and radio.piper.is_available():
            voice = resolve_voice_name(
                "local_piper", updated.tts_voice_gender, updated.tts_voice_name, lang=updated.language
            )
            if not radio.piper.is_downloaded(voice):
                asyncio.create_task(asyncio.to_thread(radio.piper.ensure_downloaded, voice))
        return settings.get_public_ai_settings()

    @router.get("/radio/local-tts/status")
    def get_local_tts_status(request: Request, lang: Optional[str] = None) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request, lang)
        return radio.get_local_tts_status(lang=eff_lang)

    @router.post("/radio/local-tts/download")
    async def trigger_local_tts_download(request: Request, lang: Optional[str] = None) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request, lang)
        ok = await asyncio.to_thread(radio.ensure_active_local_voice_downloaded, eff_lang)
        st_local = radio.get_local_tts_status(lang=eff_lang)
        st_local["ok"] = ok
        return st_local

    @router.post("/settings/test-llm")
    def test_llm_connection(request: Request) -> dict:
        auth.require_driver(request)
        return coach.test_connection(lang=_resolve_req_lang(request))

    @router.post("/settings/test-radio")
    def test_pit_radio(req: RadioTestRequest, request: Request) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request, req.lang)
        is_de = eff_lang == "de"
        st = settings.get_ai_settings()
        voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=eff_lang)
        sample = req.sample_text.strip()
        if not sample:
            sample = (
                "Boxenfunk Check. Runde sechs war acht Zehntel langsamer. "
                "Fokus nur auf La Source und Bruxelles: zwölf Meter später bremsen und ohne Rollen in den Scheitel. Ende."
                if is_de
                else "Radio check. Lap six was eight tenths off reference. "
                "Focus only on La Source and Bruxelles: brake twelve meters later and eliminate coasting into the apex. Copy."
            )
        stem = f"radio_test_{eff_lang}_{int(time.time())}"
        wav_path = radio.synthesize_radio_wav(sample, filename_stem=stem, lang=eff_lang)
        if not wav_path:
            return {
                "ok": False,
                "audio_url": None,
                "voice_name": voice,
                "preset": st.radio_effect_preset,
                "backend_used": "",
                "message": (
                    "TTS-Synthese fehlgeschlagen. Prüfe TTS-Provider, Stimme oder API-Key."
                    if is_de
                    else "TTS synthesis failed. Check TTS provider, voice, or API key."
                ),
            }
        if req.play_locally:
            radio.play_wav_locally(wav_path)
        backend_used = radio.last_tts_backend or st.tts_provider
        backend_tag = (
            "Lokal Piper"
            if backend_used == "local_piper"
            else (
                "Lokal Piper (Fallback)"
                if backend_used == "local_piper_fallback"
                else ("Windows SAPI (Fallback)" if backend_used == "windows_fallback" else backend_used)
            )
        )
        return {
            "ok": True,
            "audio_url": f"/api/audio/{wav_path.name}",
            "voice_name": voice,
            "preset": st.radio_effect_preset,
            "backend_used": backend_used,
            "message": (
                f"Boxenfunk-Test erfolgreich ({backend_tag} • {voice} • Preset: {st.radio_effect_preset})."
                if is_de
                else f"Pit radio test succeeded ({backend_tag} • {voice} • Preset: {st.radio_effect_preset})."
            ),
        }

    @router.post("/settings/gemini-key")
    def update_gemini_key(req: ApiKeyUpdateRequest, request: Request) -> dict:
        auth.require_driver(request)
        if "\n" in req.gemini_api_key or "\r" in req.gemini_api_key:
            raise HTTPException(status_code=400, detail="Ungültiger API-Key (Zeilenumbrüche nicht erlaubt).")
        key = req.gemini_api_key.strip()
        if not key:
            raise HTTPException(status_code=400, detail="API-Key darf nicht leer sein.")
        settings.update_ai_settings(AISettingsUpdate(ai_api_key=key))

        # Keep .env synced as well
        env_path = PROJECT_ROOT / ".env"
        lines: list[str] = []
        if env_path.exists():
            lines = env_path.read_text(encoding="utf-8").splitlines()
        updated = False
        for i, line in enumerate(lines):
            if line.startswith("GEMINI_API_KEY="):
                lines[i] = f"GEMINI_API_KEY={key}"
                updated = True
                break
        if not updated:
            lines.append(f"GEMINI_API_KEY={key}")
        env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        chmod_private(env_path)
        return {"gemini_configured": True}

    @router.get("/sessions/drivers")
    def list_session_drivers(request: Request) -> dict:
        auth.require_read_access(request)
        drivers, has_unassigned = db.list_session_drivers()
        return {"drivers": drivers, "has_unassigned": has_unassigned}

    @router.get("/sessions/filters")
    def list_session_filters(
        request: Request,
        game: Optional[str] = Query(default=None),
    ) -> dict:
        auth.require_read_access(request)
        return db.list_session_filter_options(game=game)

    @router.get("/sessions", response_model=list[SessionSummary])
    def list_sessions(
        request: Request,
        game: Optional[str] = Query(default=None),
        driver: Optional[str] = Query(default=None),
        track_id: Optional[str] = Query(default=None),
        car_id: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        include_imported: bool = Query(default=False),
    ) -> list[SessionSummary]:
        auth.require_read_access(request)
        return db.list_sessions(
            game=game,
            driver=driver,
            track_id=track_id,
            car_id=car_id,
            date_from=date_from,
            date_to=date_to,
            include_imported=include_imported,
        )

    @router.post("/sessions/demo", response_model=SessionSummary)
    def generate_demo_session(request: Request) -> SessionSummary:
        auth.require_driver(request)
        driver_label = auth.get_active_driver() or auth.get_authenticated_username(request)
        sid = create_demo_session(db, driver_label=driver_label)
        session = db.get_session(sid)
        assert session is not None
        return session

    @router.patch("/sessions/{session_id}/driver", response_model=SessionSummary)
    def update_session_driver(
        session_id: int,
        req: SessionDriverUpdateRequest,
        request: Request,
    ) -> SessionSummary:
        auth.require_driver(request)
        updated = db.update_session_driver(session_id, req.driver_label)
        if not updated:
            raise HTTPException(status_code=404, detail="Session nicht gefunden.")
        return updated

    @router.delete("/sessions/{session_id}")
    def delete_session(session_id: int, request: Request) -> dict:
        auth.require_driver(request)
        parquet_paths = db.delete_session(session_id)
        for p_str in parquet_paths:
            try:
                p = resolve_lap_trace_path(p_str)
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        return {"deleted": session_id}

    @router.get("/reference-laps")
    def list_reference_laps(request: Request) -> list[dict]:
        auth.require_read_access(request)
        return db.list_imported_reference_laps()

    @router.post("/laps/{lap_id}/promote-reference")
    def promote_lap_to_reference(
        lap_id: int,
        req: PromoteReferenceRequest,
        request: Request,
    ) -> dict:
        """Beams an own lap (e.g. PB) into the dedicated Reference Library with custom label & tyre/setup notes."""
        auth.require_driver(request)
        lap_row = db.get_lap_row(lap_id)
        if not lap_row:
            raise HTTPException(status_code=404, detail="Runde nicht gefunden.")
        src_session = db.get_session(lap_row["session_id"])
        if not src_session:
            raise HTTPException(status_code=404, detail="Session nicht gefunden.")

        df = load_lap_trace(lap_row["parquet_path"])
        label = (
            req.driver_label.strip()
            or f"{src_session.driver_label or 'PB'} ({src_session.track_name})"
        )
        sid = db.create_session(
            game=src_session.game,
            track_id=src_session.track_id,
            track_name=src_session.track_name,
            track_length_m=src_session.track_length_m,
            car_id=src_session.car_id,
            car_model=src_session.car_model,
            car_class=src_session.car_class,
            session_type="Imported Reference",
            is_demo=False,
            is_imported=True,
            driver_label=label,
            reference_notes=req.reference_notes.strip(),
        )
        parquet_path = save_lap_trace(sid, int(lap_row["lap_number"]), df)
        new_lap_id = db.insert_lap(
            session_id=sid,
            lap_number=int(lap_row["lap_number"]),
            lap_time_s=float(lap_row["lap_time_s"]),
            s1_s=lap_row.get("s1_s"),
            s2_s=lap_row.get("s2_s"),
            s3_s=lap_row.get("s3_s"),
            sectors_source=str(lap_row.get("sectors_source") or ""),
            is_valid=True,
            is_outlap=False,
            is_inlap=False,
            max_speed_kmh=float(lap_row.get("max_speed_kmh") or 0.0),
            avg_tyre_temp_c=float(lap_row.get("avg_tyre_temp_c") or 0.0),
            max_tyre_temp_c=float(lap_row.get("max_tyre_temp_c") or 0.0),
            fuel_used=float(lap_row.get("fuel_used") or 0.0),
            parquet_path=str(parquet_path),
            created_at=str(lap_row.get("created_at") or src_session.started_at or ""),
        )
        return {
            "session_id": sid,
            "lap_id": new_lap_id,
            "driver_label": label,
            "reference_notes": req.reference_notes.strip(),
            "track_name": src_session.track_name,
            "car_model": src_session.car_model,
            "lap_time_s": float(lap_row["lap_time_s"]),
        }

    @router.patch("/reference-laps/{session_id}")
    def update_reference_lap(
        session_id: int,
        req: UpdateReferenceRequest,
        request: Request,
    ) -> dict:
        auth.require_driver(request)
        updated = db.update_reference_metadata(
            session_id,
            driver_label=req.driver_label,
            reference_notes=req.reference_notes,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Referenz nicht gefunden.")
        return updated

    @router.delete("/reference-laps/{session_id}")
    def delete_reference_lap(session_id: int, request: Request) -> dict:
        auth.require_driver(request)
        s = db.get_session(session_id)
        if not s or not s.is_imported:
            raise HTTPException(status_code=404, detail="Referenz nicht gefunden.")
        parquet_paths = db.delete_session(session_id)
        for p_str in parquet_paths:
            try:
                p = resolve_lap_trace_path(p_str)
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        return {"deleted": session_id}

    @router.get("/laps/{lap_id}/export")
    def export_lap(lap_id: int, request: Request, driver_label: str = Query(default="")) -> JSONResponse:
        auth.require_read_access(request)
        lap_row = db.get_lap_row(lap_id)
        if not lap_row:
            raise HTTPException(status_code=404, detail="Runde nicht gefunden.")
        session = db.get_session(lap_row["session_id"])
        if not session:
            raise HTTPException(status_code=404, detail="Session nicht gefunden.")

        df = load_lap_trace(lap_row["parquet_path"])
        trace_dict: dict[str, list] = {}
        for col in df.columns:
            if col in ("gear_num", "abs_active", "tc_active"):
                trace_dict[col] = [int(v) for v in df[col].tolist()]
            else:
                trace_dict[col] = [round(float(v), 4) for v in df[col].tolist()]

        payload = {
            "format_version": 2,
            "recorded_at": str(lap_row.get("created_at") or session.started_at or ""),
            "driver_label": driver_label.strip() or session.driver_label or "Geteilte Runde",
            "reference_notes": session.reference_notes or "",
            "game": session.game,
            "track_id": session.track_id,
            "track_name": session.track_name,
            "track_length_m": session.track_length_m,
            "car_id": session.car_id,
            "car_model": session.car_model,
            "car_class": session.car_class,
            "lap_number": int(lap_row["lap_number"]),
            "lap_time_s": float(lap_row["lap_time_s"]),
            "s1_s": lap_row["s1_s"],
            "s2_s": lap_row["s2_s"],
            "s3_s": lap_row["s3_s"],
            "max_speed_kmh": float(lap_row["max_speed_kmh"]),
            "avg_tyre_temp_c": float(lap_row["avg_tyre_temp_c"]),
            "max_tyre_temp_c": float(lap_row["max_tyre_temp_c"]),
            "trace": trace_dict,
        }
        payload["data_hash"] = compute_lap_data_hash(payload)

        safe_track = re.sub(r"[^A-Za-z0-9_-]+", "_", session.track_name or session.track_id or "track").strip("_")
        mins = int(lap_row["lap_time_s"] // 60)
        secs = lap_row["lap_time_s"] - mins * 60
        fname = f"{safe_track}_{mins}m{secs:06.3f}s.coachlap.json"
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @router.post("/laps/import")
    def import_lap(payload: LapImportPayload, request: Request) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        required_cols = ("dist_m", "lap_time_s", "speed_kmh", "throttle", "brake")
        for col in required_cols:
            if col not in payload.trace or len(payload.trace[col]) < 20:
                raise HTTPException(status_code=400, detail=f"Ungültige Lap-Datei: Spalte '{col}' fehlt oder zu kurz.")

        try:
            verify_lap_import_integrity(payload.model_dump(), lang=eff_lang)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        n = len(payload.trace["dist_m"])
        df_data: dict[str, list] = {}
        default_cols = {
            "clutch": 0.0,
            "gear_num": 3,
            "rpms": 6000.0,
            "steer_deg": 0.0,
            "accel_surge_g": 0.0,
            "accel_sway_g": 0.0,
            "abs_active": 0,
            "tc_active": 0,
            "pos_x": 0.0,
            "pos_y": 0.0,
            "pos_z": 0.0,
            "tyre_temp_fl": 0.0,
            "tyre_temp_fr": 0.0,
            "tyre_temp_rl": 0.0,
            "tyre_temp_rr": 0.0,
            "brake_temp_fl": 0.0,
            "brake_temp_fr": 0.0,
            "brake_temp_rl": 0.0,
            "brake_temp_rr": 0.0,
        }
        for col in list(required_cols) + list(default_cols.keys()):
            if col in payload.trace and len(payload.trace[col]) == n:
                df_data[col] = payload.trace[col]
            else:
                df_data[col] = [default_cols.get(col, 0.0)] * n

        df = pd.DataFrame(df_data)
        track_len = payload.track_length_m or float(df["dist_m"].iloc[-1])

        from app.analysis.gt7_catalog import is_gt7_game
        from app.analysis.sector_incident_analyzer import resolve_lap_sectors

        s1_s, s2_s, s3_s, sec_src = resolve_lap_sectors(
            df,
            round(payload.lap_time_s, 4),
            payload.s1_s,
            payload.s2_s,
            payload.s3_s,
            track_id=payload.track_id or payload.track_name or "",
            track_name=payload.track_name or payload.track_id or "",
            force_trace=is_gt7_game(payload.game),
        )

        sid = db.create_session(
            game=payload.game,
            track_id=payload.track_id or payload.track_name or "imported_track",
            track_name=payload.track_name or payload.track_id or "Importierte Strecke",
            track_length_m=track_len,
            car_id=payload.car_id or payload.car_model or "imported_car",
            car_model=payload.car_model or payload.car_id or "Importiertes Auto",
            car_class=payload.car_class,
            session_type="Imported Reference",
            is_demo=False,
            is_imported=True,
            driver_label=payload.driver_label.strip() or "Referenz",
            reference_notes=payload.reference_notes.strip(),
        )
        parquet_path = save_lap_trace(sid, payload.lap_number, df)
        lap_id = db.insert_lap(
            session_id=sid,
            lap_number=payload.lap_number,
            lap_time_s=round(payload.lap_time_s, 4),
            s1_s=s1_s,
            s2_s=s2_s,
            s3_s=s3_s,
            sectors_source=sec_src,
            is_valid=True,
            is_outlap=False,
            is_inlap=False,
            max_speed_kmh=payload.max_speed_kmh or round(float(df["speed_kmh"].max()), 1),
            avg_tyre_temp_c=payload.avg_tyre_temp_c,
            max_tyre_temp_c=payload.max_tyre_temp_c,
            fuel_used=0.0,
            parquet_path=str(parquet_path),
            created_at=payload.recorded_at.strip() or None,
        )
        return {
            "session_id": sid,
            "lap_id": lap_id,
            "driver_label": payload.driver_label,
            "lap_time_s": payload.lap_time_s,
            "track_name": payload.track_name,
        }

    @router.websocket("/ws/live")
    async def websocket_live(ws: WebSocket) -> None:
        if not auth.can_access_websocket(ws.query_params.get("token", "")):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            while True:
                snap = receiver.get_live_telemetry_snapshot()
                await ws.send_text(json.dumps(snap))
                # 10 Hz while driving live, 4 Hz in standby so instant wheel commands arrive fast
                await asyncio.sleep(0.1 if snap["simhub_connected"] else 0.25)
        except WebSocketDisconnect:
            return
        except Exception:
            return

    @router.get("/sessions/{session_id}/laps", response_model=list[LapSummary])
    def list_session_laps(session_id: int, request: Request) -> list[LapSummary]:
        auth.require_read_access(request)
        return db.list_laps(session_id)

    @router.get("/laps/{lap_id}/compare", response_model=LapComparisonResponse)
    def compare_lap(
        lap_id: int,
        request: Request,
        reference_lap_id: Optional[int] = Query(default=None),
        reference_mode: str = Query(default="session_best"),
        lang: Optional[str] = Query(default=None),
    ) -> LapComparisonResponse:
        auth.require_read_access(request)
        return _resolve_comparison(lap_id, reference_lap_id, reference_mode, lang=_resolve_req_lang(request, lang))

    @router.post("/laps/{lap_id}/debrief", response_model=CoachDebriefResponse)
    def generate_debrief(lap_id: int, req: DebriefRequest, request: Request) -> CoachDebriefResponse:
        role = auth.require_read_access(request)
        eff_lang = _resolve_req_lang(request)
        comp = _resolve_comparison(lap_id, req.reference_lap_id, req.reference_mode, lang=eff_lang)
        ref_id = comp.reference_lap.id

        st = settings.get_ai_settings()
        voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=eff_lang)
        audio_stem = f"lap_{lap_id}_ref_{ref_id}_{eff_lang}_{voice}_{st.radio_effect_preset}_{int(st.radio_beep_enabled)}"

        cached = db.get_debrief(lap_id, ref_id)
        # Spectators can read cached debriefs/audio, but cannot force new paid Gemini/TTS generations
        if role != "driver":
            if cached:
                cached_audio = cached.get("audio_path")
                audio_url = f"/api/audio/{Path(cached_audio).name}" if cached_audio and Path(cached_audio).exists() else None
                return CoachDebriefResponse(
                    lap_id=lap_id,
                    reference_lap_id=ref_id,
                    headline=cached["headline"],
                    radio_script=cached["radio_script"],
                    detailed_markdown=cached["detailed_markdown"],
                    focus_corners=cached["focus_corners"],
                    model_used=cached["model_used"],
                    audio_url=audio_url,
                    generated_at=cached["created_at"],
                )
            from app.coach.gemini_coach import _deterministic_fallback
            fb = _deterministic_fallback(comp, eff_lang)
            return CoachDebriefResponse(
                lap_id=lap_id,
                reference_lap_id=ref_id,
                headline=fb["headline"],
                radio_script=fb["radio_script"],
                detailed_markdown=fb["detailed_markdown"],
                focus_corners=fb["focus_corners"],
                model_used="spectator-read-only",
                audio_url=None,
                generated_at="",
            )
        if not req.force_refresh and cached:
            # If user clicked "Anhören" and voice/preset changed, synthesize fresh audio using cached script!
            cached_audio = cached.get("audio_path")
            needs_new_audio = req.generate_audio and (
                not cached_audio or Path(cached_audio).stem != audio_stem or not Path(cached_audio).exists()
            )
            if not needs_new_audio:
                audio_url = f"/api/audio/{Path(cached_audio).name}" if cached_audio and Path(cached_audio).exists() else None
                if req.play_locally and cached_audio and Path(cached_audio).exists():
                    radio.play_wav_locally(Path(cached_audio))
                return CoachDebriefResponse(
                    lap_id=lap_id,
                    reference_lap_id=ref_id,
                    headline=cached["headline"],
                    radio_script=cached["radio_script"],
                    detailed_markdown=cached["detailed_markdown"],
                    focus_corners=cached["focus_corners"],
                    model_used=cached["model_used"],
                    audio_url=audio_url,
                    generated_at=cached["created_at"],
                )
            elif cached["radio_script"]:
                wav_path = radio.synthesize_radio_wav(cached["radio_script"], filename_stem=audio_stem, lang=eff_lang)
                if wav_path:
                    if req.play_locally:
                        radio.play_wav_locally(wav_path)
                    db.save_debrief(
                        lap_id=lap_id,
                        reference_lap_id=ref_id,
                        headline=cached["headline"],
                        radio_script=cached["radio_script"],
                        detailed_markdown=cached["detailed_markdown"],
                        focus_corners=cached["focus_corners"],
                        model_used=cached["model_used"],
                        audio_path=str(wav_path),
                    )
                    return CoachDebriefResponse(
                        lap_id=lap_id,
                        reference_lap_id=ref_id,
                        headline=cached["headline"],
                        radio_script=cached["radio_script"],
                        detailed_markdown=cached["detailed_markdown"],
                        focus_corners=cached["focus_corners"],
                        model_used=cached["model_used"],
                        audio_url=f"/api/audio/{wav_path.name}",
                        generated_at=cached["created_at"],
                    )

        result = coach.generate_lap_debrief(comp, lang=eff_lang)
        audio_path_str: Optional[str] = None
        if req.generate_audio and result["radio_script"]:
            wav_path = radio.synthesize_radio_wav(result["radio_script"], filename_stem=audio_stem, lang=eff_lang)
            if wav_path:
                audio_path_str = str(wav_path)
                if req.play_locally:
                    radio.play_wav_locally(wav_path)

        db.save_debrief(
            lap_id=lap_id,
            reference_lap_id=ref_id,
            headline=result["headline"],
            radio_script=result["radio_script"],
            detailed_markdown=result["detailed_markdown"],
            focus_corners=result["focus_corners"],
            model_used=result["model_used"],
            audio_path=audio_path_str,
        )
        saved = db.get_debrief(lap_id, ref_id)
        assert saved is not None
        audio_url = f"/api/audio/{Path(saved['audio_path']).name}" if saved.get("audio_path") else None

        return CoachDebriefResponse(
            lap_id=lap_id,
            reference_lap_id=ref_id,
            headline=saved["headline"],
            radio_script=saved["radio_script"],
            detailed_markdown=saved["detailed_markdown"],
            focus_corners=saved["focus_corners"],
            model_used=saved["model_used"],
            audio_url=audio_url,
            generated_at=saved["created_at"],
        )

    @router.post("/coach/chat", response_model=ChatResponse)
    def coach_chat(req: ChatRequest, request: Request) -> ChatResponse:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        comp = _resolve_comparison(req.lap_id, req.reference_lap_id, lang=eff_lang)
        answer, model_used = coach.answer_question(comp, req.question, req.history, lang=eff_lang)
        return ChatResponse(answer=answer, model_used=model_used)

    @router.get("/audio/{filename}")
    def get_audio_file(filename: str, request: Request) -> FileResponse:
        auth.require_read_access(request)
        safe_name = Path(filename).name
        target = settings.audio_dir / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="Audiodatei nicht gefunden.")
        return FileResponse(str(target), media_type="audio/wav", filename=safe_name)

    @router.get("/cars/garage")
    def get_car_garage(request: Request) -> dict[str, str]:
        auth.require_read_access(request)
        return garage.list_garage_urls()

    @router.post("/cars/generate")
    def generate_car_image(req: CarImageRequest, request: Request) -> dict:
        auth.require_driver(request)
        return garage.generate_car_image(
            car_model=req.car_model,
            car_id=req.car_id,
            car_class=req.car_class,
            force=req.force,
        )

    @router.get("/cars/image/{slug}")
    def get_car_image(slug: str, request: Request) -> FileResponse:
        auth.require_read_access(request)
        path = garage.get_cached_image_path(slug)
        if not path:
            raise HTTPException(status_code=404, detail="Fahrzeugbild nicht im Cache.")
        media = "image/jpeg" if path.suffix.lower() == ".jpg" else "image/webp" if path.suffix.lower() == ".webp" else "image/png"
        return FileResponse(str(path), media_type=media)

    @router.delete("/cars/image/{slug}")
    def delete_car_image(slug: str, request: Request) -> dict:
        auth.require_driver(request)
        return {"deleted": garage.delete_cached_image(slug), "slug": slug}

    @router.get("/race/state", response_model=RaceStrategyState)
    def get_race_state(request: Request) -> RaceStrategyState:
        auth.require_read_access(request)
        return race.get_state(lang=_resolve_req_lang(request))

    @router.get("/race/tracks")
    def list_race_tracks(request: Request) -> dict:
        auth.require_read_access(request)
        # Recently driven GT7 tracks from SQLite (most recent first, deduplicated)
        recent: list[dict] = []
        seen_recent: set[str] = set()
        for s in db.list_sessions(game="GranTurismo7")[:40]:
            name = (s.track_name or "").strip()
            if not name or name.upper().startswith(("GT7_NATIVE", "DT__")):
                continue
            k = name.lower()
            if k in seen_recent:
                continue
            seen_recent.add(k)
            recent.append(
                {
                    "track_id": s.track_id,
                    "track_name": name,
                    "length_m": round(float(s.track_length_m or 0.0), 0),
                }
            )
            if len(recent) >= 6:
                break
        return {
            "recent": recent,
            "gt7_catalog": list_gt7_tracks(),
        }

    @router.put("/race/config", response_model=RaceStrategyState)
    async def update_race_config(req: RaceConfigUpdate, request: Request) -> RaceStrategyState:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        updates = req.model_dump(exclude_none=True)
        race.update_config(req)
        st = race.get_state(lang=eff_lang)

        # Immediately recompute Plan A/B/C (silently, no TTS spam) whenever strategy-affecting options change
        strategy_fields = {
            "mandatory_pit_stops",
            "mandatory_tyre_change",
            "pit_stops_completed",
            "distance_override_mode",
            "distance_override_value",
            "pit_stop_loss_s",
            "safety_margin_laps",
            "weather_override",
            "tyre_compound_override",
            "allowed_tyre_compounds",
            "preflight_track_name",
            "preflight_track_length_m",
        }
        has_live_or_demo_data = (
            st.active_mode == "race"
            or st.fuel_l > 0.0
            or st.simhub_connected
            or st.is_simulated_demo
            or st.latest_tactical_plan is not None
        )
        if ((updates.keys() & strategy_fields) or updates.get("mode") == "race") and has_live_or_demo_data:
            try:
                plan = await asyncio.to_thread(
                    tactical_advisor.generate_tactical_plans,
                    st,
                    "",
                    eff_lang,
                )
                reason = (
                    "Strategie-Option geändert — Plan A/B/C neu berechnet"
                    if eff_lang == "de"
                    else "Strategy option updated — Plan A/B/C recalculated"
                )
                race.set_tactical_plan(plan.model_dump(), trigger_reason=reason)
                st = race.get_state(lang=eff_lang)

                # Non-blocking AI sanity check in background if Pre-Race Briefing + AI key + known track!
                if (
                    plan.model_used == "pre-race-briefing"
                    and settings.has_valid_ai_key()
                    and (st.track_name or st.config.preflight_track_name)
                ):
                    race.set_tactical_sanity_checking(True)
                    st = race.get_state(lang=eff_lang)
                    st_snapshot = st

                    async def _bg_pre_race_ai_check() -> None:
                        try:
                            ai_plan = await asyncio.to_thread(
                                tactical_advisor.run_pre_race_ai_sanity_check,
                                st_snapshot,
                                eff_lang,
                            )
                            if ai_plan and ai_plan.model_used != "pre-race-briefing":
                                if ai_plan.recommended_start_tyre:
                                    # Never overwrite an explicit wet start (inter/wet) with a dry slick,
                                    # and never apply a compound that is locked in the Preflight rules!
                                    was_wet_start = st_snapshot.effective_tyre_compound in ("inter", "wet")
                                    allowed_list = st_snapshot.config.allowed_tyre_compounds or [
                                        "hard",
                                        "medium",
                                        "soft",
                                        "inter",
                                        "wet",
                                    ]
                                    if (
                                        ai_plan.recommended_start_tyre in allowed_list
                                        and (not was_wet_start or ai_plan.recommended_start_tyre in ("inter", "wet"))
                                    ):
                                        race.apply_pre_race_ai_start_tyre(ai_plan.recommended_start_tyre)
                                ai_reason = (
                                    f"KI Pre-Race Sanity-Check ({st_snapshot.track_name or st_snapshot.config.preflight_track_name})"
                                    if eff_lang == "de"
                                    else f"AI Pre-Race Sanity Check ({st_snapshot.track_name or st_snapshot.config.preflight_track_name})"
                                )
                                race.set_tactical_plan(ai_plan.model_dump(), trigger_reason=ai_reason)
                        except Exception as exc:
                            logger.warning("Pre-Race AI sanity check failed: %s", exc)
                        finally:
                            race.set_tactical_sanity_checking(False)

                    asyncio.create_task(_bg_pre_race_ai_check())
            except Exception as exc:
                logger.warning("Immediate tactical plan recalculation failed: %s", exc)
        return st

    @router.post("/race/pit-confirm")
    def set_pit_confirm(req: PitConfirmRequest, request: Request) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        alert = race.set_pit_confirmed(req.confirmed, lang=eff_lang)
        audio_url: Optional[str] = None
        if req.generate_audio and alert.radio_script:
            wav_path = radio.synthesize_radio_wav(
                alert.radio_script,
                filename_stem=f"pit_confirm_{eff_lang}_{int(req.confirmed)}_{int(time.time())}",
                lang=eff_lang,
            )
            if wav_path:
                audio_url = f"/api/audio/{wav_path.name}"
        return {
            "alert": alert.model_dump(),
            "audio_url": audio_url,
            "state": race.get_state(lang=eff_lang).model_dump(),
        }

    @router.post("/race/simulate")
    def simulate_race_scenario(req: RaceSimulateRequest, request: Request) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        alert = race.simulate_demo_scenario(req.scenario, lang=eff_lang)
        audio_url: Optional[str] = None
        if req.generate_audio and alert.radio_script:
            wav_path = radio.synthesize_radio_wav(
                alert.radio_script,
                filename_stem=f"race_demo_{eff_lang}_{req.scenario}_{int(time.time())}",
                lang=eff_lang,
            )
            if wav_path:
                audio_url = f"/api/audio/{wav_path.name}"
        return {
            "alert": alert.model_dump(),
            "audio_url": audio_url,
            "state": race.get_state(lang=eff_lang).model_dump(),
        }

    @router.post("/race/tactics", response_model=TacticalPlanResponse)
    def generate_tactical_plans(req: TacticalPlanRequest, request: Request) -> TacticalPlanResponse:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        st = race.get_state(lang=eff_lang)
        plan = tactical_advisor.generate_tactical_plans(st, focus_note=req.focus_note, lang=eff_lang)
        if req.generate_audio and plan.radio_summary:
            wav_path = radio.synthesize_radio_wav(
                plan.radio_summary,
                filename_stem=f"tactics_{eff_lang}_{int(time.time())}",
                lang=eff_lang,
            )
            if wav_path:
                plan.audio_url = f"/api/audio/{wav_path.name}"
        race.set_tactical_plan(
            plan.model_dump(),
            trigger_reason=req.focus_note.strip() or ("Manuell / Co-Pilot abgefragt" if eff_lang == "de" else "Manual / Co-Pilot request"),
        )
        return plan

    @router.post("/race/tactics/select")
    def select_tactical_plan(req: SelectTacticalPlanRequest, request: Request) -> dict:
        auth.require_driver(request)
        eff_lang = _resolve_req_lang(request)
        alert = race.select_tactical_plan(req.plan_code, req.plan_title, lang=eff_lang)
        audio_url: Optional[str] = None
        if req.generate_audio and alert.radio_script and receiver.radio_enabled:
            wav_path = radio.synthesize_radio_wav(
                alert.radio_script,
                filename_stem=f"plan_select_{eff_lang}_{int(time.time())}",
                lang=eff_lang,
            )
            if wav_path:
                audio_url = f"/api/audio/{wav_path.name}"
        return {
            "alert": alert.model_dump(),
            "audio_url": audio_url,
            "state": race.get_state(lang=eff_lang).model_dump(),
        }

    @router.get("/diagnostics/bundle")
    def download_diagnostic_bundle(
        request: Request,
        session_id: Optional[int] = Query(default=None),
        include_traces: bool = Query(default=True),
    ) -> Response:
        auth.require_driver(request)
        from app.diagnostics import build_diagnostic_bundle_zip

        eff_lang = _resolve_req_lang(request)
        zip_bytes, filename = build_diagnostic_bundle_zip(
            db=db,
            receiver=receiver,
            race=race,
            auth=auth,
            gt7_udp=gt7_udp,
            session_id=session_id,
            include_traces=include_traces,
            lang=eff_lang,
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @router.websocket("/ws/race")
    async def websocket_race(ws: WebSocket) -> None:
        if not auth.can_access_websocket(ws.query_params.get("token", "")):
            await ws.close(code=1008)
            return
        ws_lang = ws.query_params.get("lang") or None
        await ws.accept()
        try:
            while True:
                st = race.get_state(lang=ws_lang)
                await ws.send_text(st.model_dump_json())
                await asyncio.sleep(0.25 if st.simhub_connected else 1.0)
        except WebSocketDisconnect:
            return
        except Exception:
            return

    return router
