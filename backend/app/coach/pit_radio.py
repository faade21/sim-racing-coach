from __future__ import annotations

import io
import logging
import sys
import wave
from pathlib import Path
from typing import Optional

import httpx
import numpy as np
from scipy.signal import butter, sosfilt

from app.config import resolve_voice_name, settings

logger = logging.getLogger(__name__)


def _generate_radio_beep(
    freq_hz: float,
    duration_s: float,
    sample_rate: int,
    amplitude: float = 0.24,
) -> np.ndarray:
    n = int(sample_rate * duration_s)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    tone = np.sin(2.0 * np.pi * freq_hz * t)
    # Short fade-in/out envelope to prevent harsh clicks
    fade = min(int(sample_rate * 0.005), n // 4)
    if fade > 0:
        env = np.ones(n, dtype=np.float32)
        env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
        tone *= env
    return tone * amplitude


def _generate_squelch_burst(duration_s: float, sample_rate: int, level: float = 0.07) -> np.ndarray:
    rng = np.random.default_rng(1337)
    n = int(sample_rate * duration_s)
    noise = rng.normal(0.0, 1.0, size=n).astype(np.float32)
    sos = butter(3, [700.0, 3200.0], btype="bandpass", fs=sample_rate, output="sos")
    burst = sosfilt(sos, noise).astype(np.float32)
    env = np.linspace(1.0, 0.0, n, dtype=np.float32)
    return burst * env * level


def apply_pit_radio_dsp(
    pcm_i16: np.ndarray,
    sample_rate: int = 24000,
    preset: str = "gt3",
    beep_enabled: bool = True,
) -> np.ndarray:
    """
    Transforms studio TTS speech into authentic GT3 / F1 pit-radio audio:
    - Steep communications bandpass (no sub-bass, crisp mid presence)
    - Soft-clipping radio mic compression for cut-through clarity over engine noise
    - Subtle band-limited radio static floor
    - Optional signature Motorola/F1 start-chirp & end roger-beep + squelch tail
    """
    if pcm_i16.size < 64:
        return pcm_i16

    if preset == "off":
        return pcm_i16

    x = pcm_i16.astype(np.float32) / 32768.0
    nyq = sample_rate * 0.5

    if preset == "heavy":
        low_hz, high_hz = 420.0, min(2450.0, nyq - 200.0)
        drive = 3.8
        noise_level = 0.022
        wet = 1.0
    else:  # "gt3" balanced authentic motorsport radio
        low_hz, high_hz = 340.0, min(2950.0, nyq - 200.0)
        drive = 2.4
        noise_level = 0.011
        wet = 0.94

    # 1. Normalize input RMS before saturation so loudness is consistent across laps
    rms = float(np.sqrt(np.mean(x * x))) + 1e-6
    x_norm = x * (0.18 / rms)

    # 2. Steep communications bandpass (removes warm bass & airy highs like real VHF/UHF radio)
    sos_bp = butter(4, [low_hz, high_hz], btype="bandpass", fs=sample_rate, output="sos")
    bp = sosfilt(sos_bp, x_norm).astype(np.float32)

    # 3. Mid-presence boost (~1.4 kHz) + soft-clipping radio compressor
    sat = np.tanh(bp * drive) / np.tanh(drive)
    processed = wet * sat + (1.0 - wet) * x_norm

    # Re-filter post-saturation harmonics back into radio bandwidth
    processed = sosfilt(sos_bp, processed).astype(np.float32)

    # 4. Subtle band-limited radio carrier static only during transmission
    rng = np.random.default_rng(42)
    static_raw = rng.normal(0.0, 1.0, size=processed.size).astype(np.float32)
    static_bp = sosfilt(sos_bp, static_raw).astype(np.float32)
    processed = processed + static_bp * noise_level

    # Peak normalize voice body cleanly
    peak = float(np.max(np.abs(processed))) or 1.0
    processed = processed * (0.86 / peak)

    # 5. Add signature pit-radio open chirp & closing roger-beep + squelch
    if beep_enabled:
        gap_short = np.zeros(int(sample_rate * 0.035), dtype=np.float32)
        gap_tiny = np.zeros(int(sample_rate * 0.012), dtype=np.float32)
        start_chirp = np.concatenate(
            [
                _generate_radio_beep(1180.0, 0.032, sample_rate, amplitude=0.20),
                gap_tiny,
                _generate_radio_beep(1480.0, 0.028, sample_rate, amplitude=0.18),
                gap_short,
            ]
        )
        end_roger = np.concatenate(
            [
                gap_short,
                _generate_radio_beep(880.0, 0.048, sample_rate, amplitude=0.20),
                _generate_squelch_burst(0.055, sample_rate, level=0.09),
            ]
        )
        processed = np.concatenate([start_chirp, processed, end_roger])

    return np.clip(processed * 32767.0, -32768, 32767).astype(np.int16)


def _decode_audio_to_mono_pcm(raw: bytes, mime: str, default_sr: int = 24000) -> tuple[np.ndarray, int]:
    if "wav" in mime or raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(frames, dtype=np.int16)
            if channels > 1:
                pcm = pcm.reshape(-1, channels).mean(axis=1).astype(np.int16)
            return pcm, sr
    return np.frombuffer(raw, dtype=np.int16), default_sr


def _save_wav(path: Path, pcm: np.ndarray, sample_rate: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


class PitRadioService:
    """
    Post-lap pit radio service supporting Gemini Cloud TTS & OpenAI-compatible TTS
    with consistent male/female voice anchoring and authentic motorsport radio DSP.
    """

    def _synthesize_openai_compatible(self, text: str, voice: str) -> Optional[tuple[bytes, str]]:
        st = settings.get_ai_settings()
        api_key = (st.tts_api_key or st.ai_api_key).strip()
        base = (st.tts_base_url.strip() or st.ai_base_url.strip() or "https://api.openai.com/v1").rstrip("/")
        url = base if base.endswith("/audio/speech") else f"{base}/audio/speech"

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": st.tts_model or "tts-1",
            "voice": voice,
            "input": text,
            "response_format": "wav",
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.content, "audio/wav"

    def _synthesize_gemini(self, text: str, voice: str) -> Optional[tuple[bytes, str]]:
        st = settings.get_ai_settings()
        api_key = (st.tts_api_key or st.ai_api_key).strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            return None

        from google import genai
        from google.genai import types

        http_opts: dict[str, str] = {"api_version": "v1beta"}
        custom_base = (st.tts_base_url or st.ai_base_url).strip()
        if custom_base:
            http_opts["base_url"] = custom_base.rstrip("/")

        client = genai.Client(api_key=api_key, http_options=http_opts)

        # Pass ONLY the exact spoken text so Gemini TTS never reads instructions aloud
        spoken_text = text.strip()

        candidates = [
            st.tts_model,
            "gemini-2.5-flash-preview-tts",
            "gemini-3.8-flash-lite-tts",
        ]
        seen: set[str] = set()
        models_to_try = [m for m in candidates if m and not (m in seen or seen.add(m))]

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=spoken_text,
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=voice
                                )
                            )
                        ),
                    ),
                )
                parts = response.candidates[0].content.parts
                for part in parts:
                    inline = getattr(part, "inline_data", None)
                    if inline and inline.data:
                        return inline.data, (inline.mime_type or "").lower()
            except Exception as exc:
                logger.warning("Gemini TTS failed with model %s (voice=%s): %s", model_name, voice, exc)
        return None

    def synthesize_radio_wav(self, text: str, filename_stem: str) -> Optional[Path]:
        if not text.strip():
            return None

        st = settings.get_ai_settings()
        voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name)

        try:
            if st.tts_provider == "openai_compatible":
                result = self._synthesize_openai_compatible(text, voice)
            else:
                result = self._synthesize_gemini(text, voice)

            if result is None:
                return None

            raw_bytes, mime = result
            pcm, sr = _decode_audio_to_mono_pcm(raw_bytes, mime, default_sr=24000)
            processed = apply_pit_radio_dsp(
                pcm,
                sample_rate=sr,
                preset=st.radio_effect_preset,
                beep_enabled=st.radio_beep_enabled,
            )
            out_path = settings.audio_dir / f"{filename_stem}.wav"
            return _save_wav(out_path, processed, sr)
        except Exception as exc:
            logger.warning("Pit radio synthesis failed: %s", exc)
            return None

    @staticmethod
    def play_wav_locally(wav_path: Path) -> bool:
        if not wav_path.exists():
            return False
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
                return True
            except Exception as exc:
                logger.warning("Local Windows audio playback failed: %s", exc)
        return False
