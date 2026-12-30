from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

import httpx
import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_CARS_PATH = _DATA_DIR / "gt7_cars.json"
_SIGNATURES_PATH = _DATA_DIR / "gt7_track_signatures.json"

GT7_CARS_URL = "https://raw.githubusercontent.com/jbhoorasingh/gt7-datalogger/main/backend/app/data/cars.json"
GT7_SIGNATURES_URL = "https://raw.githubusercontent.com/jbhoorasingh/gt7-datalogger/main/backend/app/data/track-signatures.json"
AUTO_REFRESH_INTERVAL_DAYS = 7

_SYNTHETIC_TRACK_RE = re.compile(r"^(dt__\d+|gt7_native|unknown|track_?\d*|\s*)$", re.IGNORECASE)


@dataclass(frozen=True)
class GT7CarInfo:
    car_id: str
    full_name: str
    short_name: str
    manufacturer: str
    category: str


@dataclass(frozen=True)
class GT7TrackSignature:
    official_id: str
    official_name: str
    length_m: float
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    path_xz: np.ndarray  # shape (N, 2) float64


@dataclass(frozen=True)
class GT7TrackMatch:
    track_id: str
    track_name: str
    length_m: float
    mean_error_m: float


def is_gt7_game(game: str) -> bool:
    g = (game or "").lower()
    return "granturismo" in g or "gran turismo" in g or g == "gt7"


def is_placeholder_track(track_id: str, track_name: str) -> bool:
    tid = (track_id or "").strip()
    tname = (track_name or "").strip()
    if not tname and not tid:
        return True
    if _SYNTHETIC_TRACK_RE.match(tname) or _SYNTHETIC_TRACK_RE.match(tid):
        return True
    return False


