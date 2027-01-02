from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import re
import sys
import time
import wave
from pathlib import Path
from typing import Optional

import httpx
import numpy as np
from scipy.signal import butter, sosfilt

from app.coach.local_models import PiperTTSManager
from app.config import resolve_voice_name, settings

logger = logging.getLogger(__name__)


_DE_ORDINAL_STEMS: dict[int, str] = {
    1: "erst",
    2: "zweit",
    3: "dritt",
    4: "viert",
    5: "fünft",
    6: "sechst",
    7: "siebt",
    8: "acht",
    9: "neunt",
    10: "zehnt",
    11: "elft",
    12: "zwölft",
    13: "dreizehnt",
    14: "vierzehnt",
    15: "fünfzehnt",
    16: "sechzehnt",
    17: "siebzehnt",
    18: "achtzehnt",
    19: "neunzehnt",
    20: "zwanzigst",
}


def _de_ordinal(n: int, suffix: str) -> Optional[str]:
    stem = _DE_ORDINAL_STEMS.get(n)
    return f"{stem}{suffix}" if stem else None


def _de_decimal_spoken(whole: str, frac: str) -> str:
    """Spell out German decimals with explicit 'Komma' so Chirp 3 HD & Piper never drop it."""
    frac_spoken = " ".join(frac) if (len(frac) > 1 and frac.startswith("0")) else frac
    return f"{whole} Komma {frac_spoken}"


def _fmt_spoken_number(raw_num: str, is_de: bool, max_decimals: int = 2) -> str:
    """Format numeric strings cleanly for TTS (round 3-decimal telemetry values, spell 'Komma' in German)."""
    norm = raw_num.replace(",", ".")
    try:
        val = float(norm)
    except ValueError:
        return raw_num
    if "." in norm:
        dec_len = len(norm.split(".", 1)[1])
        if dec_len > max_decimals:
            formatted = f"{val:.{max_decimals}f}".rstrip("0").rstrip(".")
        else:
            formatted = norm.rstrip("0").rstrip(".") if dec_len > 1 and norm.endswith("0") else norm
    else:
        formatted = str(int(val))
    if is_de and "." in formatted:
        whole, frac = formatted.split(".", 1)
        return _de_decimal_spoken(whole, frac)
    return formatted


