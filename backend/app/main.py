from __future__ import annotations

import asyncio
import logging
import os
from logging.handlers import RotatingFileHandler
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analysis.delta_engine import analyze_lap_comparison
from app.api.routes import build_api_router
from app.auth import AuthManager
from app.coach.gemini_coach import GeminiCoachService
from app.coach.pit_radio import PitRadioService
from app.coach.radio_queue import PitRadioQueue, RadioQueueItem
from app.config import PROJECT_ROOT, settings
from app.diagnostics import install_diagnostic_log_handler
from app.ingest.demo_generator import seed_demo_session_if_empty
from app.ingest.gt7_udp_receiver import GT7NativeUDPReceiver
from app.ingest.lap_slicer import LapSlicer
from app.ingest.udp_receiver import TelemetryUDPReceiver
from app.race.strategy_engine import RaceAlert, RaceStrategyEngine
from app.race.tactical_advisor import TacticalAdvisorService
from app.storage.db import Database
from app.storage.parquet_store import load_lap_trace
from app.version import get_app_version

settings.data_dir.mkdir(parents=True, exist_ok=True)
_log_handlers: list[logging.Handler] = [
    RotatingFileHandler(
        settings.data_dir / "backend.log",
        mode="a",
        maxBytes=5 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
]
if hasattr(logging, "StreamHandler"):
    import sys
    if sys.stderr is not None:
        _log_handlers.append(logging.StreamHandler(sys.stderr))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=_log_handlers,
)
install_diagnostic_log_handler()
logger = logging.getLogger(__name__)


