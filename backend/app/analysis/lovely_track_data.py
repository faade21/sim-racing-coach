from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

LOVELY_BASE_URL = "https://raw.githubusercontent.com/Lovely-Sim-Racing/lovely-track-data/main/data"
LOVELY_MANIFEST_URL = f"{LOVELY_BASE_URL}/manifest.json"
LOVELY_LICENSE = "CC BY-NC-SA 4.0 (Lovely Sim Racing)"
AUTO_REFRESH_DAYS = 7

# In-memory process caches (cleared on refresh)
_manifest_mem: Optional[dict] = None
_manifest_fail_mono: float = 0.0
_track_mem: dict[str, Optional["LovelyTrackData"]] = {}

# Variant keywords that must NEVER cross-match between different track configurations
_VARIANT_TOKENS = {
    "indy",
    "national",
    "short",
    "club",
    "oval",
    "reverse",
    "endurance",
    "24h",
    "nordschleife",
    "classic",
    "historic",
    "1967",
    "outer",
    "paddock",
    "school",
    "west",
    "east",
    "south",
    "north",
    "sprint",
    "bugatti",
    "mulsanne",
    "curva",
    "chicane",
    "no",
    "nochicane",
    "elms",
    "wec",
    "rallycross",
    "dirt",
    "drift",
}

_STOP_WORDS = {
    "circuit",
    "de",
    "la",
    "le",
    "du",
    "des",
    "international",
    "raceway",
    "speedway",
    "autodromo",
    "nazionale",
    "internazionale",
    "motorsport",
    "park",
    "racing",
    "track",
    "full",
    "course",
    "layout",
    "gt7",
    "ks",
    "the",
    "of",
    "grand",
    "prix",
    "gp",
    "michelin",
    "weathertech",
    "mobility",
    "resort",
}


@dataclass(frozen=True)
class LovelyTurn:
    number: int
    name: str
    start_pct: float
    marker_pct: float
    end_pct: float
    direction: Optional[int] = None  # 0 = left, 1 = right (in lovely-track-data)
    scale: Optional[int] = None


@dataclass(frozen=True)
class LovelyStraight:
    name: str
    start_pct: float
    end_pct: float


@dataclass(frozen=True)
class LovelyTrackData:
    name: str
    sim: str
    path: str
    length_m: float
    turns: tuple[LovelyTurn, ...]
    straights: tuple[LovelyStraight, ...]
    sector_splits: Optional[tuple[float, float]] = None
    pit_entry_pct: Optional[float] = None
    pit_exit_pct: Optional[float] = None


def _cache_dir() -> Path:
    return settings.data_dir / "track_data"


def _manifest_path() -> Path:
    return _cache_dir() / "manifest.json"


def _meta_path() -> Path:
    return _cache_dir() / "meta.json"


def clear_lovely_track_cache() -> None:
    global _manifest_mem, _manifest_fail_mono
    _manifest_mem = None
    _manifest_fail_mono = 0.0
    _track_mem.clear()


def _read_meta() -> dict:
    p = _meta_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_meta(meta: dict) -> None:
    p = _meta_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def _normalize_tokens(text: str) -> list[str]:
    s = (text or "").lower()
    s = (
        s.replace("ü", "u")
        .replace("ö", "o")
        .replace("ä", "a")
        .replace("ß", "ss")
        .replace("é", "e")
        .replace("è", "e")
        .replace("ê", "e")
        .replace("á", "a")
        .replace("à", "a")
        .replace("ó", "o")
        .replace("í", "i")
        .replace("ã", "a")
        .replace("ç", "c")
    )
    s = re.sub(r"^gt7[_\-\s]+", "", s)
    s = re.sub(r"^ks[_\-\s]+", "", s)
    parts = re.split(r"[^a-z0-9]+", s)
    return [p for p in parts if p]


def _sim_search_order(game: str) -> list[str]:
    g = re.sub(r"[^a-z0-9]", "", (game or "").lower())
    if "competizione" in g or g == "acc":
        return ["assettocorsacompetizione", "lmu", "iracing", "assettocorsa", "automobilista2"]
    if "iracing" in g:
        return ["iracing", "lmu", "assettocorsacompetizione", "assettocorsa", "automobilista2"]
    if "lemans" in g or g == "lmu":
        return ["lmu", "iracing", "assettocorsacompetizione", "assettocorsa", "automobilista2"]
    # GT7 & others: prefer LMU & iRacing first because they carry official FIA turn numbers (1..N)
    return [
        "lmu",
        "iracing",
        "assettocorsacompetizione",
        "assettocorsa",
        "automobilista2",
        "f12025",
        "rrre",
    ]


