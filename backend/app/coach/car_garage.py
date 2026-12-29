from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


def make_car_slug(car_model: str, car_id: str = "") -> str:
    raw = (car_model or car_id or "unknown_car").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return slug or "unknown_car"


def is_unresolved_car_name(car_model: str) -> bool:
    """
    Returns True if `car_model` is missing, a placeholder, or an unresolved numeric GT7 car ID
    (e.g. '3657' before the GT7 car catalog knows the real model name).
    """
    clean = (car_model or "").strip().lower()
    if not clean:
        return True
    if clean.isdigit():
        return True
    if clean in ("unknown", "unknowncar", "unknown_car", "unknown car", "n/a", "none", "-"):
        return True
    if re.fullmatch(r"(gt7[_\-\s]*)?(car[_\-\s]*)?\d+", clean):
        return True
    return False


def _build_showroom_prompt(car_model: str, car_class: str = "") -> str:
    cls_part = f" ({car_class})" if car_class.strip() else ""
    return (
        f"Clean professional motorsport studio showroom photograph of a {car_model}{cls_part} race car. "
        "Consistent three-quarter front-left camera angle, centered in a wide 16:9 horizontal frame. "
        "Dark matte carbon studio floor with soft overhead studio lightbar reflection and subtle rim lighting. "
        "Authentic clean factory motorsport livery, sharp focus, photorealistic, high contrast. "
        "Strictly NO text, NO words, NO numbers on background, NO watermarks, NO UI, NO people."
    )


class CarGarageService:
    """
    Chaos-free local AI Car Garage:
    - Each unique car model is generated AT MOST ONCE and cached permanently under data/car_images/<slug>.png
    - Enforces a single consistent studio showroom aesthetic across all vehicles
    - Thread-safe deduplication prevents concurrent duplicate API calls
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()

    def get_cached_image_path(self, slug: str) -> Optional[Path]:
        safe_slug = make_car_slug(slug)
        base = settings.car_images_dir
        for ext in (".png", ".jpg", ".webp"):
            p = base / f"{safe_slug}{ext}"
            if p.exists() and p.stat().st_size > 100:
                return p
        return None

    def list_garage_urls(self) -> dict[str, str]:
        base = settings.car_images_dir
        if not base.exists():
            return {}
        result: dict[str, str] = {}
        for p in base.iterdir():
            if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".webp") and p.stat().st_size > 100:
                if is_unresolved_car_name(p.stem):
                    continue
                v = int(p.stat().st_mtime)
                result[p.stem] = f"/api/cars/image/{p.stem}?v={v}"
        return result

    def delete_cached_image(self, slug: str) -> bool:
        p = self.get_cached_image_path(slug)
        if p and p.exists():
            p.unlink()
            return True
        return False

    def generate_car_image(
        self,
        *,
        car_model: str,
        car_id: str = "",
        car_class: str = "",
        force: bool = False,
    ) -> dict:
        slug = make_car_slug(car_model, car_id)
        if is_unresolved_car_name(car_model):
            return {
                "ok": False,
                "slug": slug,
                "image_url": None,
                "model_used": "",
                "cached": False,
                "message": (
                    f"Fahrzeugname noch nicht im Katalog aufgelöst ({car_model or car_id}) – "
                    "Showroom-Bild wird erst erstellt, sobald der echte Modellname bekannt ist."
                ),
            }
        existing = self.get_cached_image_path(slug)
        if existing and not force:
            v = int(existing.stat().st_mtime)
            return {
                "ok": True,
                "slug": slug,
                "image_url": f"/api/cars/image/{slug}?v={v}",
                "model_used": "local-cache",
                "cached": True,
                "message": "Aus lokaler Garage geladen.",
            }

        st = settings.get_ai_settings()
        api_key = st.ai_api_key.strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            return {
                "ok": False,
                "slug": slug,
                "image_url": None,
                "model_used": "",
                "cached": False,
                "message": "Kein Gemini API-Key hinterlegt.",
            }

        with self._lock:
            if slug in self._in_flight:
                return {
                    "ok": False,
                    "slug": slug,
                    "image_url": None,
                    "model_used": "",
                    "cached": False,
                    "message": "Bild wird bereits generiert...",
                }
            self._in_flight.add(slug)

        try:
            prompt = _build_showroom_prompt(car_model or car_id, car_class)
            img_bytes, ext, used_model, err_reason = self._call_gemini_image(
                api_key, st.image_model, st.ai_base_url, prompt
            )
            if not img_bytes:
                return {
                    "ok": False,
                    "slug": slug,
                    "image_url": None,
                    "model_used": "",
                    "cached": False,
                    "message": err_reason or "Kein Bild-Modell verfügbar oder API-Fehler.",
                }

            settings.car_images_dir.mkdir(parents=True, exist_ok=True)
            # Remove any old extension variant for this slug
            for old_ext in (".png", ".jpg", ".webp"):
                old_p = settings.car_images_dir / f"{slug}{old_ext}"
                if old_p.exists():
                    old_p.unlink()

            out_path = settings.car_images_dir / f"{slug}{ext}"
            out_path.write_bytes(img_bytes)
            v = int(out_path.stat().st_mtime)
            logger.info("Generated and cached car image %s using %s", out_path.name, used_model)
            return {
                "ok": True,
                "slug": slug,
                "image_url": f"/api/cars/image/{slug}?v={v}",
                "model_used": used_model,
                "cached": False,
                "message": f"Showroom-Bild erstellt ({used_model}).",
            }
        finally:
            with self._lock:
                self._in_flight.discard(slug)

    @staticmethod
    def _call_gemini_image(
        api_key: str,
        preferred_model: str,
        custom_base_url: str,
        prompt: str,
    ) -> tuple[Optional[bytes], str, str, str]:
        from google import genai
        from google.genai import types

        http_opts: dict[str, str] = {"api_version": "v1beta"}
        if custom_base_url.strip():
            http_opts["base_url"] = custom_base_url.strip().rstrip("/")

        client = genai.Client(api_key=api_key, http_options=http_opts)
        saw_free_tier_zero = False
        last_error = ""

        # 1. Try multimodal Gemini Flash Image models via generate_content(IMAGE)
        content_candidates = [
            preferred_model,
            "gemini-3.1-flash-image",
            "gemini-3.1-flash-lite-image",
            "gemini-2.5-flash-image",
        ]
        seen: set[str] = set()
        for model_name in content_candidates:
            if not model_name or model_name in seen or "imagen" in model_name.lower():
                continue
            seen.add(model_name)
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                    ),
                )
                parts = resp.candidates[0].content.parts
                for part in parts:
                    inline = getattr(part, "inline_data", None)
                    if inline and inline.data:
                        mime = (inline.mime_type or "image/png").lower()
                        ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".webp" if "webp" in mime else ".png"
                        return inline.data, ext, model_name, ""
            except Exception as exc:
                msg = str(exc)
                last_error = msg
                if "limit: 0" in msg or "FreeTier" in msg:
                    saw_free_tier_zero = True
                logger.warning("Gemini image generate_content failed with %s: %s", model_name, exc)

        if saw_free_tier_zero:
            return (
                None,
                ".png",
                "",
                "Gemini-Bildgenerierung hat im Free-Tier Limit 0 (erfordert Billing in Google AI Studio).",
            )

        return None, ".png", "", f"Bildgenerierung fehlgeschlagen: {last_error[:140]}"
