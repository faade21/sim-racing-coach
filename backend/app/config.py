from __future__ import annotations

import ipaddress
import json
import logging
import os
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "metadata",
        "169.254.169.254",
    }
)


def chmod_private(path: Path) -> None:
    """Restrict file permissions to owner read/write (0600) on POSIX systems."""
    if os.name != "posix":
        return
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def normalize_url_origin(url: str) -> str:
    """Returns normalized 'scheme://host:port' origin for comparing service base URLs."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not scheme or not host:
        return ""
    port = parsed.port or (443 if scheme == "https" else 80 if scheme == "http" else None)
    return f"{scheme}://{host}:{port}" if port else f"{scheme}://{host}"


def validate_service_base_url(url: str, *, field_name: str = "base_url") -> str:
    """
    Validates user-configured AI/TTS service base URLs against SSRF:
    - Allows empty string (uses provider default endpoint).
    - Requires http:// or https:// scheme and a non-empty hostname.
    - Blocks link-local / cloud metadata addresses (169.254.0.0/16, fe80::/10, 0.0.0.0, ::, metadata.google.internal).
    - Explicitly allows localhost and private LAN hosts for Ollama / LM Studio / llama.cpp.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if "\r" in cleaned or "\n" in cleaned:
        raise ValueError(f"Ungültige {field_name}: Zeilenumbrüche sind nicht erlaubt.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Ungültige {field_name}: Nur http:// und https:// sind erlaubt.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError(f"Ungültige {field_name}: Hostname fehlt.")
    if host in _BLOCKED_METADATA_HOSTS:
        raise ValueError(f"Ungültige {field_name}: Host '{host}' ist nicht zulässig.")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise ValueError(f"Ungültige {field_name}: IP-Adresse '{host}' ist nicht zulässig.")

    return cleaned.rstrip("/")


class AISettingsState(BaseModel):
    ai_provider: Literal["gemini", "openai_compatible"] = "gemini"
    ai_api_key: str = ""
    ai_base_url: str = ""
    ai_api_version: Literal["v1beta", "v1"] = "v1beta"
    ai_model: str = "gemini-3.8-flash"

    tts_provider: Literal["gemini", "google_cloud_tts", "local_piper", "openai_compatible"] = "gemini"
    tts_api_key: str = ""  # optional override; defaults to ai_api_key when empty
    tts_base_url: str = ""  # optional override; defaults to ai_base_url when empty
    tts_model: str = "gemini-3.8-flash-lite-tts"
    tts_voice_gender: Literal["male", "female", "custom"] = "male"
    tts_voice_name: str = "Charon"
    tts_speech_rate: Literal["normal", "brisk", "fast"] = "brisk"

    radio_effect_preset: Literal["off", "gt3", "heavy"] = "gt3"
    radio_beep_enabled: bool = True
    pit_radio_enabled: bool = True
    pit_radio_max_focus_corners: int = 2
    language: Literal["de", "en"] = "en"

    image_model: str = "gemini-3.1-flash-image"
    auto_generate_car_images: bool = False


class AISettingsPublic(BaseModel):
    ai_provider: Literal["gemini", "openai_compatible"]
    ai_api_key_set: bool
    ai_api_key_preview: str
    ai_base_url: str
    ai_api_version: Literal["v1beta", "v1"]
    ai_model: str

    tts_provider: Literal["gemini", "google_cloud_tts", "local_piper", "openai_compatible"]
    tts_api_key_set: bool
    tts_custom_api_key_set: bool = False
    tts_base_url: str
    tts_model: str
    tts_voice_gender: Literal["male", "female", "custom"]
    tts_voice_name: str
    tts_speech_rate: Literal["normal", "brisk", "fast"] = "brisk"

    radio_effect_preset: Literal["off", "gt3", "heavy"]
    radio_beep_enabled: bool
    pit_radio_enabled: bool
    pit_radio_max_focus_corners: int
    language: Literal["de", "en"]

    image_model: str
    auto_generate_car_images: bool


class AISettingsUpdate(BaseModel):
    ai_provider: Optional[Literal["gemini", "openai_compatible"]] = None
    ai_api_key: Optional[str] = None
    ai_base_url: Optional[str] = None
    ai_api_version: Optional[Literal["v1beta", "v1"]] = None
    ai_model: Optional[str] = None

    tts_provider: Optional[Literal["gemini", "google_cloud_tts", "local_piper", "openai_compatible"]] = None
    tts_api_key: Optional[str] = None
    clear_tts_api_key: Optional[bool] = None
    tts_base_url: Optional[str] = None
    tts_model: Optional[str] = None
    tts_voice_gender: Optional[Literal["male", "female", "custom"]] = None
    tts_voice_name: Optional[str] = None
    tts_speech_rate: Optional[Literal["normal", "brisk", "fast"]] = None

    radio_effect_preset: Optional[Literal["off", "gt3", "heavy"]] = None
    radio_beep_enabled: Optional[bool] = None
    pit_radio_enabled: Optional[bool] = None
    pit_radio_max_focus_corners: Optional[int] = None
    language: Optional[Literal["de", "en"]] = None

    image_model: Optional[str] = None
    auto_generate_car_images: Optional[bool] = None


class GT7UDPSettingsState(BaseModel):
    enabled: bool = False
    playstation_ip: str = ""
    heartbeat_port: int = 33739
    listen_port: int = 33740
    packet_type: Literal["A", "B", "~"] = "A"
    forward_enabled: bool = True
    forward_host: str = "127.0.0.1"
    forward_port: int = 33741


class GT7UDPSettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    playstation_ip: Optional[str] = None
    heartbeat_port: Optional[int] = None
    listen_port: Optional[int] = None
    packet_type: Optional[Literal["A", "B", "~"]] = None
    forward_enabled: Optional[bool] = None
    forward_host: Optional[str] = None
    forward_port: Optional[int] = None


VOICE_PRESETS: dict[str, dict[str, str]] = {
    "gemini": {
        "male": "Charon",
        "female": "Kore",
    },
    "openai_compatible": {
        "male": "onyx",
        "female": "nova",
    },
}

PIPER_VOICE_PRESETS: dict[str, dict[str, str]] = {
    "de": {
        "male": "de_DE-thorsten-medium",
        "female": "de_DE-kerstin-medium",
    },
    "en": {
        "male": "en_US-joe-medium",
        "female": "en_US-kristin-medium",
    },
}

GOOGLE_CLOUD_TTS_VOICE_PRESETS: dict[str, dict[str, str]] = {
    "de": {
        "male": "de-DE-Chirp3-HD-Charon",
        "female": "de-DE-Chirp3-HD-Kore",
    },
    "en": {
        "male": "en-US-Chirp3-HD-Charon",
        "female": "en-US-Chirp3-HD-Kore",
    },
}


def normalize_language(lang: Optional[str], default: Literal["de", "en"] = "en") -> Literal["de", "en"]:
    if not lang:
        return default
    code = lang.strip().lower().split("-")[0].split("_")[0]
    if code == "de":
        return "de"
    if code == "en":
        return "en"
    return default


def resolve_voice_name(provider: str, gender: str, custom_name: str, lang: str = "en") -> str:
    if gender == "custom" and custom_name.strip():
        return custom_name.strip()
    if provider == "local_piper":
        eff_lang = normalize_language(lang, default="en")
        lang_map = PIPER_VOICE_PRESETS.get(eff_lang, PIPER_VOICE_PRESETS["en"])
        return lang_map.get(gender, lang_map["male"])
    if provider == "google_cloud_tts":
        eff_lang = normalize_language(lang, default="en")
        lang_map = GOOGLE_CLOUD_TTS_VOICE_PRESETS.get(eff_lang, GOOGLE_CLOUD_TTS_VOICE_PRESETS["en"])
        return lang_map.get(gender, lang_map["male"])
    prov_map = VOICE_PRESETS.get(provider, VOICE_PRESETS["gemini"])
    return prov_map.get(gender, prov_map["male"])


def _mask_key(key: str) -> str:
    k = key.strip()
    if not k or k == "your_gemini_api_key_here":
        return ""
    if len(k) <= 8:
        return "••••"
    return f"{k[:4]}••••{k[-4:]}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Cloud AI defaults from .env
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    gemini_tts_voice: str = "Charon"

    # SimHub UDP bridge (0.0.0.0 accepts both local 127.0.0.1 and remote Gaming-PC / Docker SimHub plugins)
    telemetry_udp_host: str = "0.0.0.0"
    telemetry_udp_port: int = 20777
    simhub_feedback_port: int = 20778
    local_server_audio: bool = True

    # Backend HTTP server
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000

    # Post-lap pit radio
    pit_radio_enabled: bool = True
    pit_radio_language: str = "en"
    pit_radio_max_focus_corners: int = 2

    # Local storage
    data_dir: Path = PROJECT_ROOT / "data"

    # Runtime persisted AI & GT7 UDP configuration
    _ai_state: Optional[AISettingsState] = None
    _gt7_udp_state: Optional[GT7UDPSettingsState] = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "coach.db"

    @property
    def laps_dir(self) -> Path:
        return self.data_dir / "laps"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def tts_models_dir(self) -> Path:
        return self.models_dir / "tts"

    @property
    def car_images_dir(self) -> Path:
        return self.data_dir / "car_images"

    @property
    def ai_settings_path(self) -> Path:
        return self.data_dir / "ai_settings.json"

    @property
    def gt7_udp_settings_path(self) -> Path:
        return self.data_dir / "gt7_udp_settings.json"

    def get_gt7_udp_settings(self) -> GT7UDPSettingsState:
        cached = getattr(self, "_gt7_udp_state", None)
        if cached is not None:
            return cached
        state = GT7UDPSettingsState()
        if self.gt7_udp_settings_path.exists():
            try:
                raw = json.loads(self.gt7_udp_settings_path.read_text(encoding="utf-8"))
                merged = state.model_dump()
                merged.update({k: v for k, v in raw.items() if v is not None})
                state = GT7UDPSettingsState.model_validate(merged)
            except Exception as exc:
                logger.warning("Could not load %s: %s", self.gt7_udp_settings_path, exc)
        self._gt7_udp_state = state
        return state

    def update_gt7_udp_settings(self, patch: GT7UDPSettingsUpdate) -> GT7UDPSettingsState:
        current = self.get_gt7_udp_settings().model_dump()
        updates = patch.model_dump(exclude_none=True)
        for str_field in ("playstation_ip", "forward_host"):
            if str_field in updates:
                updates[str_field] = str(updates[str_field]).strip()
        for port_field in ("heartbeat_port", "listen_port", "forward_port"):
            if port_field in updates:
                val = int(updates[port_field])
                if val < 1024 or val > 65535:
                    raise ValueError(f"Ungültiger UDP-Port für {port_field}: {val} (erlaubt: 1024–65535)")
                updates[port_field] = val
        current.update(updates)
        new_state = GT7UDPSettingsState.model_validate(current)
        self._gt7_udp_state = new_state
        self.gt7_udp_settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.gt7_udp_settings_path.write_text(
            json.dumps(new_state.model_dump(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return new_state

    def get_ai_settings(self) -> AISettingsState:
        cached = getattr(self, "_ai_state", None)
        if cached is not None:
            return cached

        env_key = self.gemini_api_key.strip()
        if env_key == "your_gemini_api_key_here":
            env_key = ""

        state = AISettingsState(
            ai_provider="gemini",
            ai_api_key=env_key,
            ai_base_url="",
            ai_api_version="v1beta",
            ai_model=self.gemini_model,
            tts_provider="gemini",
            tts_model=self.gemini_tts_model,
            tts_voice_gender="male",
            tts_voice_name=self.gemini_tts_voice or "Charon",
            radio_effect_preset="gt3",
            radio_beep_enabled=True,
            pit_radio_enabled=self.pit_radio_enabled,
            pit_radio_max_focus_corners=self.pit_radio_max_focus_corners,
            language=normalize_language(self.pit_radio_language, default="en"),
        )

        if self.ai_settings_path.exists():
            try:
                raw = json.loads(self.ai_settings_path.read_text(encoding="utf-8"))
                merged = state.model_dump()
                merged.update({k: v for k, v in raw.items() if v is not None})
                # Keep env key if persisted file had empty key
                if not merged.get("ai_api_key") and env_key:
                    merged["ai_api_key"] = env_key
                state = AISettingsState.model_validate(merged)
            except Exception as exc:
                logger.warning("Could not load %s: %s", self.ai_settings_path, exc)

        self._ai_state = state
        return state

    def update_ai_settings(self, patch: AISettingsUpdate) -> AISettingsState:
        current = self.get_ai_settings().model_dump()
        updates = patch.model_dump(exclude_none=True)

        clear_tts_key = bool(updates.pop("clear_tts_api_key", False))

        # Validate custom base URLs against SSRF (scheme + link-local/metadata block)
        if "ai_base_url" in updates:
            updates["ai_base_url"] = validate_service_base_url(
                updates["ai_base_url"], field_name="ai_base_url"
            )
        if "tts_base_url" in updates:
            updates["tts_base_url"] = validate_service_base_url(
                updates["tts_base_url"], field_name="tts_base_url"
            )

        ai_key_supplied = bool((updates.get("ai_api_key") or "").strip())
        tts_key_supplied = bool((updates.get("tts_api_key") or "").strip())

        # Avoid overwriting saved API keys when user leaves password field empty
        for key_field in ("ai_api_key", "tts_api_key"):
            if key_field in updates and updates[key_field].strip() == "":
                updates.pop(key_field)

        # Prevent silent API-key exfiltration when switching base_url to a different host
        if "ai_base_url" in updates and not ai_key_supplied:
            old_origin = normalize_url_origin(current.get("ai_base_url", ""))
            new_origin = normalize_url_origin(updates["ai_base_url"])
            if new_origin != old_origin and new_origin:
                current["ai_api_key"] = ""

        if "tts_base_url" in updates and not tts_key_supplied:
            old_tts_origin = normalize_url_origin(current.get("tts_base_url", ""))
            new_tts_origin = normalize_url_origin(updates["tts_base_url"])
            if new_tts_origin != old_tts_origin and new_tts_origin:
                current["tts_api_key"] = ""

        if clear_tts_key and "tts_api_key" not in updates:
            updates["tts_api_key"] = ""

        current.update(updates)

        # Keep tts_voice_name synced with selected gender preset unless custom
        gender = current.get("tts_voice_gender", "male")
        tts_prov = current.get("tts_provider", "gemini")
        eff_lang = normalize_language(current.get("language"), default="en")
        if gender in ("male", "female"):
            current["tts_voice_name"] = resolve_voice_name(
                tts_prov, gender, current.get("tts_voice_name", ""), lang=eff_lang
            )

        new_state = AISettingsState.model_validate(current)
        self._ai_state = new_state

        # Keep legacy attributes synced for backwards compatibility
        self.gemini_api_key = new_state.ai_api_key
        self.gemini_model = new_state.ai_model
        self.gemini_tts_model = new_state.tts_model
        self.gemini_tts_voice = new_state.tts_voice_name
        self.pit_radio_enabled = new_state.pit_radio_enabled
        self.pit_radio_max_focus_corners = new_state.pit_radio_max_focus_corners
        self.pit_radio_language = new_state.language

        self.ai_settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.ai_settings_path.write_text(
            json.dumps(new_state.model_dump(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        chmod_private(self.ai_settings_path)
        return new_state

    def get_public_ai_settings(self) -> AISettingsPublic:
        st = self.get_ai_settings()
        return AISettingsPublic(
            ai_provider=st.ai_provider,
            ai_api_key_set=bool(st.ai_api_key.strip()),
            ai_api_key_preview=_mask_key(st.ai_api_key),
            ai_base_url=st.ai_base_url,
            ai_api_version=st.ai_api_version,
            ai_model=st.ai_model,
            tts_provider=st.tts_provider,
            tts_api_key_set=bool((st.tts_api_key or st.ai_api_key).strip()),
            tts_custom_api_key_set=bool(st.tts_api_key.strip()),
            tts_base_url=st.tts_base_url,
            tts_model=st.tts_model,
            tts_voice_gender=st.tts_voice_gender,
            tts_voice_name=resolve_voice_name(
                st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=st.language
            ),
            tts_speech_rate=st.tts_speech_rate,
            radio_effect_preset=st.radio_effect_preset,
            radio_beep_enabled=st.radio_beep_enabled,
            pit_radio_enabled=st.pit_radio_enabled,
            pit_radio_max_focus_corners=st.pit_radio_max_focus_corners,
            language=st.language,
            image_model=st.image_model,
            auto_generate_car_images=st.auto_generate_car_images,
        )

    def get_language(self, override: Optional[str] = None) -> Literal["de", "en"]:
        if override:
            return normalize_language(override, default=self.get_ai_settings().language)
        return self.get_ai_settings().language

    def has_valid_ai_key(self) -> bool:
        st = self.get_ai_settings()
        if st.ai_provider == "openai_compatible":
            base = st.ai_base_url.strip().lower()
            if base.startswith(("http://", "https://")):
                from urllib.parse import urlparse

                host = (urlparse(base).hostname or "").lower()
                if (
                    host in ("localhost", "127.0.0.1", "::1", "ollama", "llama-cpp")
                    or host.startswith(("10.", "192.168."))
                    or (
                        host.startswith("172.")
                        and len(host.split(".")) >= 2
                        and host.split(".")[1].isdigit()
                        and 16 <= int(host.split(".")[1]) <= 31
                    )
                    or host.endswith((".local", ".internal", ".lan", ".home"))
                ):
                    return True  # Local/LAN OpenAI-compatible server (Ollama / llama.cpp / LM Studio) needs no key
        return bool(st.ai_api_key.strip() and st.ai_api_key.strip() != "your_gemini_api_key_here")


settings = Settings()