def _load_manifest(*, allow_network: bool = True) -> Optional[dict]:
    global _manifest_mem, _manifest_fail_mono
    if _manifest_mem is not None:
        return _manifest_mem

    mpath = _manifest_path()
    if mpath.exists():
        try:
            raw = json.loads(mpath.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("tracks"), dict):
                _manifest_mem = raw
                return raw
        except Exception as exc:
            logger.debug("Could not read cached lovely manifest: %s", exc)

    if not allow_network:
        return None
    # Avoid repeated slow network timeouts when offline (e.g., inside sandboxed tests)
    if _manifest_fail_mono > 0.0 and (time.monotonic() - _manifest_fail_mono) < 300.0:
        return None

    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            resp = client.get(LOVELY_MANIFEST_URL)
            resp.raise_for_status()
            raw = resp.json()
        if isinstance(raw, dict) and isinstance(raw.get("tracks"), dict):
            mpath.parent.mkdir(parents=True, exist_ok=True)
            mpath.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            now_iso = datetime.now(timezone.utc).isoformat()
            meta = _read_meta()
            meta["last_checked_utc"] = now_iso
            meta["last_updated_utc"] = now_iso
            _write_meta(meta)
            _manifest_mem = raw
            return raw
    except Exception as exc:
        _manifest_fail_mono = time.monotonic()
        logger.debug("Could not fetch lovely-track-data manifest: %s", exc)
    return None


def _parse_pct(val: object) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if f > 1.5:
        # Defensive normalization if an entry used 0..100 percentages instead of 0..1 fractions
        f = f / 100.0
    return max(0.0, min(1.0, f))


def _parse_track_json(raw: dict, sim: str, rel_path: str) -> Optional[LovelyTrackData]:
    raw_turns = raw.get("turn")
    if not isinstance(raw_turns, list) or len(raw_turns) == 0:
        return None

    turns: list[LovelyTurn] = []
    for idx, t in enumerate(raw_turns, start=1):
        if not isinstance(t, dict):
            continue
        s = _parse_pct(t.get("start"))
        e = _parse_pct(t.get("end"))
        m = _parse_pct(t.get("marker"))
        if s is None and m is None:
            continue
        if s is None and m is not None:
            s = max(0.0, m - 0.012)
        if e is None and m is not None:
            e = min(1.0, m + 0.012)
        if s is None or e is None:
            continue
        if m is None:
            m = 0.5 * (s + e) if e >= s else s
        try:
            num = int(t["number"]) if t.get("number") is not None else idx
        except (TypeError, ValueError):
            num = idx
        name = str(t.get("name") or "").strip()
        direction = int(t["direction"]) if isinstance(t.get("direction"), (int, float)) else None
        scale = int(t["scale"]) if isinstance(t.get("scale"), (int, float)) else None
        turns.append(
            LovelyTurn(
                number=num,
                name=name,
                start_pct=round(s, 5),
                marker_pct=round(m, 5),
                end_pct=round(e, 5),
                direction=direction,
                scale=scale,
            )
        )

    if not turns:
        return None

    # Sort chronologically by start/marker along the lap
    turns.sort(key=lambda x: (x.start_pct, x.marker_pct))

    straights: list[LovelyStraight] = []
    for st in raw.get("straight") or []:
        if not isinstance(st, dict):
            continue
        sname = str(st.get("name") or "").strip()
        ss = _parse_pct(st.get("start"))
        se = _parse_pct(st.get("end"))
        if sname and ss is not None and se is not None:
            straights.append(LovelyStraight(name=sname, start_pct=round(ss, 5), end_pct=round(se, 5)))

    sector_splits: Optional[tuple[float, float]] = None
    raw_sectors = raw.get("sector")
    if isinstance(raw_sectors, list) and len(raw_sectors) >= 2:
        markers = []
        for sec in raw_sectors:
            if isinstance(sec, dict):
                mv = _parse_pct(sec.get("marker"))
                if mv is not None:
                    markers.append(mv)
        if len(markers) >= 2 and 0.12 < markers[0] < markers[1] < 0.92:
            sector_splits = (round(markers[0], 4), round(markers[1], 4))

    try:
        length_m = float(raw.get("length") or 0.0)
    except (TypeError, ValueError):
        length_m = 0.0

    return LovelyTrackData(
        name=str(raw.get("name") or "").strip(),
        sim=sim,
        path=rel_path,
        length_m=length_m,
        turns=tuple(turns),
        straights=tuple(straights),
        sector_splits=sector_splits,
        pit_entry_pct=_parse_pct(raw.get("pitentry")),
        pit_exit_pct=_parse_pct(raw.get("pitexit")),
    )


