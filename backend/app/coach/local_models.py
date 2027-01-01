from __future__ import annotations

import gc
import io
import json
import logging
import os
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class _LoadedEntry:
    model: Any
    last_used_mono: float
    timer: Optional[threading.Timer] = None


class LocalModelManager:
    """
    Generic lazy-loading & auto-unloading manager for local AI models (Piper TTS now,
    faster-whisper STT next). Keeps 24/7 NAS / Docker RAM free when the driver is off-track
    while delivering instant inference while active.
    """

    def __init__(self, idle_timeout_s: float = 300.0) -> None:
        self.idle_timeout_s = max(5.0, float(idle_timeout_s))
        self._lock = threading.RLock()
        self._loaded: dict[str, _LoadedEntry] = {}

    def get_or_load(self, key: str, loader: Callable[[], Any]) -> Any:
        with self._lock:
            entry = self._loaded.get(key)
            if entry is not None:
                entry.last_used_mono = time.monotonic()
                self._reschedule_timer_locked(key, entry)
                return entry.model

        # Load outside the lock so concurrent status queries stay responsive
        model = loader()

        with self._lock:
            existing = self._loaded.get(key)
            if existing is not None:
                existing.last_used_mono = time.monotonic()
                self._reschedule_timer_locked(key, existing)
                return existing.model
            entry = _LoadedEntry(model=model, last_used_mono=time.monotonic())
            self._loaded[key] = entry
            self._reschedule_timer_locked(key, entry)
            return model

    def _reschedule_timer_locked(self, key: str, entry: _LoadedEntry) -> None:
        if entry.timer is not None:
            entry.timer.cancel()
        t = threading.Timer(self.idle_timeout_s, self._on_idle_timeout, args=(key,))
        t.daemon = True
        t.start()
        entry.timer = t

    def _on_idle_timeout(self, key: str) -> None:
        with self._lock:
            entry = self._loaded.get(key)
            if entry is None:
                return
            elapsed = time.monotonic() - entry.last_used_mono
            if elapsed + 0.25 < self.idle_timeout_s:
                self._reschedule_timer_locked(key, entry)
                return
            self._unload_locked(key)
            logger.info("Unloaded idle local model '%s' after %.0fs inactivity.", key, elapsed)

    def _unload_locked(self, key: str) -> bool:
        entry = self._loaded.pop(key, None)
        if entry is None:
            return False
        if entry.timer is not None:
            entry.timer.cancel()
        del entry.model
        gc.collect()
        return True

    def unload(self, key: str) -> bool:
        with self._lock:
            return self._unload_locked(key)

    def unload_all(self) -> int:
        with self._lock:
            keys = list(self._loaded.keys())
            count = 0
            for k in keys:
                if self._unload_locked(k):
                    count += 1
            return count

    def is_loaded(self, key: str) -> bool:
        with self._lock:
            return key in self._loaded

    def loaded_keys(self) -> list[str]:
        with self._lock:
            return list(self._loaded.keys())


def _import_piper():
    """Imports PiperVoice + download_voice + SynthesisConfig from piper_tts (with piper 1.x fallback)."""
    try:
        from piper_tts.config import SynthesisConfig
        from piper_tts.download_voices import download_voice
        from piper_tts.voice import PiperVoice

        return PiperVoice, download_voice, SynthesisConfig
    except ImportError:
        from piper.download_voices import download_voice  # type: ignore[no-redef]
        from piper.voice import PiperVoice  # type: ignore[no-redef]

        try:
            from piper.config import SynthesisConfig  # type: ignore[no-redef]
        except Exception:
            SynthesisConfig = None  # type: ignore[assignment]
        return PiperVoice, download_voice, SynthesisConfig