def create_app(start_udp: bool = True, seed_demo: bool = True) -> FastAPI:
    db = Database()
    auth = AuthManager()
    coach = GeminiCoachService()
    radio = PitRadioService()
    race_engine = RaceStrategyEngine()
    tactical_advisor = TacticalAdvisorService(coach)

    # Forward declarations so callbacks can update live status & SimHub overlay
    receiver_holder: list[TelemetryUDPReceiver] = []
    gt7_udp_holder: list[GT7NativeUDPReceiver] = []

    def _on_radio_item_dispatch(item: RadioQueueItem) -> None:
        receiver = receiver_holder[0] if receiver_holder else None
        if receiver:
            receiver.notify_radio_broadcast(
                item.script,
                item.audio_url,
                priority=item.priority,
                kind=item.kind,
            )
            receiver.send_simhub_feedback(
                tip=item.script,
                delta=item.delta or item.kind,
                audio_url=item.audio_url,
                audio_seq=receiver.last_radio_seq if item.audio_url else None,
            )

    def _play_local_audio_if_needed(wav_path: Path) -> bool:
        if not settings.local_server_audio:
            return False
        receiver = receiver_holder[0] if receiver_holder else None
        # Avoid double audio when the SimHub C# plugin plays radio WAVs directly on Windows!
        if receiver and receiver.is_plugin_handling_audio():
            return False
        return radio.play_wav_locally(wav_path, blocking=True)

    radio_queue = PitRadioQueue(
        on_dispatch=_on_radio_item_dispatch,
        play_fn=_play_local_audio_if_needed,
        stop_fn=radio.stop_local_playback,
    )

    async def _run_auto_tactical_update(reason: str, force_speak: bool, radio_muted_by_wheel: bool) -> None:
        receiver = receiver_holder[0] if receiver_holder else None

        def _compute_and_optionally_speak() -> None:
            import time as _time

            st = race_engine.get_state()
            plan = tactical_advisor.generate_tactical_plans(st, focus_note=reason)
            plan_changed = race_engine.set_tactical_plan(plan.model_dump(), trigger_reason=reason)

            should_speak = force_speak or plan_changed
            if not should_speak or not plan.radio_summary:
                return
            if receiver and (not receiver.radio_enabled or radio_muted_by_wheel):
                return

            wav_path = radio.synthesize_radio_wav(
                plan.radio_summary,
                filename_stem=f"auto_tactics_{int(_time.time())}",
            )
            audio_url = f"/api/audio/{Path(wav_path).name}" if wav_path else None
            if wav_path:
                plan.audio_url = audio_url
                race_engine.set_tactical_plan(plan.model_dump(), trigger_reason=reason)
            radio_queue.enqueue(
                kind="TACTICAL_PLAN",
                script=plan.radio_summary,
                wav_path=wav_path,
                audio_url=audio_url,
                delta=plan.recommended_plan,
            )

        await asyncio.to_thread(_compute_and_optionally_speak)

    async def _broadcast_race_alert(alert: RaceAlert, radio_muted_by_wheel: bool) -> None:
        receiver = receiver_holder[0] if receiver_holder else None
        if receiver and (not receiver.radio_enabled or radio_muted_by_wheel):
            return

        def _speak() -> None:
            import time as _time
            from app.config import resolve_voice_name

            st = settings.get_ai_settings()
            lang = settings.get_language()
            voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=lang)

            # 0-ms local audio cache for fixed recurring flag, stay-out & wheel mute ack alerts (zero API latency & cost!)
            cacheable_flags = {
                "FLAG_YELLOW",
                "FLAG_FCY",
                "FLAG_WHITE",
                "STAY_OUT",
                "PIT_EXIT_REMINDER",
                "WHEEL_RADIO_MUTED",
                "WHEEL_RADIO_UNMUTED",
            }
            if alert.kind in cacheable_flags:
                stem = f"cached_{alert.kind.lower()}_{lang}_{voice}_{st.radio_effect_preset}_{int(st.radio_beep_enabled)}"
                cached_wav = settings.audio_dir / f"{stem}.wav"
                wav_path = cached_wav if cached_wav.exists() else radio.synthesize_radio_wav(alert.radio_script, filename_stem=stem, lang=lang)
            else:
                stem = f"race_{alert.kind.lower()}_{lang}_{int(_time.time())}_{int(_time.monotonic() * 1000) % 1000}"
                wav_path = radio.synthesize_radio_wav(alert.radio_script, filename_stem=stem, lang=lang)

            audio_url = f"/api/audio/{Path(wav_path).name}" if wav_path else None
            radio_queue.enqueue(
                kind=alert.kind,
                script=alert.radio_script,
                wav_path=wav_path,
                audio_url=audio_url,
                delta=alert.kind,
            )

        await asyncio.to_thread(_speak)

    async def on_lap_completed(session_id: int, lap_id: int, radio_muted_by_wheel: bool) -> None:
        """
        Post-lap pipeline:
        - In Race Mode: strictly strategy, fuel, pitstop, tyres, and gaps (NO driving-style tips).
        - In Practice / Quali Mode: top 1-2 driving-technique leverage corners.
        """
        receiver = receiver_holder[0] if receiver_holder else None
        lap_row = db.get_lap_row(lap_id)
        if lap_row and receiver:
            receiver.notify_lap_saved(session_id, lap_id, int(lap_row["lap_number"]))
        if lap_row:
            session_obj = db.get_session(session_id)
            if session_obj and not race_engine._historical_fuel_pace_samples:
                hist_samples = db.get_clean_fuel_pace_samples(
                    session_obj.game,
                    session_obj.track_id,
                    session_obj.car_id,
                )
                if hist_samples:
                    race_engine.seed_historical_fuel_samples(hist_samples)

            incident_tag = str(lap_row.get("incident_tag") or "")
            is_clean_lap = bool(
                lap_row.get("is_valid")
                and not lap_row.get("is_outlap")
                and not lap_row.get("is_inlap")
                and not incident_tag
            )
            race_alert = race_engine.on_lap_finished(
                lap_time_s=float(lap_row["lap_time_s"]),
                fuel_used_l=float(lap_row["fuel_used"]),
                s1_s=lap_row.get("s1_s"),
                s2_s=lap_row.get("s2_s"),
                s3_s=lap_row.get("s3_s"),
                incident_tag=incident_tag,
                is_clean=is_clean_lap,
            )
            if race_engine.is_race_mode_active():
                # Check hands-free post-lap tactical update (Lap 2, Pit Window, or every 5 laps)
                tactic_trig = race_engine.check_post_lap_tactical_trigger(int(lap_row["lap_number"]))
                if tactic_trig is not None:
                    reason, force_speak = tactic_trig
                    # Critical BOX_NOW always takes radio priority over general strategy chatter
                    if race_alert is not None and race_alert.kind == "BOX_NOW":
                        await _broadcast_race_alert(race_alert, radio_muted_by_wheel)
                        await _run_auto_tactical_update(reason, False, radio_muted_by_wheel)
                    else:
                        await _run_auto_tactical_update(reason, force_speak, radio_muted_by_wheel)
                elif race_alert is not None:
                    await _broadcast_race_alert(race_alert, radio_muted_by_wheel)
                return

        if not lap_row or not lap_row.get("is_valid"):
            return

        if receiver and (not receiver.radio_enabled or radio_muted_by_wheel):
            logger.info("Lap %s completed; pit radio muted/disabled.", lap_id)
            return

        ref_id = db.get_best_reference_lap_id(session_id, exclude_lap_id=lap_id, all_time=False)
        if ref_id is None:
            # Fallback 1: Compare against all-time best on same track & car (great on Lap 1 of a new stint!)
            ref_id = db.get_best_reference_lap_id(session_id, exclude_lap_id=lap_id, all_time=True)
        if ref_id is None:
            # Fallback 2: PB self-check on the very first lap ever on this combo
            ref_id = lap_id

        session = db.get_session(session_id)
        laps = db.list_laps(session_id)
        lap_map = {l.id: l for l in laps}
        ref_row = db.get_lap_row(ref_id)
        if not session or not lap_row or not ref_row or lap_id not in lap_map:
            return
        ref_summary = lap_map.get(ref_id)
        if ref_summary is None:
            ref_laps = db.list_laps(ref_row["session_id"])
            ref_summary = next((l for l in ref_laps if l.id == ref_id), lap_map[lap_id])

        def _run_analysis_and_radio() -> None:
            from app.config import resolve_voice_name

            st = settings.get_ai_settings()
            lang = settings.get_language()
            voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=lang)
            audio_stem = f"lap_{lap_id}_ref_{ref_id}_{lang}_{voice}_{st.radio_effect_preset}_{int(st.radio_beep_enabled)}"

            comp = analyze_lap_comparison(
                session=session,
                lap=lap_map[lap_id],
                reference_lap=ref_summary,
                lap_df=load_lap_trace(lap_row["parquet_path"]),
                ref_df=load_lap_trace(ref_row["parquet_path"]),
                max_focus_corners=st.pit_radio_max_focus_corners,
                session_laps=laps,
                lang=lang,
            )
            debrief = coach.generate_lap_debrief(comp, lang=lang)
            wav_path = radio.synthesize_radio_wav(
                debrief["radio_script"],
                filename_stem=audio_stem,
                lang=lang,
            )
            db.save_debrief(
                lap_id=lap_id,
                reference_lap_id=ref_id,
                headline=debrief["headline"],
                radio_script=debrief["radio_script"],
                detailed_markdown=debrief["detailed_markdown"],
                focus_corners=debrief["focus_corners"],
                model_used=debrief["model_used"],
                audio_path=str(wav_path) if wav_path else None,
            )

            audio_url = f"/api/audio/{Path(wav_path).name}" if wav_path else None
            if receiver:
                receiver.notify_debrief_ready(lap_id)
            radio_queue.enqueue(
                kind="COACH_DEBRIEF",
                script=debrief["radio_script"],
                wav_path=wav_path,
                audio_url=audio_url,
                delta=f"{comp.total_delta_s:+.2f}s",
            )

        await asyncio.to_thread(_run_analysis_and_radio)

    lap_slicer = LapSlicer(
        db=db,
        on_lap_completed=on_lap_completed,
        get_active_driver=auth.get_active_driver,
    )
    receiver = TelemetryUDPReceiver(
        lap_slicer=lap_slicer,
        race_engine=race_engine,
        on_urgent_race_alert=_broadcast_race_alert,
        on_live_tactical_trigger=_run_auto_tactical_update,
        get_active_driver=auth.get_active_driver,
        should_ignore_simhub_gt7=lambda: bool(gt7_udp_holder and gt7_udp_holder[0].is_enabled),
    )
    receiver_holder.append(receiver)
    def _on_gt7_native_frame(frame) -> None:
        # Respect active SimHub simulator choice: if SimHub is online on ACC/iRacing/LMU,
        # ignore background GT7 PS5 traffic so another person on PS5 never hijacks the PC session!
        if receiver.is_simhub_on_non_gt7_game():
            return
        receiver.inject_external_frame(frame)

    gt7_udp = GT7NativeUDPReceiver(on_frame=_on_gt7_native_frame)
    gt7_udp_holder.append(gt7_udp)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if seed_demo:
            demo_sid = seed_demo_session_if_empty(db)
            if demo_sid:
                logger.info("Seeded initial ACC Spa demo session #%s", demo_sid)
        try:
            gt7_fixed = db.backfill_gt7_sessions()
            if gt7_fixed:
                logger.info("Enriched %s existing GT7 session(s) with car names & track signatures", gt7_fixed)
        except Exception as exc:
            logger.warning("GT7 session backfill skipped: %s", exc)
        try:
            trimmed_n = db.repair_rolling_start_traces()
            if trimmed_n:
                logger.info("Repaired %s rolling-start lap trace(s) to Start/Finish line", trimmed_n)
        except Exception as exc:
            logger.warning("Rolling-start trace repair skipped: %s", exc)
        try:
            short_start_n = db.repair_short_start_laps()
            if short_start_n:
                logger.info("Marked %s shortened/offset start lap(s) as non-PB start laps", short_start_n)
        except Exception as exc:
            logger.warning("Short start-lap repair skipped: %s", exc)
        try:
            laps_enriched = db.backfill_lap_sectors_and_incidents()
            if laps_enriched:
                logger.info("Computed virtual sectors & incident flags for %s existing lap(s)", laps_enriched)
        except Exception as exc:
            logger.warning("Sector/incident backfill skipped: %s", exc)
        bg_refresh_task: asyncio.Task | None = None
        bg_piper_task: asyncio.Task | None = None
        radio_queue.start()
        if start_udp:
            try:
                removed_empty = db.cleanup_empty_sessions()
                if removed_empty:
                    logger.info("Cleaned up %s orphaned 0-lap ghost session(s)", removed_empty)
            except Exception as exc:
                logger.warning("Empty-session cleanup skipped: %s", exc)
            await receiver.start()
            await gt7_udp.start()

            async def _bg_gt7_refresh() -> None:
                from app.analysis.gt7_catalog import refresh_gt7_catalog

                try:
                    res = await asyncio.to_thread(refresh_gt7_catalog, False)
                    if res.get("updated"):
                        n = await asyncio.to_thread(db.backfill_gt7_sessions)
                        logger.info(
                            "Auto-updated GT7 database (%s cars, %s tracks, %s sessions enriched)",
                            res.get("cars_count"),
                            res.get("tracks_count"),
                            n,
                        )
                except Exception as exc:
                    logger.debug("Background GT7 catalog check skipped: %s", exc)

            async def _bg_piper_preload() -> None:
                try:
                    await asyncio.to_thread(radio.ensure_active_local_voice_downloaded)
                except Exception as exc:
                    logger.debug("Background Piper voice preload skipped: %s", exc)

            bg_refresh_task = asyncio.create_task(_bg_gt7_refresh())
            bg_piper_task = asyncio.create_task(_bg_piper_preload())
        try:
            yield
        finally:
            radio_queue.stop()
            radio.piper.models.unload_all()
            if bg_refresh_task and not bg_refresh_task.done():
                bg_refresh_task.cancel()
            if bg_piper_task and not bg_piper_task.done():
                bg_piper_task.cancel()
            if start_udp:
                await gt7_udp.stop()
                await receiver.stop()

    app = FastAPI(
        title="AI Racing Sim Driver Coach API",
        version=get_app_version(),
        lifespan=lifespan,
    )
    cors_origins_raw = os.getenv("CORS_ALLOW_ORIGINS", "*").strip()
    cors_origins = [o.strip() for o in cors_origins_raw.split(",") if o.strip()] or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(build_api_router(db, receiver, coach, radio, race_engine, auth, gt7_udp=gt7_udp))

    # Serve built React dashboard & PWA assets directly from FastAPI so only 1 background process is needed
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    icons_dir = dist_dir / "icons"
    if icons_dir.exists():
        app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="icons")

    if (dist_dir / "favicon.svg").exists():
        @app.get("/favicon.svg", include_in_schema=False)
        def serve_favicon():
            return FileResponse(str(dist_dir / "favicon.svg"), media_type="image/svg+xml")

    if (dist_dir / "manifest.webmanifest").exists():
        @app.get("/manifest.webmanifest", include_in_schema=False)
        def serve_manifest():
            return FileResponse(
                str(dist_dir / "manifest.webmanifest"),
                media_type="application/manifest+json",
                headers={"Cache-Control": "no-cache"},
            )

    if (dist_dir / "sw.js").exists():
        @app.get("/sw.js", include_in_schema=False)
        def serve_service_worker():
            return FileResponse(
                str(dist_dir / "sw.js"),
                media_type="application/javascript",
                headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
            )

    if (dist_dir / "index.html").exists():
        @app.get("/", include_in_schema=False)
        def serve_dashboard_root():
            return FileResponse(
                str(dist_dir / "index.html"),
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )

    return app


app = create_app()