def _fetch_track_file(sim: str, rel_path: str, *, allow_network: bool = True) -> Optional[LovelyTrackData]:
    if rel_path in _track_mem:
        return _track_mem[rel_path]

    local_file = _cache_dir() / Path(rel_path)
    if local_file.exists():
        try:
            raw = json.loads(local_file.read_text(encoding="utf-8"))
            parsed = _parse_track_json(raw, sim, rel_path)
            _track_mem[rel_path] = parsed
            return parsed
        except Exception as exc:
            logger.debug("Failed parsing cached track file %s: %s", local_file, exc)

    if not allow_network:
        return None

    url = f"{LOVELY_BASE_URL}/{rel_path.lstrip('/')}"
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            raw = resp.json()
        local_file.parent.mkdir(parents=True, exist_ok=True)
        local_file.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        parsed = _parse_track_json(raw, sim, rel_path)
        _track_mem[rel_path] = parsed
        return parsed
    except Exception as exc:
        logger.debug("Could not fetch lovely track file %s: %s", rel_path, exc)
        _track_mem[rel_path] = None
        return None


def _score_manifest_match(
    query_id: str,
    query_name: str,
    cand_id: str,
    cand_name: str,
    sim_rank: int,
) -> float:
    q_id_norm = re.sub(r"[^a-z0-9]", "", re.sub(r"^gt7_", "", (query_id or "").lower()))
    c_id_norm = re.sub(r"[^a-z0-9]", "", (cand_id or "").lower())
    q_tokens = _normalize_tokens(f"{query_id} {query_name}")
    c_tokens = _normalize_tokens(f"{cand_id} {cand_name}")
    if not q_tokens or not c_tokens:
        return 0.0

    # Never match forward track data onto a Reverse GT7 layout!
    if "reverse" in q_tokens and "reverse" not in c_tokens:
        return 0.0
    if "reverse" in c_tokens and "reverse" not in q_tokens:
        return 0.0

    q_variants = set(q_tokens) & _VARIANT_TOKENS
    c_variants = set(c_tokens) & _VARIANT_TOKENS
    # Reject incompatible sub-layout variants (e.g. Indy vs GP, 24h/Nordschleife vs GP, National vs GP, Oval vs Road)
    if q_variants != c_variants:
        # Allow minor endurance/wec mismatch ONLY if both share the main circuit and neither is nordschleife/indy/short/oval/national
        hard_mismatch = (q_variants ^ c_variants) & {
            "indy",
            "national",
            "short",
            "club",
            "oval",
            "24h",
            "nordschleife",
            "outer",
            "paddock",
            "school",
            "west",
            "east",
            "south",
            "north",
            "sprint",
            "bugatti",
            "1967",
            "historic",
            "classic",
            "rallycross",
            "dirt",
            "drift",
            "endurance",
        }
        if hard_mismatch:
            return 0.0

    # Exact trackId match in the native simulator gets top priority
    if q_id_norm and c_id_norm and q_id_norm == c_id_norm:
        return 100.0 - sim_rank * 2.0

    q_core = {t for t in q_tokens if t not in _STOP_WORDS and len(t) >= 2}
    c_core = {t for t in c_tokens if t not in _STOP_WORDS and len(t) >= 2}
    if not q_core or not c_core:
        return 0.0

    inter = q_core & c_core
    if not inter:
        return 0.0

    # Require strong overlap of core track identity tokens (e.g. "spa"+"francorchamps", "brands"+"hatch", "tsukuba")
    recall_q = len(inter) / float(len(q_core))
    recall_c = len(inter) / float(len(c_core))
    if recall_q < 0.65 and recall_c < 0.85:
        return 0.0
    if len(inter) == 1 and len(next(iter(inter))) < 4 and (recall_q < 1.0 or recall_c < 1.0):
        return 0.0

    score = 50.0 * recall_q + 35.0 * recall_c + min(10.0, len(inter) * 3.0) - sim_rank * 2.0
    return score


