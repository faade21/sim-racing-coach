from __future__ import annotations

import asyncio
import json
import logging
import socket
import time
from collections import deque
from pathlib import Path
from typing import Awaitable, Callable, Optional

from app.analysis.gt7_catalog import is_gt7_game, is_placeholder_track, resolve_gt7_car
from app.config import resolve_voice_name, settings
from app.ingest.lap_slicer import LapSlicer
from app.models import LiveStatus, RadioBroadcastItem, TelemetryFrame
from app.race.strategy_engine import RaceAlert, RaceStrategyEngine

logger = logging.getLogger(__name__)
SIMHUB_PLUGIN_DLL = Path(r"C:\Program Files (x86)\SimHub\SimRacingCoach.SimHubPlugin.dll")


class _TelemetryUDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, receiver: "TelemetryUDPReceiver") -> None:
        self.receiver = receiver

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.receiver.handle_datagram(data, addr)


class TelemetryUDPReceiver:
    def __init__(
        self,
        lap_slicer: LapSlicer,
        race_engine: Optional[RaceStrategyEngine] = None,
        on_urgent_race_alert: Optional[Callable[[RaceAlert, bool], Awaitable[None]]] = None,
        on_live_tactical_trigger: Optional[Callable[[str, bool, bool], Awaitable[None]]] = None,
        get_active_driver: Optional[Callable[[], str]] = None,
        should_ignore_simhub_gt7: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.lap_slicer = lap_slicer
        self.race_engine = race_engine
        self.on_urgent_race_alert = on_urgent_race_alert
        self.on_live_tactical_trigger = on_live_tactical_trigger
        self.get_active_driver = get_active_driver
        self.should_ignore_simhub_gt7 = should_ignore_simhub_gt7
        self._transport: Optional[asyncio.DatagramTransport] = None
        self._packet_times: deque[float] = deque(maxlen=120)
        self._total_packets: int = 0
        self._last_frame: Optional[TelemetryFrame] = None
        self._last_packet_mono: float = 0.0
        self._feedback_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._queue: asyncio.Queue[TelemetryFrame] = asyncio.Queue(maxsize=2048)
        self._command_queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=32)
        self._worker_task: Optional[asyncio.Task] = None
        self._command_worker_task: Optional[asyncio.Task] = None
        self._bg_tasks: set[asyncio.Task] = set()

        self.radio_enabled: bool = settings.get_ai_settings().pit_radio_enabled
        self._wheel_radio_muted: bool = False
        self._wheel_event_id: int = 0
        self._wheel_event_kind: str = ""
        self._wheel_event_message: str = ""
        self._cmd_last_mono: dict[str, float] = {}
        self.last_radio_script: str = ""
        self.last_radio_audio_url: Optional[str] = None
        self.last_radio_seq: int = 0
        self._recent_radio_broadcasts: deque[RadioBroadcastItem] = deque(maxlen=12)
        self.latest_session_id: Optional[int] = None
        self.latest_lap_id: Optional[int] = None
        self.latest_lap_number: int = 0
        self.latest_debrief_lap_id: Optional[int] = None

        # Bidirectional SimHub plugin tracking (supports both local 127.0.0.1 & remote Docker Gaming-PC!)
        self._simhub_peer_host: str = "127.0.0.1"
        self._simhub_heartbeat_mono: float = 0.0
        self._simhub_heartbeat_game: str = ""
        self._simhub_plugin_audio_enabled: bool = False

    def notify_radio_broadcast(
        self,
        script: str,
        audio_url: Optional[str],
        *,
        priority: int = 3,
        kind: str = "",
    ) -> None:
        self.last_radio_script = script
        self.last_radio_audio_url = audio_url
        if audio_url:
            self.last_radio_seq += 1
            self._recent_radio_broadcasts.append(
                RadioBroadcastItem(
                    seq=self.last_radio_seq,
                    priority=priority,
                    kind=kind,
                    script=script,
                    audio_url=audio_url,
                )
            )

    def notify_lap_saved(self, session_id: int, lap_id: int, lap_number: int) -> None:
        self.latest_session_id = session_id
        self.latest_lap_id = lap_id
        self.latest_lap_number = lap_number

    def notify_debrief_ready(self, lap_id: int) -> None:
        self.latest_debrief_lap_id = lap_id

    def _resolve_live_labels(self, f: Optional[TelemetryFrame]) -> tuple[str, str]:
        if f is None:
            return ("", "")
        track_name = f.track_name or f.track_id
        car_model = f.car_model or f.car_id
        if is_gt7_game(f.game):
            car_model, _ = resolve_gt7_car(f.car_id, car_model, f.car_class)
            if is_placeholder_track(f.track_id, track_name) and self.lap_slicer.current_track_name:
                if not is_placeholder_track("", self.lap_slicer.current_track_name):
                    track_name = self.lap_slicer.current_track_name
        return (track_name, car_model)

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: _TelemetryUDPProtocol(self),
            local_addr=(settings.telemetry_udp_host, settings.telemetry_udp_port),
        )
        self._worker_task = asyncio.create_task(self._worker_loop())
        self._command_worker_task = asyncio.create_task(self._command_worker_loop())
        logger.info(
            "Listening for SimHub UDP telemetry on %s:%s",
            settings.telemetry_udp_host,
            settings.telemetry_udp_port,
        )

    def _spawn_bg_task(self, coro: Awaitable[None], label: str) -> None:
        """Runs slow AI/TTS/network callbacks off the 60Hz telemetry worker loop so frames never drop."""
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)

        def _done(t: asyncio.Task) -> None:
            self._bg_tasks.discard(t)
            if t.cancelled():
                return
            exc = t.exception()
            if exc is not None:
                logger.exception("Background telemetry callback '%s' failed: %s", label, exc)

        task.add_done_callback(_done)

    async def stop(self) -> None:
        for task in (self._worker_task, self._command_worker_task, *list(self._bg_tasks)):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._bg_tasks.clear()
        if self._transport:
            self._transport.close()
        self._feedback_sock.close()

    def _record_wheel_event(self, kind: str, message: str) -> None:
        self._wheel_event_id += 1
        self._wheel_event_kind = kind
        self._wheel_event_message = message
        logger.info("Wheel command #%s [%s]: %s", self._wheel_event_id, kind, message)

    MAX_UDP_DATAGRAM_BYTES = 16384

    def handle_datagram(self, data: bytes, addr: Optional[tuple[str, int]] = None) -> None:
        if len(data) > self.MAX_UDP_DATAGRAM_BYTES:
            logger.debug("Dropped oversized UDP packet (%d bytes).", len(data))
            return
        if addr and addr[0] and addr[0] != "0.0.0.0":
            self._simhub_peer_host = addr[0]
        try:
            payload = json.loads(data.decode("utf-8"))
        except Exception as exc:
            logger.debug("Dropped malformed UDP packet: %s", exc)
            return
        if not isinstance(payload, dict):
            logger.debug("Dropped non-object UDP JSON payload: %s", type(payload).__name__)
            return

        # Periodic SimHub plugin status heartbeat (enables green Top-Bar, game-switch & Windows-audio in Docker!)
        if payload.get("type") == "simhub_status":
            self._simhub_heartbeat_mono = time.monotonic()
            self._simhub_heartbeat_game = str(payload.get("active_game") or "").strip()
            self._simhub_plugin_audio_enabled = bool(payload.get("windows_audio_enabled", False))
            if "radio_muted" in payload:
                self._wheel_radio_muted = bool(payload.get("radio_muted"))
            self.send_simhub_feedback(tip=None, delta=None)
            return

        # Instant wheel command packet (works even in menu/pause/standby!)
        if payload.get("type") == "command":
            cmd = str(payload.get("command") or "")
            # Pit Confirm & Strategy updates belong strictly to Race Mode — never interrupt Practice coaching!
            if cmd in ("confirm_pit_stop", "request_strategy_update") and (
                self.race_engine is not None and not self.race_engine.is_race_mode_active()
            ):
                logger.debug("Ignored wheel command %s in practice/analysis mode.", cmd)
                return

            # Hard server-side rate-limit per command (prevents log/TTS flood on stuck buttons or loops!)
            cmd_now = time.monotonic()
            min_gap_s = 1.5 if cmd in ("confirm_pit_stop", "request_strategy_update") else 0.75
            if cmd_now - self._cmd_last_mono.get(cmd, 0.0) < min_gap_s:
                return
            self._cmd_last_mono[cmd] = cmd_now

            muted = bool(payload.get("radio_muted", self._wheel_radio_muted))
            seq = int(payload.get("strategy_request_seq", 0))
            self._wheel_radio_muted = muted

            if cmd == "toggle_radio_mute":
                is_de = settings.get_language() == "de"
                if muted:
                    msg = (
                        "Lenkrad: Boxenfunk stumm — du bist auf dich allein gestellt."
                        if is_de
                        else "Wheel: Pit radio muted — you're on your own."
                    )
                    script = (
                        "Verstanden, Funkstille — du bist auf dich allein gestellt."
                        if is_de
                        else "Copy, radio off — you're on your own."
                    )
                else:
                    msg = (
                        "Lenkrad: Boxenfunk aktiv — die Box ist für dich da."
                        if is_de
                        else "Wheel: Pit radio active — pitwall is with you."
                    )
                    script = (
                        "Boxenfunk wieder aktiv — die Box ist für dich da."
                        if is_de
                        else "Pit radio back online — pitwall is with you."
                    )
                self._record_wheel_event("toggle_radio_mute", msg)
                self.send_simhub_feedback(tip=None, delta=None)
                ack_alert = RaceAlert(
                    timestamp=time.strftime("%H:%M:%S"),
                    kind="WHEEL_RADIO_MUTED" if muted else "WHEEL_RADIO_UNMUTED",
                    severity="info",
                    title=msg,
                    radio_script=script,
                    urgent=True,
                )
                if self._command_queue.full():
                    try:
                        self._command_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                self._command_queue.put_nowait(
                    {"command": "toggle_radio_mute", "radio_muted": muted, "alert": ack_alert}
                )
            elif cmd == "request_strategy_update":
                if self.race_engine is not None and not self.race_engine.is_race_mode_active():
                    logger.debug("Ignored wheel request_strategy_update in practice/analysis mode.")
                    return
                if self.race_engine is not None:
                    self.race_engine.mark_strategy_seq(seq)
                is_de = settings.get_language() == "de"
                self._record_wheel_event(
                    "request_strategy_update",
                    "Lenkrad: KI-Strategie-Update (Plan A/B/C) ausgelöst"
                    if is_de
                    else "Wheel: AI Strategy Update (Plan A/B/C) triggered",
                )
                self.send_simhub_feedback(tip=None, delta=None)
                if self._command_queue.full():
                    try:
                        self._command_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                self._command_queue.put_nowait({"command": cmd, "radio_muted": muted, "seq": seq})
            elif cmd == "confirm_pit_stop":
                # Pit Confirm / Stay Out belongs strictly to Race Mode — never interrupt Practice coaching!
                if self.race_engine is not None and not self.race_engine.is_race_mode_active():
                    logger.debug("Ignored wheel confirm_pit_stop in practice/analysis mode.")
                    return
                confirmed = bool(payload.get("pit_confirmed", True))
                alert = self.race_engine.set_pit_confirmed(confirmed) if self.race_engine is not None else None
                msg = (
                    alert.radio_script
                    if alert is not None
                    else ("Lenkrad: BOX BESTÄTIGT — Crew bereit" if confirmed else "Lenkrad: STAY OUT — Abbruch")
                )
                self._record_wheel_event("confirm_pit_stop", msg)
                self.send_simhub_feedback(
                    tip=None,
                    delta="BOX CONFIRM" if confirmed else "STAY OUT",
                )
                if alert is not None:
                    if self._command_queue.full():
                        try:
                            self._command_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    self._command_queue.put_nowait(
                        {"command": cmd, "radio_muted": muted, "alert": alert}
                    )
            elif cmd == "pit_exit_reset":
                if self.race_engine is not None:
                    self.race_engine.reset_pit_confirm_on_pit_exit()
                self._record_wheel_event("pit_exit_reset", "Boxenausfahrt erkannt — Pit Confirm zurückgesetzt")
            return

        # When native GT7 UDP is active (single source of truth), skip SimHub's relayed GT7 telemetry
        # to prevent duplicate frames/laps while still keeping ACC/iRacing/LMU & SimHub wheel commands!
        if (
            self.should_ignore_simhub_gt7 is not None
            and self.should_ignore_simhub_gt7()
            and is_gt7_game(str(payload.get("game") or ""))
        ):
            return

        now = time.monotonic()
        self._last_packet_mono = now
        self._total_packets += 1
        self._packet_times.append(now)

        try:
            # Coalesce null string fields quickly and construct without full Pydantic overhead at 30Hz
            for k in (
                "game",
                "session_type",
                "track_id",
                "track_name",
                "car_id",
                "car_model",
                "car_class",
                "gear",
                "tyre_compound",
                "car_ahead_name",
                "car_ahead_class",
                "car_behind_name",
                "car_behind_class",
            ):
                if payload.get(k) is None:
                    payload[k] = ""
            frame = TelemetryFrame.model_construct(**payload)
            self._last_frame = frame
            self._wheel_radio_muted = bool(frame.radio_muted)
            if self._queue.full():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            self._queue.put_nowait(frame)
        except Exception as exc:
            logger.debug("Dropped malformed UDP telemetry packet: %s", exc)

    def inject_external_frame(self, frame: TelemetryFrame) -> None:
        """Accepts a decoded TelemetryFrame from a direct native receiver (e.g. GT7NativeUDPReceiver)."""
        now = time.monotonic()
        self._last_packet_mono = now
        self._total_packets += 1
        self._packet_times.append(now)
        frame.radio_muted = self._wheel_radio_muted
        self._last_frame = frame
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        self._queue.put_nowait(frame)

    async def _command_worker_loop(self) -> None:
        while True:
            cmd = await self._command_queue.get()
            try:
                if cmd.get("command") == "request_strategy_update" and self.on_live_tactical_trigger is not None:
                    await self.on_live_tactical_trigger(
                        "Lenkrad-Taste: Aktuelles Strategie-Update",
                        True,
                        bool(cmd.get("radio_muted", False)),
                    )
                elif cmd.get("command") == "confirm_pit_stop" and self.on_urgent_race_alert is not None:
                    alert = cmd.get("alert")
                    if alert is not None:
                        await self.on_urgent_race_alert(alert, bool(cmd.get("radio_muted", False)))
                elif cmd.get("command") == "toggle_radio_mute" and self.on_urgent_race_alert is not None:
                    alert = cmd.get("alert")
                    if alert is not None:
                        # Pass radio_muted_by_wheel=False so the mute/unmute confirmation plays once
                        # (still respects Master receiver.radio_enabled == False!).
                        await self.on_urgent_race_alert(alert, False)
            except Exception as exc:
                logger.exception("Error handling instant wheel command: %s", exc)

    async def _worker_loop(self) -> None:
        last_heartbeat = 0.0
        while True:
            frame = await self._queue.get()
            try:
                if self.race_engine is not None:
                    urgent = self.race_engine.process_live_frame(frame)
                    if urgent is not None and self.on_urgent_race_alert is not None:
                        self._spawn_bg_task(
                            self.on_urgent_race_alert(urgent, frame.radio_muted),
                            f"urgent_alert:{urgent.kind}",
                        )
                    tactic_trig = self.race_engine.check_live_tactical_trigger(frame)
                    if tactic_trig is not None and self.on_live_tactical_trigger is not None:
                        reason, force_speak = tactic_trig
                        self._spawn_bg_task(
                            self.on_live_tactical_trigger(reason, force_speak, frame.radio_muted),
                            "live_tactical_trigger",
                        )
                await self.lap_slicer.process_frame(frame)
            except Exception as exc:
                logger.exception("Error processing telemetry frame: %s", exc)

            now = time.monotonic()
            if now - last_heartbeat > 5.0:
                last_heartbeat = now
                self.send_simhub_feedback(tip=None, delta=None)

    @property
    def simhub_peer_host(self) -> str:
        return self._simhub_peer_host or "127.0.0.1"

    def is_simhub_plugin_online(self) -> bool:
        return self._simhub_heartbeat_mono > 0.0 and (time.monotonic() - self._simhub_heartbeat_mono) < 10.0

    def get_simhub_plugin_game(self) -> str:
        return self._simhub_heartbeat_game if self.is_simhub_plugin_online() else ""

    def is_simhub_on_non_gt7_game(self) -> bool:
        """True when SimHub is online and explicitly set to a non-GT7 simulator (e.g. ACC/iRacing/LMU)."""
        game = self.get_simhub_plugin_game()
        return bool(game) and not is_gt7_game(game)

    def is_plugin_handling_audio(self) -> bool:
        return self.is_simhub_plugin_online() and self._simhub_plugin_audio_enabled

    def send_simhub_switch_game(self, game_code: str) -> bool:
        if not self.is_simhub_plugin_online():
            return False
        self.send_simhub_feedback(switch_game=game_code)
        return True

    def send_simhub_feedback(
        self,
        tip: Optional[str] = None,
        delta: Optional[str] = None,
        audio_url: Optional[str] = None,
        audio_seq: Optional[int] = None,
        switch_game: Optional[str] = None,
    ) -> None:
        lines: list[str] = ["alive=1"]
        if tip is not None:
            clean_tip = tip.replace("\n", " ").strip()[:180]
            lines.append(f"tip={clean_tip}")
        if delta is not None:
            lines.append(f"delta={delta.strip()}")
        if audio_url:
            lines.append(f"audio_url={audio_url.strip()}")
        if audio_seq is not None and audio_seq > 0:
            lines.append(f"audio_seq={int(audio_seq)}")
        if switch_game:
            lines.append(f"switch_game={switch_game.strip()}")
        target_host = self._simhub_peer_host if (self._simhub_peer_host and self._simhub_peer_host != "0.0.0.0") else "127.0.0.1"
        try:
            payload = ("\n".join(lines) + "\n").encode("utf-8")
            self._feedback_sock.sendto(
                payload,
                (target_host, settings.simhub_feedback_port),
            )
        except OSError:
            pass

    def get_live_status(self) -> LiveStatus:
        now = time.monotonic()
        connected = (now - self._last_packet_mono) < 3.0 if self._last_packet_mono > 0 else False
        recent = [t for t in self._packet_times if now - t <= 2.0]
        fps = round(len(recent) / 2.0, 1) if connected else 0.0
        f = self._last_frame if connected else None
        ai_st = settings.get_ai_settings()
        voice = resolve_voice_name(
            ai_st.tts_provider, ai_st.tts_voice_gender, ai_st.tts_voice_name, lang=ai_st.language
        )
        live_track, live_car = self._resolve_live_labels(f)
        return LiveStatus(
            simhub_connected=connected,
            packets_per_sec=fps,
            total_packets_received=self._total_packets,
            plugin_installed=SIMHUB_PLUGIN_DLL.exists() or self.is_simhub_plugin_online(),
            game=f.game if f else "",
            track_name=live_track,
            car_model=live_car,
            current_lap=f.current_lap if f else 0,
            speed_kmh=round(f.speed_kmh, 1) if f else 0.0,
            throttle=round(f.throttle, 1) if f else 0.0,
            brake=round(f.brake, 1) if f else 0.0,
            track_pos_pct=round(f.track_pos_pct * 100.0, 1) if f else 0.0,
            radio_enabled=self.radio_enabled,
            radio_muted_by_wheel=self._wheel_radio_muted,
            gemini_configured=settings.has_valid_ai_key(),
            active_model=ai_st.ai_model,
            active_voice=voice,
            last_radio_script=self.last_radio_script,
            last_radio_audio_url=self.last_radio_audio_url,
            last_radio_seq=self.last_radio_seq,
            recent_radio_broadcasts=list(self._recent_radio_broadcasts),
            wheel_event_id=self._wheel_event_id,
            wheel_event_kind=self._wheel_event_kind,
            wheel_event_message=self._wheel_event_message,
            active_rig_driver=(self.get_active_driver() if self.get_active_driver else ""),
            latest_session_id=self.latest_session_id,
            latest_lap_id=self.latest_lap_id,
            latest_lap_number=self.latest_lap_number,
            latest_debrief_lap_id=self.latest_debrief_lap_id,
        )

    def get_live_telemetry_snapshot(self) -> dict:
        now = time.monotonic()
        connected = (now - self._last_packet_mono) < 3.0 if self._last_packet_mono > 0 else False
        recent = [t for t in self._packet_times if now - t <= 2.0]
        fps = round(len(recent) / 2.0, 1) if connected else 0.0
        f = self._last_frame if connected else None
        live_track, live_car = self._resolve_live_labels(f)
        return {
            "simhub_connected": connected,
            "packets_per_sec": fps,
            "total_packets_received": self._total_packets,
            "game": f.game if f else "",
            "track_name": live_track,
            "car_model": live_car,
            "current_lap": f.current_lap if f else 0,
            "current_lap_time_s": round(f.current_lap_time_s, 3) if f else 0.0,
            "last_lap_time_s": round(f.last_lap_time_s, 3) if f else 0.0,
            "speed_kmh": round(f.speed_kmh, 1) if f else 0.0,
            "throttle": round(f.throttle, 1) if f else 0.0,
            "brake": round(f.brake, 1) if f else 0.0,
            "gear": f.gear if f else "N",
            "rpms": round(f.rpms, 0) if f else 0.0,
            "max_rpm": round(f.max_rpm, 0) if f else 8000.0,
            "steer_deg": round(f.steer_angle_deg, 1) if (f and f.steer_angle_deg is not None) else 0.0,
            "abs_active": bool(f.abs_active) if f else False,
            "tc_active": bool(f.tc_active) if f else False,
            "track_pos_pct": round(f.track_pos_pct * 100.0, 1) if f else 0.0,
            "tyre_temp_fl": round(f.tyre_temp_fl, 1) if f else 0.0,
            "tyre_temp_fr": round(f.tyre_temp_fr, 1) if f else 0.0,
            "tyre_temp_rl": round(f.tyre_temp_rl, 1) if f else 0.0,
            "tyre_temp_rr": round(f.tyre_temp_rr, 1) if f else 0.0,
            "last_radio_script": self.last_radio_script,
            "last_radio_audio_url": self.last_radio_audio_url,
            "last_radio_seq": self.last_radio_seq,
            "radio_muted_by_wheel": self._wheel_radio_muted,
            "wheel_event_id": self._wheel_event_id,
            "wheel_event_kind": self._wheel_event_kind,
            "wheel_event_message": self._wheel_event_message,
            "latest_session_id": self.latest_session_id,
            "latest_lap_id": self.latest_lap_id,
            "latest_lap_number": self.latest_lap_number,
            "latest_debrief_lap_id": self.latest_debrief_lap_id,
        }