def normalize_speech_text(text: str, lang: str = "en") -> str:
    """
    Normalize telemetry abbreviations and decimal punctuation for natural TTS pronunciation
    (especially important for Google Cloud TTS Chirp 3 HD & local Piper ONNX which read text literally).
    Example (DE): '+0.658s in T1, 12m später bremsen, 2.4L Sprit'
               -> 'plus 0,66 Sekunden in T1, 12 Meter später bremsen, 2,4 Liter Sprit'
    """
    if not text:
        return text

    is_de = lang.strip().lower().startswith("de")
    out = text.strip()

    # 0. Expand common motorsport/coach abbreviations cleanly (drop awkward colons like "Ref: 0.84s")
    if is_de:
        out = re.sub(r"\bRef\s*[:.]\s*", "Referenz ", out, flags=re.IGNORECASE)
        out = re.sub(r"\bRef\b", "Referenz", out, flags=re.IGNORECASE)
        out = re.sub(r"\bvs(?:\.(?=\s|$)|\b)", "gegenüber", out, flags=re.IGNORECASE)
        out = re.sub(r"\bca\.(?=\s|\d)", "circa", out, flags=re.IGNORECASE)
        out = re.sub(r"\bSek\.(?=\s|$|[,.!?])", "Sekunden", out, flags=re.IGNORECASE)
        out = re.sub(r"\bMin\.(?=\s|$|[,.!?])", "Minuten", out, flags=re.IGNORECASE)
        out = re.sub(r"\bL\s*/\s*R(?:unde)?\b", "Liter pro Runde", out, flags=re.IGNORECASE)
    else:
        out = re.sub(r"\bRef\s*[:.]\s*", "reference ", out, flags=re.IGNORECASE)
        out = re.sub(r"\bRef\b", "reference", out, flags=re.IGNORECASE)
        out = re.sub(r"\bvs(?:\.(?=\s|$)|\b)", "versus", out, flags=re.IGNORECASE)
        out = re.sub(r"\bL\s*/\s*lap\b", "liters per lap", out, flags=re.IGNORECASE)

    # 1. Numeric ranges like "15-20", "15–20", "2-3 Runden", "10-15m" -> "15 bis 20" / "15 to 20"
    range_word = "bis" if is_de else "to"
    out = re.sub(
        r"(?<![A-Za-z0-9:])(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)",
        rf"\1 {range_word} \2",
        out,
    )

    # 2. Lap times like "1:48.520" -> "1 Minute 48 Komma 52" / "1 minute 48.52"
    def _repl_laptime(m: re.Match[str]) -> str:
        mins = int(m.group(1))
        secs = _fmt_spoken_number(m.group(2), is_de, max_decimals=2)
        if is_de:
            unit = "Minute" if mins == 1 else "Minuten"
        else:
            unit = "minute" if mins == 1 else "minutes"
        return f"{mins} {unit} {secs}"

    out = re.sub(r"\b(\d{1,2}):(\d{2}\.\d{1,3})\b", _repl_laptime, out)

    # 3. Signed/unsigned seconds like "+0.658s", "-0.24s", "−0.24s", "1.5 s"
    def _repl_seconds(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        num_str = _fmt_spoken_number(m.group(2), is_de, max_decimals=2)
        prefix = "plus " if sign == "+" else ("minus " if sign in ("-", "−") else "")
        try:
            is_one = abs(float(m.group(2).replace(",", ".")) - 1.0) < 1e-6
        except ValueError:
            is_one = False
        if is_de:
            unit = "Sekunde" if is_one else "Sekunden"
        else:
            unit = "second" if is_one else "seconds"
        return f"{prefix}{num_str} {unit}"

    out = re.sub(r"(?<![A-Za-z0-9:])([+\-−])?(\d+(?:[.,]\d+)?)\s*s(?![A-Za-z/])", _repl_seconds, out)

    # 4. Meters like "12m", "15 m" (avoid matching "km/h", "min", "ms")
    def _repl_meters(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        num_str = _fmt_spoken_number(m.group(2), is_de, max_decimals=1)
        prefix = "plus " if sign == "+" else ("minus " if sign in ("-", "−") else "")
        try:
            is_one = abs(float(m.group(2).replace(",", ".")) - 1.0) < 1e-6
        except ValueError:
            is_one = False
        unit = "Meter" if is_de else ("meter" if is_one else "meters")
        return f"{prefix}{num_str} {unit}"

    out = re.sub(r"(?<![A-Za-z0-9:])([+\-−])?(\d+(?:[.,]\d+)?)\s*m(?![A-Za-z/])", _repl_meters, out)

    # 5. Liters like "2.4L", "18.5 l"
    def _repl_liters(m: re.Match[str]) -> str:
        num_str = _fmt_spoken_number(m.group(1), is_de, max_decimals=1)
        try:
            is_one = abs(float(m.group(1).replace(",", ".")) - 1.0) < 1e-6
        except ValueError:
            is_one = False
        unit = "Liter" if is_de else ("liter" if is_one else "liters")
        return f"{num_str} {unit}"

    out = re.sub(r"(?<![A-Za-z0-9:])(\d+(?:[.,]\d+)?)\s*[lL](?![A-Za-z/])", _repl_liters, out)

    # 6. Standalone signed numbers (ASCII '-' and Unicode minus '−', e.g. "+0.4 Sekunden", "−15%")
    out = re.sub(r"(?<!\w)\+(\d+(?:[.,]\d+)?)", r"plus \1", out)
    out = re.sub(r"(?:(?<=^)|(?<=[\s(\[]))[\-−](\d+(?:[.,]\d+)?)", r"minus \1", out)

    # 7. Spaced dashes (" - ", " – ", " — ") -> clean comma pause so TTS never reads "minus"
    out = re.sub(r"\s+[-–—]\s+", ", ", out)

    # 8. German explicit 'Komma' for any remaining decimal numbers (e.g. "2.4 Sekunden", "44,5", "27.3 PSI")
    if is_de:
        def _repl_de_dec(m: re.Match[str]) -> str:
            whole, sep, frac = m.group(1), m.group(2), m.group(3)
            # Keep German thousands separators like "1.000" intact
            if sep == "." and whole != "0" and len(frac) == 3 and frac == "000":
                return m.group(0)
            return _de_decimal_spoken(whole, frac)

        out = re.sub(r"\b(\d+)([.,])(\d+)\b", _repl_de_dec, out)

        # 9. German ordinals like "im 5. Gang" -> "im fünften Gang", "in der 3. Kurve" -> "in der dritten Kurve"
        #    (carefully avoids touching sentence-ending numbers like "Runde 5. Weiter so!")
        def _repl_ord_en(m: re.Match[str]) -> str:
            word = _de_ordinal(int(m.group(2)), "en")
            return f"{m.group(1)} {word} " if word else m.group(0)

        out = re.sub(
            r"\b((?:in|nach|vor|ab|auf|mit|bei|aus|zu)\s+der|im|am|zum|vom|beim|zur|dem|den|einem|einen)\s+(\d{1,2})\.\s+(?=[A-Za-zÄÖÜäöüß])",
            _repl_ord_en,
            out,
            flags=re.IGNORECASE,
        )

        def _repl_ord_e(m: re.Match[str]) -> str:
            word = _de_ordinal(int(m.group(2)), "e")
            return f"{m.group(1)} {word} " if word else m.group(0)

        out = re.sub(
            r"\b(die|der|das|eine|diese|jede)\s+(\d{1,2})\.\s+(?=[A-Za-zÄÖÜäöüß])",
            _repl_ord_e,
            out,
            flags=re.IGNORECASE,
        )

        def _repl_ord_bare(m: re.Match[str]) -> str:
            n = int(m.group(1))
            noun = m.group(2)
            fem_nouns = {"runde", "kurve", "schikane", "gerade"}
            suffix = "e" if noun.lower() in fem_nouns else "er"
            word = _de_ordinal(n, suffix)
            return f"{word} {noun}" if word else m.group(0)

        out = re.sub(
            r"\b(\d{1,2})\.\s+(Gang|Kurve|Runde|Sektor|Platz|Stint|Stopp|Versuch|Schikane|Gerade)\b",
            _repl_ord_bare,
            out,
            flags=re.IGNORECASE,
        )

    return out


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
    Post-lap pit radio service supporting Local Piper (offline CPU ONNX),
    Gemini Cloud TTS & OpenAI-compatible TTS with consistent male/female voice
    anchoring, authentic motorsport radio DSP, and automatic local fallback
    if Cloud TTS hits quota/offline errors.
    """

    def __init__(self) -> None:
        self.last_tts_backend: str = ""
        self.last_gemini_model: str = ""
        self._gemini_model_cooldown_until: dict[str, float] = {}
        self.piper = PiperTTSManager()

    def _synthesize_local_piper(self, text: str, voice: str) -> Optional[tuple[bytes, str]]:
        if not self.piper.is_available():
            return None
        rate_map = {"normal": 1.0, "brisk": 0.87, "fast": 0.80}
        st = settings.get_ai_settings()
        length_scale = rate_map.get(st.tts_speech_rate, 0.87)
        return self.piper.synthesize_wav_bytes(text, voice, length_scale=length_scale)

    def ensure_active_local_voice_downloaded(self, lang: Optional[str] = None) -> bool:
        """Background-safe helper to pre-download the configured Piper voice on startup or voice change."""
        if not self.piper.is_available():
            return False
        st = settings.get_ai_settings()
        eff_lang = settings.get_language(lang)
        voice = resolve_voice_name("local_piper", st.tts_voice_gender, st.tts_voice_name, lang=eff_lang)
        return self.piper.ensure_downloaded(voice)

    def get_local_tts_status(self, lang: Optional[str] = None) -> dict:
        st = settings.get_ai_settings()
        eff_lang = settings.get_language(lang)
        voice = resolve_voice_name("local_piper", st.tts_voice_gender, st.tts_voice_name, lang=eff_lang)
        return self.piper.get_status(voice)

    def _synthesize_windows_sapi_fallback(
        self, text: str, gender: str, lang: str = "en"
    ) -> Optional[tuple[bytes, str]]:
        """Offline/Quota-safe local Windows TTS fallback routed through the same GT3 radio DSP."""
        if sys.platform != "win32":
            return None
        import base64
        import subprocess
        import tempfile

        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_path = Path(tf.name)
            b64_text = base64.b64encode(text.strip().encode("utf-8")).decode("ascii")
            want_female = "1" if gender == "female" else "0"
            culture_prefix = "de*" if lang == "de" else "en*"
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$voices = $s.GetInstalledVoices() | Where-Object { $_.Enabled }; "
                f"$matched = $voices | Where-Object {{ $_.VoiceInfo.Culture.Name -like '{culture_prefix}' }}; "
                f"$wantF = ({want_female} -eq 1); "
                "$pick = $null; "
                "if ($matched) { "
                "  $pick = $matched | Where-Object { if ($wantF) { $_.VoiceInfo.Gender -eq 'Female' } else { $_.VoiceInfo.Gender -eq 'Male' } } | Select-Object -First 1; "
                "  if (-not $pick) { $pick = $matched | Select-Object -First 1 } "
                "} "
                "if ($pick) { $s.SelectVoice($pick.VoiceInfo.Name) }; "
                "$s.Rate = 1; "
                "$s.SetOutputToWaveFile($env:SRC_TTS_OUT_PATH); "
                f"$txt = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{b64_text}')); "
                "$s.Speak($txt); "
                "$s.Dispose();"
            )
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            ps_env = os.environ.copy()
            ps_env["SRC_TTS_OUT_PATH"] = str(tmp_path)
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True,
                timeout=12,
                env=ps_env,
                creationflags=creation_flags,
            )
            if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 100:
                return tmp_path.read_bytes(), "audio/wav"
        except Exception as exc:
            logger.warning("Local Windows TTS fallback failed: %s", exc)
        finally:
            if tmp_path and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        return None

    def _resolve_tts_api_key(self, st, target_base_url: str) -> str:
        """
        Returns the API key to send for TTS requests.
        Only falls back to ai_api_key when no separate TTS base URL points to a different host,
        preventing accidental key exfiltration to a different TTS origin.
        """
        from app.config import normalize_url_origin

        if st.tts_api_key.strip():
            return st.tts_api_key.strip()
        if not st.tts_base_url.strip():
            return st.ai_api_key.strip()
        if normalize_url_origin(target_base_url) == normalize_url_origin(st.ai_base_url):
            return st.ai_api_key.strip()
        return ""

    def _synthesize_openai_compatible(self, text: str, voice: str) -> Optional[tuple[bytes, str]]:
        from app.config import validate_service_base_url

        st = settings.get_ai_settings()
        raw_base = st.tts_base_url.strip() or st.ai_base_url.strip()
        safe_base = validate_service_base_url(raw_base, field_name="tts_base_url")
        base = safe_base or "https://api.openai.com/v1"
        url = base if base.endswith("/audio/speech") else f"{base}/audio/speech"
        api_key = self._resolve_tts_api_key(st, base)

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

    def _synthesize_google_cloud_tts(
        self, text: str, voice: str, lang: str = "en"
    ) -> Optional[tuple[bytes, str]]:
        """Google Cloud Text-to-Speech v1 REST API (Chirp 3 HD / Neural2 / WaveNet).
        1M chars/month free for Chirp 3 HD & Neural2 with no 100-RPD daily cap."""
        from app.config import validate_service_base_url

        st = settings.get_ai_settings()
        custom_base = validate_service_base_url(st.tts_base_url, field_name="tts_base_url")
        if custom_base:
            url = custom_base if custom_base.endswith(":synthesize") else f"{custom_base}/v1/text:synthesize"
        else:
            url = "https://texttospeech.googleapis.com/v1/text:synthesize"

        api_key = self._resolve_tts_api_key(st, custom_base or url)
        if not api_key or api_key == "your_gemini_api_key_here":
            return None

        # Infer BCP-47 languageCode from voice prefix (e.g. "de-DE-Chirp3-HD-Charon" -> "de-DE")
        parts = voice.split("-")
        if len(parts) >= 2 and len(parts[0]) == 2 and len(parts[1]) == 2:
            lang_code = f"{parts[0].lower()}-{parts[1].upper()}"
        else:
            lang_code = "de-DE" if lang == "de" else "en-US"

        payload = {
            "input": {"text": text.strip()},
            "voice": {
                "languageCode": lang_code,
                "name": voice,
            },
            "audioConfig": {
                "audioEncoding": "LINEAR16",
                "sampleRateHertz": 24000,
            },
        }
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "X-Goog-Api-Key": api_key,
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "Google Cloud TTS failed (HTTP %s, voice=%s): %s",
                    resp.status_code,
                    voice,
                    resp.text[:300],
                )
                return None
            data = resp.json()
            audio_b64 = data.get("audioContent")
            if not audio_b64:
                return None
            return base64.b64decode(audio_b64), "audio/wav"

    def _synthesize_gemini(self, text: str, voice: str) -> Optional[tuple[bytes, str]]:
        from app.config import validate_service_base_url

        st = settings.get_ai_settings()
        raw_base = (st.tts_base_url or st.ai_base_url).strip()
        safe_base = validate_service_base_url(raw_base, field_name="tts_base_url")
        api_key = self._resolve_tts_api_key(st, safe_base)
        if not api_key or api_key == "your_gemini_api_key_here":
            return None

        from google import genai
        from google.genai import types

        http_opts: dict[str, str] = {"api_version": "v1beta"}
        if safe_base:
            http_opts["base_url"] = safe_base

        client = genai.Client(api_key=api_key, http_options=http_opts)

        # Pass ONLY the exact spoken text so Gemini TTS never reads instructions aloud
        spoken_text = text.strip()

        model_name = (st.tts_model or "gemini-3.8-flash-lite-tts").strip()
        now = time.monotonic()
        cooldown_until = self._gemini_model_cooldown_until.get(model_name, 0.0)
        if now < cooldown_until:
            logger.info(
                "Skipping Gemini TTS model %s (429 cooldown active for %.0fs more).",
                model_name,
                cooldown_until - now,
            )
            return None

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
                    self.last_gemini_model = model_name
                    return inline.data, (inline.mime_type or "").lower()
        except Exception as exc:
            err_str = str(exc)
            err_upper = err_str.upper()
            if "429" in err_str or "RESOURCE_EXHAUSTED" in err_upper:
                is_daily = any(k in err_upper for k in ("PERDAY", "DAILY", "RPD"))
                cooldown_s = 1800.0 if is_daily else 300.0
                self._gemini_model_cooldown_until[model_name] = time.monotonic() + cooldown_s
                logger.warning(
                    "Gemini TTS rate-limited on %s (voice=%s); cooling down for %.0fs: %s",
                    model_name,
                    voice,
                    cooldown_s,
                    exc,
                )
            else:
                logger.warning("Gemini TTS failed with model %s (voice=%s): %s", model_name, voice, exc)
        return None

    def synthesize_radio_wav(
        self, text: str, filename_stem: str, lang: Optional[str] = None
    ) -> Optional[Path]:
        clean_text = text.strip()
        if not clean_text:
            return None

        st = settings.get_ai_settings()
        eff_lang = settings.get_language(lang)
        voice = resolve_voice_name(st.tts_provider, st.tts_voice_gender, st.tts_voice_name, lang=eff_lang)
        spoken_text = normalize_speech_text(clean_text, eff_lang)

        cache_sig = "|".join(
            [
                spoken_text,
                st.tts_provider,
                st.tts_model,
                voice,
                eff_lang,
                st.radio_effect_preset,
                str(int(st.radio_beep_enabled)),
                st.tts_speech_rate,
            ]
        )
        cache_hash = hashlib.sha256(cache_sig.encode("utf-8")).hexdigest()[:20]
        cache_path = settings.audio_dir / f"cache_{cache_hash}.wav"
        if cache_path.exists() and cache_path.stat().st_size > 44:
            self.last_tts_backend = "cache"
            return cache_path

        try:
            result: Optional[tuple[bytes, str]] = None
            backend_used = ""
            if st.tts_provider == "local_piper":
                result = self._synthesize_local_piper(spoken_text, voice)
                if result is not None:
                    backend_used = "local_piper"
            elif st.tts_provider == "google_cloud_tts":
                try:
                    result = self._synthesize_google_cloud_tts(spoken_text, voice, lang=eff_lang)
                    if result is not None:
                        backend_used = "google_cloud_tts"
                except Exception as exc:
                    logger.warning("Google Cloud TTS failed, trying local fallback: %s", exc)
            elif st.tts_provider == "openai_compatible":
                try:
                    result = self._synthesize_openai_compatible(spoken_text, voice)
                    if result is not None:
                        backend_used = "openai"
                except Exception as exc:
                    logger.warning("OpenAI-compatible TTS failed, trying local fallback: %s", exc)
            else:
                result = self._synthesize_gemini(spoken_text, voice)
                if result is not None:
                    backend_used = "gemini"

            # Automatic offline Piper fallback (e.g. if Gemini hits 429 daily TTS quota on Linux/Docker!)
            if result is None and st.tts_provider != "local_piper" and self.piper.is_available():
                fallback_voice = resolve_voice_name(
                    "local_piper", st.tts_voice_gender, "", lang=eff_lang
                )
                result = self._synthesize_local_piper(spoken_text, fallback_voice)
                if result is not None:
                    backend_used = "local_piper_fallback"
                    logger.info(
                        "Pit radio synthesized via local Piper fallback (%s, with GT3 radio DSP).",
                        fallback_voice,
                    )

            # Last-resort local Windows SAPI5 fallback
            if result is None:
                result = self._synthesize_windows_sapi_fallback(spoken_text, st.tts_voice_gender, eff_lang)
                if result is not None:
                    backend_used = "windows_fallback"
                    logger.info("Pit radio synthesized via local Windows SAPI fallback (with GT3 radio DSP).")

            if result is None:
                return None

            self.last_tts_backend = backend_used
            raw_bytes, mime = result
            pcm, sr = _decode_audio_to_mono_pcm(raw_bytes, mime, default_sr=24000)
            processed = apply_pit_radio_dsp(
                pcm,
                sample_rate=sr,
                preset=st.radio_effect_preset,
                beep_enabled=st.radio_beep_enabled,
            )
            # Only persist to the shared content-hash cache when the primary provider succeeded
            # (never cache temporary offline fallbacks under a cloud provider key).
            is_primary_success = backend_used in ("gemini", "google_cloud_tts", "local_piper", "openai")
            out_path = cache_path if is_primary_success else (settings.audio_dir / f"{filename_stem}.wav")
            return _save_wav(out_path, processed, sr)
        except Exception as exc:
            logger.warning("Pit radio synthesis failed: %s", exc)
            return None

    @staticmethod
    def play_wav_locally(wav_path: Path, blocking: bool = False) -> bool:
        if not wav_path.exists():
            return False
        if sys.platform == "win32":
            try:
                import winsound

                flags = winsound.SND_FILENAME if blocking else (winsound.SND_FILENAME | winsound.SND_ASYNC)
                winsound.PlaySound(str(wav_path), flags)
                return True
            except Exception as exc:
                logger.warning("Local Windows audio playback failed: %s", exc)
        return False

    @staticmethod
    def stop_local_playback() -> None:
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