def lookup_lovely_track_data(
    *,
    game: str = "",
    track_id: str = "",
    track_name: str = "",
    track_length_m: float = 0.0,
    allow_network: bool = True,
) -> Optional[LovelyTrackData]:
    """
    Looks up official track corners, straights, and sector markers from Lovely-Sim-Racing/lovely-track-data.
    Uses local disk cache under data/track_data/ and validates track length (within +-12%) when available.
    """
    if not (track_id or "").strip() and not (track_name or "").strip():
        return None
    manifest = _load_manifest(allow_network=allow_network)
    if not manifest:
        return None

    tracks_by_sim = manifest.get("tracks") or {}
    sim_order = _sim_search_order(game)
    candidates: list[tuple[float, str, str]] = []

    for rank, sim in enumerate(sim_order):
        entries = tracks_by_sim.get(sim)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rel_path = str(entry.get("path") or "").strip()
            if not rel_path:
                continue
            score = _score_manifest_match(
                track_id,
                track_name,
                str(entry.get("trackId") or ""),
                str(entry.get("trackName") or ""),
                rank,
            )
            if score >= 55.0:
                candidates.append((score, sim, rel_path))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)

    # Try top 3 candidates, preferring one whose length matches track_length_m (within +-12%) and has explicit turn numbers
    fallback_match: Optional[LovelyTrackData] = None
    for _score, sim, rel_path in candidates[:4]:
        td = _fetch_track_file(sim, rel_path, allow_network=allow_network)
        if td is None or not td.turns:
            continue
        if track_length_m > 500.0 and td.length_m > 500.0:
            rel_diff = abs(td.length_m - track_length_m) / max(track_length_m, td.length_m)
            if rel_diff > 0.12:
                continue
        # Prefer track files with genuine sequential turn numbers (e.g. LMU/iRacing) over sparse named-only files
        if fallback_match is None:
            fallback_match = td
        if len(td.turns) >= 4:
            return td

    return fallback_match


def get_lovely_track_data_status() -> dict:
    meta = _read_meta()
    manifest_tracks = 0
    mpath = _manifest_path()
    if mpath.exists():
        try:
            raw = json.loads(mpath.read_text(encoding="utf-8"))
            for entries in (raw.get("tracks") or {}).values():
                if isinstance(entries, list):
                    manifest_tracks += len(entries)
        except Exception:
            pass

    cached_files = 0
    cdir = _cache_dir()
    if cdir.exists():
        for p in cdir.rglob("*.json"):
            if p.name not in ("manifest.json", "meta.json"):
                cached_files += 1

    return {
        "manifest_tracks_count": manifest_tracks,
        "cached_tracks_count": cached_files,
        "last_checked_utc": str(meta.get("last_checked_utc") or ""),
        "last_updated_utc": str(meta.get("last_updated_utc") or ""),
        "source": "Lovely-Sim-Racing/lovely-track-data",
        "license": LOVELY_LICENSE,
        "auto_refresh_days": AUTO_REFRESH_DAYS,
    }


def refresh_lovely_track_data(*, force: bool = False) -> dict:
    meta = _read_meta()
    now = datetime.now(timezone.utc)
    if not force and meta.get("last_checked_utc"):
        try:
            last = datetime.fromisoformat(str(meta["last_checked_utc"]))
            if now - last < timedelta(days=AUTO_REFRESH_DAYS) and _manifest_path().exists():
                st = get_lovely_track_data_status()
                return {"ok": True, "updated": False, "message": "Streckendaten-Katalog ist aktuell.", **st}
        except Exception:
            pass

    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(LOVELY_MANIFEST_URL)
            resp.raise_for_status()
            raw = resp.json()
        if not isinstance(raw, dict) or not isinstance(raw.get("tracks"), dict):
            raise ValueError("Unerwartetes Manifest-Format")

        cdir = _cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        # On forced refresh, clear cached per-track JSONs so updated corner definitions re-download cleanly
        if force:
            for p in cdir.rglob("*.json"):
                if p.name not in ("manifest.json", "meta.json"):
                    try:
                        p.unlink()
                    except OSError:
                        pass

        _manifest_path().write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        now_iso = now.isoformat()
        _write_meta({"last_checked_utc": now_iso, "last_updated_utc": now_iso})
        clear_lovely_track_cache()
        st = get_lovely_track_data_status()
        return {
            "ok": True,
            "updated": True,
            "message": f"Streckendaten aktualisiert ({st['manifest_tracks_count']} Layouts verfügbar).",
            **st,
        }
    except Exception as exc:
        logger.warning("Failed refreshing lovely-track-data: %s", exc)
        st = get_lovely_track_data_status()
        return {
            "ok": False,
            "updated": False,
            "message": f"Update fehlgeschlagen: {exc}",
            **st,
        }