class PiperTTSManager:
    """
    Manages offline Piper ONNX voice models stored persistently under `data/models/tts/`.
    - Downloads once (triggered on startup or voice switch)
    - Loads on demand into RAM and auto-unloads after idle timeout via LocalModelManager
    """

    def __init__(self, model_manager: Optional[LocalModelManager] = None) -> None:
        self.models = model_manager or LocalModelManager(idle_timeout_s=300.0)
        self._dl_lock = threading.Lock()
        self._downloading: set[str] = set()
        self._last_error: dict[str, str] = {}

    @staticmethod
    def is_available() -> bool:
        try:
            _import_piper()
            return True
        except Exception:
            return False

    @staticmethod
    def model_paths(voice_name: str) -> tuple[Path, Path]:
        base = settings.tts_models_dir
        onnx_path = base / f"{voice_name}.onnx"
        cfg_path = base / f"{voice_name}.onnx.json"
        return onnx_path, cfg_path

    def is_downloaded(self, voice_name: str) -> bool:
        onnx_path, cfg_path = self.model_paths(voice_name)
        return (
            onnx_path.exists()
            and cfg_path.exists()
            and onnx_path.stat().st_size > 10_000
            and cfg_path.stat().st_size > 50
        )

    def ensure_downloaded(self, voice_name: str) -> bool:
        voice = (voice_name or "").strip()
        if not voice:
            return False
        if self.is_downloaded(voice):
            self._last_error.pop(voice, None)
            return True

        with self._dl_lock:
            if self.is_downloaded(voice):
                self._last_error.pop(voice, None)
                return True
            self._downloading.add(voice)
            self._last_error.pop(voice, None)
            try:
                _, download_voice, _ = _import_piper()
                target_dir = settings.tts_models_dir
                target_dir.mkdir(parents=True, exist_ok=True)
                logger.info("Downloading Piper voice '%s' to %s ...", voice, target_dir)
                download_voice(voice, target_dir)
                ok = self.is_downloaded(voice)
                if ok:
                    logger.info("Piper voice '%s' downloaded and ready.", voice)
                else:
                    self._last_error[voice] = f"Voice files missing after download for '{voice}'"
                return ok
            except Exception as exc:
                self._last_error[voice] = str(exc)
                logger.warning("Failed to download Piper voice '%s': %s", voice, exc)
                return False
            finally:
                self._downloading.discard(voice)

    def synthesize_wav_bytes(
        self,
        text: str,
        voice_name: str,
        *,
        length_scale: float = 0.87,
    ) -> Optional[tuple[bytes, str]]:
        cleaned = (text or "").strip()
        voice = (voice_name or "").strip()
        if not cleaned or not voice:
            return None
        if not self.ensure_downloaded(voice):
            return None

        onnx_path, cfg_path = self.model_paths(voice)
        key = f"tts:{voice}"

        def _load() -> Any:
            PiperVoice, _, _ = _import_piper()
            logger.info("Loading Piper voice '%s' into RAM (CPU ONNX)...", voice)
            try:
                import onnxruntime

                try:
                    from piper_tts.config import PiperConfig
                    from piper_tts.voice import ESPEAK_DATA_DIR
                except ImportError:
                    from piper.config import PiperConfig  # type: ignore[no-redef]
                    from piper.voice import ESPEAK_DATA_DIR  # type: ignore[no-redef]

                with open(cfg_path, "r", encoding="utf-8") as cf:
                    cfg_dict = json.load(cf)

                # Explicit thread counts prevent onnxruntime pthread_setaffinity_np errors in LXC/Docker
                sess_opts = onnxruntime.SessionOptions()
                sess_opts.intra_op_num_threads = max(1, min(2, os.cpu_count() or 2))
                sess_opts.inter_op_num_threads = 1
                session = onnxruntime.InferenceSession(
                    str(onnx_path),
                    sess_options=sess_opts,
                    providers=["CPUExecutionProvider"],
                )
                return PiperVoice(
                    config=PiperConfig.from_dict(cfg_dict),
                    session=session,
                    espeak_data_dir=Path(ESPEAK_DATA_DIR),
                    download_dir=settings.tts_models_dir,
                )
            except Exception as exc:
                logger.debug("Falling back to default PiperVoice.load for '%s': %s", voice, exc)
                return PiperVoice.load(str(onnx_path), config_path=str(cfg_path), use_cuda=False)

        try:
            piper_voice = self.models.get_or_load(key, _load)
            _, _, SynthesisConfig = _import_piper()
            syn_cfg = (
                SynthesisConfig(
                    length_scale=max(0.65, min(1.25, float(length_scale))),
                    noise_scale=0.72,
                    noise_w_scale=0.85,
                    sentence_silence=0.15,
                )
                if SynthesisConfig is not None
                else None
            )
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                if syn_cfg is not None:
                    piper_voice.synthesize_wav(cleaned, wf, syn_config=syn_cfg)
                else:
                    piper_voice.synthesize_wav(cleaned, wf)
            raw = buf.getvalue()
            if len(raw) <= 44:
                return None
            return raw, "audio/wav"
        except Exception as exc:
            self._last_error[voice] = str(exc)
            logger.warning("Local Piper TTS synthesis failed for '%s': %s", voice, exc)
            return None

    def get_status(self, voice_name: str) -> dict[str, Any]:
        voice = (voice_name or "").strip()
        available = self.is_available()
        downloading = voice in self._downloading
        downloaded = self.is_downloaded(voice) if voice else False
        loaded = self.models.is_loaded(f"tts:{voice}") if voice else False
        err = self._last_error.get(voice, "")

        if not available:
            status = "unavailable"
        elif downloading:
            status = "downloading"
        elif loaded:
            status = "loaded"
        elif downloaded:
            status = "ready"
        elif err:
            status = "error"
        else:
            status = "not_downloaded"

        return {
            "available": available,
            "voice": voice,
            "downloaded": downloaded,
            "loaded": loaded,
            "downloading": downloading,
            "status": status,
            "last_error": err,
            "models_dir": str(settings.tts_models_dir),
        }
