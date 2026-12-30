from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import sys
import threading
import zipfile
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.config import PROJECT_ROOT, settings

_SECRET_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "cookie",
    "hash",
)

_IP_KEY_NAMES = {
    "playstation_ip",
    "forward_host",
    "last_sender_ip",
    "simhub_peer_host",
    "client_ip",
}

_RE_GEMINI_KEY = re.compile(r"AIza[0-9A-Za-z_\-]{12,}")
_RE_OPENAI_KEY = re.compile(r"sk-[A-Za-z0-9_\-]{12,}")
_RE_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE)
_RE_QUERY_SECRET = re.compile(r"((?:key|token|api_key|password)=)[^&\s\"']+", re.IGNORECASE)
_RE_PRIVATE_IPV4 = re.compile(
    r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})\b"
)


def redact_secrets_text(text: str) -> str:
    """Strips API keys, bearer tokens, secret query params, and private LAN IPv4 addresses from text."""
    if not text:
        return text
    out = _RE_GEMINI_KEY.sub("[REDACTED_KEY]", text)
    out = _RE_OPENAI_KEY.sub("[REDACTED_KEY]", out)
    out = _RE_BEARER.sub(r"\1[REDACTED_TOKEN]", out)
    out = _RE_QUERY_SECRET.sub(r"\1[REDACTED]", out)
    out = _RE_PRIVATE_IPV4.sub("x.x.x.x", out)
    return out


def _mask_ip_value(val: Any) -> Any:
    if not isinstance(val, str):
        return val
    s = val.strip()
    if not s or s in ("127.0.0.1", "localhost", "0.0.0.0"):
        return s
    return "x.x.x.x"