def _extract_numeric_car_id(car_id: str, car_model: str) -> Optional[str]:
    for raw in (car_id, car_model):
        s = (raw or "").strip()
        if not s:
            continue
        if s.isdigit():
            return s
        m = re.match(r"^(?:gt7[_-]?)(\d+)$", s, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def _active_cars_path() -> Path:
    override = settings.data_dir / "gt7_cars.json"
    return override if override.exists() else _CARS_PATH


def _active_signatures_path() -> Path:
    override = settings.data_dir / "gt7_track_signatures.json"
    return override if override.exists() else _SIGNATURES_PATH


def _meta_path() -> Path:
    return settings.data_dir / "gt7_catalog_meta.json"


def clear_gt7_catalog_cache() -> None:
    _load_gt7_cars.cache_clear()
    _load_gt7_track_signatures.cache_clear()


@lru_cache(maxsize=1)
def _load_gt7_cars() -> dict[str, GT7CarInfo]:
    path = _active_cars_path()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        cars_dict = raw.get("cars", raw) if isinstance(raw, dict) else {}
        out: dict[str, GT7CarInfo] = {}
        for cid, info in cars_dict.items():
            if not isinstance(info, dict):
                continue
            full = str(info.get("full_name") or info.get("name") or "").strip()
            if not full:
                continue
            out[str(cid).strip()] = GT7CarInfo(
                car_id=str(cid).strip(),
                full_name=full,
                short_name=str(info.get("name") or full).strip(),
                manufacturer=str(info.get("manufacturer") or "").strip(),
                category=str(info.get("category") or "").strip(),
            )
        return out
    except Exception as exc:
        logger.warning("Failed to load GT7 car database: %s", exc)
        return {}


@lru_cache(maxsize=1)
def _load_gt7_track_signatures() -> list[GT7TrackSignature]:
    path = _active_signatures_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("signatures", []) if isinstance(raw, dict) else []
        out: list[GT7TrackSignature] = []
        for item in items:
            path_pts = item.get("path") or []
            if len(path_pts) < 10:
                continue
            arr = np.asarray(path_pts, dtype=np.float64)
            if arr.ndim != 2 or arr.shape[1] < 2:
                continue
            out.append(
                GT7TrackSignature(
                    official_id=str(item.get("official_id") or "").strip(),
                    official_name=str(item.get("official_name") or "").strip(),
                    length_m=float(item.get("length_m") or 0.0),
                    min_x=float(item.get("min_x", arr[:, 0].min())),
                    max_x=float(item.get("max_x", arr[:, 0].max())),
                    min_z=float(item.get("min_z", arr[:, 1].min())),
                    max_z=float(item.get("max_z", arr[:, 1].max())),
                    path_xz=arr[:, :2],
                )
            )
        return out
    except Exception as exc:
        logger.warning("Failed to load GT7 track signatures: %s", exc)
        return []


def list_gt7_tracks() -> list[dict]:
    """Returns deduplicated, alphabetically sorted GT7 tracks (name + length_m) from the local catalog."""
    seen: dict[str, dict] = {}
    for sig in _load_gt7_track_signatures():
        name = sig.official_name.strip()
        if not name:
            continue
        key = name.lower()
        if key not in seen or (sig.length_m > 0 and seen[key]["length_m"] <= 0):
            seen[key] = {
                "track_id": sig.official_id,
                "track_name": name,
                "length_m": round(float(sig.length_m), 0),
            }
    return sorted(seen.values(), key=lambda x: x["track_name"].lower())


def _read_meta() -> dict:
    mp = _meta_path()
    if mp.exists():
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _write_meta(meta: dict) -> None:
    mp = _meta_path()
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def get_gt7_catalog_status() -> dict:
    cars = _load_gt7_cars()
    tracks = _load_gt7_track_signatures()
    meta = _read_meta()
    using_override = (settings.data_dir / "gt7_cars.json").exists() or (
        settings.data_dir / "gt7_track_signatures.json"
    ).exists()
    return {
        "cars_count": len(cars),
        "tracks_count": len(tracks),
        "using_local_override": using_override,
        "last_checked_utc": meta.get("last_checked_utc", ""),
        "last_updated_utc": meta.get("last_updated_utc", ""),
        "source": "jbhoorasingh/gt7-datalogger (MIT)",
        "auto_refresh_days": AUTO_REFRESH_INTERVAL_DAYS,
    }


def refresh_gt7_catalog(force: bool = False) -> dict:
    """
    Downloads the latest GT7 car & track-signature JSON files into local data/
    and invalidates the in-memory cache so new GT7 update cars/tracks work immediately.
    """
    now = datetime.now(timezone.utc)
    meta = _read_meta()

    if not force and meta.get("last_checked_utc"):
        try:
            last_dt = datetime.fromisoformat(meta["last_checked_utc"])
            if now - last_dt < timedelta(days=AUTO_REFRESH_INTERVAL_DAYS):
                st = get_gt7_catalog_status()
                return {
                    **st,
                    "ok": True,
                    "updated": False,
                    "skipped": True,
                    "message": "GT7-Datenbank ist aktuell (kürzlich geprüft).",
                }
        except Exception:
            pass

    cars_updated = False
    tracks_updated = False
    errors: list[str] = []

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            # 1. Cars JSON
            try:
                r_cars = client.get(GT7_CARS_URL)
                r_cars.raise_for_status()
                parsed_cars = r_cars.json()
                cars_map = parsed_cars.get("cars", parsed_cars) if isinstance(parsed_cars, dict) else {}
                if isinstance(cars_map, dict) and len(cars_map) >= 100:
                    target = settings.data_dir / "gt7_cars.json"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(r_cars.text, encoding="utf-8")
                    cars_updated = True
                else:
                    errors.append("Ungültige GT7-Autos-Datei erhalten.")
            except Exception as exc:
                errors.append(f"Autos-Download fehlgeschlagen: {exc}")

            # 2. Track Signatures JSON
            try:
                r_sig = client.get(GT7_SIGNATURES_URL)
                r_sig.raise_for_status()
                parsed_sig = r_sig.json()
                sigs_list = parsed_sig.get("signatures", []) if isinstance(parsed_sig, dict) else []
                if isinstance(sigs_list, list) and len(sigs_list) >= 20:
                    target = settings.data_dir / "gt7_track_signatures.json"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(r_sig.text, encoding="utf-8")
                    tracks_updated = True
                else:
                    errors.append("Ungültige GT7-Strecken-Datei erhalten.")
            except Exception as exc:
                errors.append(f"Strecken-Download fehlgeschlagen: {exc}")
    except Exception as exc:
        errors.append(str(exc))

    meta["last_checked_utc"] = now.isoformat()
    if cars_updated or tracks_updated:
        meta["last_updated_utc"] = now.isoformat()
        clear_gt7_catalog_cache()
    _write_meta(meta)

    st = get_gt7_catalog_status()
    ok = cars_updated or tracks_updated
    if ok:
        msg = f"Aktualisiert: {st['cars_count']} GT7-Autos & {st['tracks_count']} Strecken-Layouts geladen."
        if errors:
            msg += f" Hinweis: {'; '.join(errors)}"
    else:
        msg = "; ".join(errors) or "Keine Aktualisierung möglich (Offline?)."

    return {
        **st,
        "ok": ok,
        "updated": ok,
        "skipped": False,
        "message": msg,
    }


def resolve_gt7_car(
    car_id: str,
    car_model: str = "",
    car_class: str = "",
) -> tuple[str, str]:
    """Resolves a GT7 numeric car ID (e.g. '3600') to (full_name, category)."""
    num_id = _extract_numeric_car_id(car_id, car_model)
    if not num_id:
        return (car_model or car_id, car_class)
    info = _load_gt7_cars().get(num_id)
    if not info:
        return (car_model or car_id, car_class)
    return (info.full_name, car_class or info.category)


def _slugify_track_id(official_name: str, official_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", official_name.lower()).strip("_")
    return f"gt7_{slug}" if slug else f"gt7_{official_id}"


def identify_gt7_track(
    xs: np.ndarray,
    zs: np.ndarray,
    *,
    lap_length_m: Optional[float] = None,
    full_lap: bool = True,
) -> Optional[GT7TrackMatch]:
    """
    Identifies a Gran Turismo 7 track layout from driven 3D (pos_x, pos_z) coordinates
    against bundled gt7-datalogger 20m track signatures.

    - full_lap=True: uses bidirectional chamfer distance (driven <-> reference path) +
      optional lap length closeness to accurately separate layouts like Monza vs Monza No Chicane.
    - full_lap=False: uses forward distance (driven -> reference path) so identification works
      live mid-lap after ~150m of driving.
    """
    sigs = _load_gt7_track_signatures()
    if not sigs:
        return None

    xs_arr = np.asarray(xs, dtype=np.float64)
    zs_arr = np.asarray(zs, dtype=np.float64)
    valid = np.isfinite(xs_arr) & np.isfinite(zs_arr) & ((np.abs(xs_arr) > 1e-3) | (np.abs(zs_arr) > 1e-3))
    xs_arr = xs_arr[valid]
    zs_arr = zs_arr[valid]
    if len(xs_arr) < 15:
        return None

    min_x, max_x = float(xs_arr.min()), float(xs_arr.max())
    min_z, max_z = float(zs_arr.min()), float(zs_arr.max())
    if (max_x - min_x) < 40.0 and (max_z - min_z) < 40.0:
        return None

    # Downsample driven trace to <= 120 points for sub-2ms vectorized matching
    if len(xs_arr) > 120:
        idx = np.linspace(0, len(xs_arr) - 1, 120, dtype=int)
        pts = np.column_stack((xs_arr[idx], zs_arr[idx]))
    else:
        pts = np.column_stack((xs_arr, zs_arr))

    # Bounding-box prefilter (generous 60m margin for pit lane / run-off)
    margin = 60.0
    candidates: list[GT7TrackSignature] = []
    for sig in sigs:
        if (
            min_x >= sig.min_x - margin
            and max_x <= sig.max_x + margin
            and min_z >= sig.min_z - margin
            and max_z <= sig.max_z + margin
        ):
            candidates.append(sig)

    if not candidates:
        return None

    best_score = float("inf")
    second_best_score = float("inf")
    best_match: Optional[GT7TrackMatch] = None

    for sig in candidates:
        # Pairwise squared distances: (M, N)
        diff = pts[:, None, :] - sig.path_xz[None, :, :]
        d2 = np.sum(diff * diff, axis=2)

        # Forward distance: every driven point should lie near the track path
        fwd_dists = np.sqrt(np.min(d2, axis=1))
        fwd_mean = float(np.mean(fwd_dists))
        fwd_p90 = float(np.percentile(fwd_dists, 90))
        if fwd_p90 > (25.0 if not full_lap else 45.0):
            continue

        if full_lap:
            # Reverse distance: reference path points should be covered by the driven lap
            # (crucial to distinguish Monza vs Monza No Chicane, GP vs Short, etc.!)
            rev_dists = np.sqrt(np.min(d2, axis=0))
            rev_mean = float(np.mean(rev_dists))
            rev_p90 = float(np.percentile(rev_dists, 90))
            score = fwd_mean + rev_mean + 0.25 * rev_p90
            if lap_length_m and lap_length_m > 300.0 and sig.length_m > 300.0:
                # Mild length tiebreaker (capped so rolling-start laps still match accurately)
                len_diff_pct = min(abs(lap_length_m - sig.length_m) / sig.length_m, 0.25)
                score += len_diff_pct * 8.0
            mean_err = 0.5 * (fwd_mean + rev_mean)
        else:
            score = fwd_mean + 0.25 * fwd_p90
            mean_err = fwd_mean

        if score < best_score:
            second_best_score = best_score
            best_score = score
            best_match = GT7TrackMatch(
                track_id=_slugify_track_id(sig.official_name, sig.official_id),
                track_name=sig.official_name,
                length_m=sig.length_m,
                mean_error_m=round(mean_err, 2),
            )
        elif score < second_best_score:
            second_best_score = score

    if best_match is None:
        return None
    if full_lap:
        return best_match if best_match.mean_error_m <= 28.0 else None

    # Live partial-lap matching must be strict & unambiguous to prevent false early matches (e.g. Monza on Lago Maggiore)
    if best_match.mean_error_m > 12.0:
        return None
    if second_best_score < float("inf") and (second_best_score - best_score) < 2.5 and best_match.mean_error_m > 6.5:
        return None
    return best_match