def sanitize_for_diagnostics(obj: Any, *, key_hint: str = "") -> Any:
    """Recursively strips credentials, tokens, password hashes, and private LAN IPs from JSON structures."""
    lk = key_hint.lower()
    if any(tok in lk for tok in _SECRET_KEY_SUBSTRINGS):
        # Preserve pure boolean indicators like ai_api_key_set while redacting any actual string/preview
        if isinstance(obj, bool):
            return obj
        return "[REDACTED]"
    if lk in _IP_KEY_NAMES:
        return _mask_ip_value(obj)

    if isinstance(obj, dict):
        return {str(k): sanitize_for_diagnostics(v, key_hint=str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_for_diagnostics(item) for item in obj]
    if isinstance(obj, str):
        return redact_secrets_text(obj)
    return obj


class InMemoryLogRingHandler(logging.Handler):
    """Thread-safe in-memory log ring buffer so diagnostics work identically on Windows & Docker."""

    def __init__(self, maxlen: int = 500) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._lines: deque[str] = deque(maxlen=maxlen)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            with self._lock:
                self._lines.append(redact_secrets_text(msg))
        except Exception:
            pass

    def tail(self, max_lines: int = 400) -> list[str]:
        with self._lock:
            items = list(self._lines)
        return items[-max_lines:]


_RING_HANDLER: Optional[InMemoryLogRingHandler] = None


def install_diagnostic_log_handler(maxlen: int = 500) -> InMemoryLogRingHandler:
    """Installs (idempotently) the in-memory log ring handler on the root logger."""
    global _RING_HANDLER
    if _RING_HANDLER is None:
        h = InMemoryLogRingHandler(maxlen=maxlen)
        h.setLevel(logging.INFO)
        h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        _RING_HANDLER = h
    root = logging.getLogger()
    if _RING_HANDLER not in root.handlers:
        root.addHandler(_RING_HANDLER)
    return _RING_HANDLER


def _read_recent_logs(max_lines: int = 400) -> str:
    lines: list[str] = []
    if _RING_HANDLER is not None:
        lines = _RING_HANDLER.tail(max_lines)
    if len(lines) < 25:
        log_file = settings.data_dir / "backend.log"
        if log_file.exists():
            try:
                raw_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
                lines = [redact_secrets_text(l) for l in raw_lines[-max_lines:]]
            except Exception:
                pass
    return "\n".join(lines) + ("\n" if lines else "")


def _detect_app_version() -> str:
    pkg_json = PROJECT_ROOT / "frontend" / "package.json"
    if pkg_json.exists():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
            ver = str(data.get("version") or "").strip()
            if ver:
                return ver
        except Exception:
            pass
    return "1.0.0-alpha.2"


def build_diagnostic_bundle_zip(
    *,
    db: Any,
    receiver: Any,
    race: Any,
    auth: Any,
    gt7_udp: Any = None,
    session_id: Optional[int] = None,
    include_traces: bool = True,
    max_trace_laps: int = 15,
    lang: Optional[str] = None,
) -> tuple[bytes, str]:
    """
    Creates a compact, secret-redacted diagnostic ZIP bundle in memory for troubleshooting.
    Returns (zip_bytes, filename).
    """
    now_utc = datetime.now(timezone.utc)
    stamp = now_utc.strftime("%Y%m%d-%H%M%S")
    filename = f"coach-diagnostic-{stamp}.zip"

    ai_state = settings.get_ai_settings()
    ai_public = {
        **ai_state.model_dump(),
        "ai_api_key_set": bool(ai_state.ai_api_key.strip()),
        "tts_api_key_set": bool(ai_state.tts_api_key.strip()),
    }
    gt7_status = gt7_udp.get_status_dict() if gt7_udp is not None else settings.get_gt7_udp_settings().model_dump()
    live_status = receiver.get_live_status().model_dump() if receiver is not None else {}
    race_state = race.get_state(lang=lang).model_dump() if race is not None else {}

    auth_state = auth._load() if (auth is not None and hasattr(auth, "_load")) else None
    meta = sanitize_for_diagnostics(
        {
            "generated_at_utc": now_utc.isoformat(),
            "app_version": _detect_app_version(),
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "in_docker": Path("/.dockerenv").exists() or bool(os.environ.get("DOCKER_CONTAINER")),
            "installation_variant": getattr(auth_state, "installation_variant", "local"),
            "auth_enabled": bool(getattr(auth_state, "auth_enabled", False)),
            "allow_public_spectator": bool(getattr(auth_state, "allow_public_spectator", False)),
            "language": settings.get_language(lang),
            "live_status": {
                "simhub_connected": live_status.get("simhub_connected", False),
                "simhub_running": live_status.get("simhub_running", False),
                "simhub_active_game": live_status.get("simhub_active_game", ""),
                "gt7_native_enabled": live_status.get("gt7_native_enabled", False),
                "gt7_native_connected": live_status.get("gt7_native_connected", False),
                "gt7_relay_active": live_status.get("gt7_relay_active", False),
                "packets_per_sec": live_status.get("packets_per_sec", 0.0),
                "total_packets_received": live_status.get("total_packets_received", 0),
                "game": live_status.get("game", ""),
                "track_name": live_status.get("track_name", ""),
                "car_model": live_status.get("car_model", ""),
                "radio_enabled": live_status.get("radio_enabled", True),
                "radio_muted_by_wheel": live_status.get("radio_muted_by_wheel", False),
                "gemini_configured": live_status.get("gemini_configured", False),
                "active_model": live_status.get("active_model", ""),
                "active_voice": live_status.get("active_voice", ""),
                "recent_radio_broadcasts": live_status.get("recent_radio_broadcasts", []),
            },
        }
    )

    settings_sanitized = sanitize_for_diagnostics(
        {
            "ai_settings": ai_public,
            "gt7_udp": gt7_status,
            "race_config": race.config.model_dump() if race is not None else {},
        }
    )

    # Pick requested session or latest real (non-demo) session, falling back to latest session
    selected_session = None
    if session_id is not None:
        selected_session = db.get_session(session_id)
    if selected_session is None:
        all_sessions = db.list_sessions(include_imported=False)
        non_demo = [s for s in all_sessions if not s.is_demo]
        selected_session = non_demo[0] if non_demo else (all_sessions[0] if all_sessions else None)

    session_dump: dict[str, Any] = {"session": None, "laps": [], "traces_included": []}
    trace_files_to_pack: list[tuple[str, Path]] = []

    if selected_session is not None:
        s_dict = selected_session.model_dump()
        # Anonymize personal driver label in public bug reports
        s_dict["driver_label"] = "driver" if s_dict.get("driver_label") else ""
        laps = db.list_laps(selected_session.id)
        lap_dicts = [l.model_dump() for l in laps]
        session_dump["session"] = sanitize_for_diagnostics(s_dict)
        session_dump["laps"] = sanitize_for_diagnostics(lap_dicts)

        if include_traces and laps:
            # Cap to most recent N laps to keep ZIP GitHub-attachment-friendly
            for lap in laps[-max_trace_laps:]:
                row = db.get_lap_row(lap.id)
                raw_path = str((row or {}).get("parquet_path") or "").strip()
                if not raw_path:
                    continue
                p = Path(raw_path)
                if not p.exists():
                    # Portable fallback inside current traces_dir
                    alt = settings.traces_dir / p.name
                    if alt.exists():
                        p = alt
                if p.exists() and p.is_file():
                    arc_name = f"traces/lap_{lap.lap_number:03d}_id_{lap.id}.parquet"
                    trace_files_to_pack.append((arc_name, p))
                    session_dump["traces_included"].append(arc_name)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
        zf.writestr("settings_sanitized.json", json.dumps(settings_sanitized, indent=2, ensure_ascii=False))
        zf.writestr(
            "race_state.json",
            json.dumps(sanitize_for_diagnostics(race_state), indent=2, ensure_ascii=False),
        )
        zf.writestr("session_summary.json", json.dumps(session_dump, indent=2, ensure_ascii=False))
        zf.writestr("backend_recent.log", _read_recent_logs(400))
        for arc_name, file_path in trace_files_to_pack:
            try:
                zf.write(file_path, arcname=arc_name)
            except Exception:
                pass

    return buf.getvalue(), filename
