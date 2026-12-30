from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import numpy as np

from app.config import normalize_language

INT_TRACE_COLS = {"gear_num", "abs_active", "tc_active"}


def _round_opt(value: Any, digits: int) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _canonical_trace(trace: dict[str, list]) -> dict[str, list]:
    out: dict[str, list] = {}
    for col in sorted(trace.keys()):
        vals = trace[col]
        if col in INT_TRACE_COLS:
            out[col] = [int(round(float(v))) for v in vals]
        else:
            out[col] = [round(float(v), 4) for v in vals]
    return out


def compute_lap_data_hash(payload: dict[str, Any]) -> str:
    """
    Computes a deterministic SHA-256 hex digest over all authentic driving & telemetry fields.
    Intentionally excludes mutable user metadata (`driver_label`, `reference_notes`,
    `format_version`, `data_hash`) so notes/labels can be edited without breaking integrity.
    """
    trace = payload.get("trace") or {}
    canonical = {
        "game": str(payload.get("game") or ""),
        "track_id": str(payload.get("track_id") or ""),
        "track_name": str(payload.get("track_name") or ""),
        "track_length_m": round(float(payload.get("track_length_m") or 0.0), 3),
        "car_id": str(payload.get("car_id") or ""),
        "car_model": str(payload.get("car_model") or ""),
        "car_class": str(payload.get("car_class") or ""),
        "lap_number": int(payload.get("lap_number") or 1),
        "lap_time_s": round(float(payload.get("lap_time_s") or 0.0), 4),
        "s1_s": _round_opt(payload.get("s1_s"), 4),
        "s2_s": _round_opt(payload.get("s2_s"), 4),
        "s3_s": _round_opt(payload.get("s3_s"), 4),
        "max_speed_kmh": round(float(payload.get("max_speed_kmh") or 0.0), 2),
        "avg_tyre_temp_c": round(float(payload.get("avg_tyre_temp_c") or 0.0), 2),
        "max_tyre_temp_c": round(float(payload.get("max_tyre_temp_c") or 0.0), 2),
        "recorded_at": str(payload.get("recorded_at") or ""),
        "trace": _canonical_trace(trace),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_lap_import_integrity(payload: dict[str, Any], *, lang: str = "en") -> None:
    """
    2-layer integrity check for imported `.coachlap.json` reference files:
      1. Strict SHA-256 `data_hash` verification (rejects missing or tampered hashes).
      2. Physical telemetry plausibility validation (distance, speed-vs-laptime integration,
         trace consistency, pedal bounds, and sector-sum checks).
    Raises ValueError with a localized message on any integrity or plausibility failure.
    """
    is_de = normalize_language(lang) == "de"

    provided_hash = str(payload.get("data_hash") or "").strip().lower()
    if not provided_hash:
        raise ValueError(
            "Integritäts-Prüfsumme (data_hash) fehlt — bitte nur gültige .coachlap.json-Dateien importieren."
            if is_de
            else "Integrity checksum (data_hash) is missing — only valid signed .coachlap.json files are accepted."
        )

    expected_hash = compute_lap_data_hash(payload)
    if not hmac.compare_digest(expected_hash, provided_hash):
        raise ValueError(
            "Ungültige Prüfsumme (data_hash) — die Rundendaten wurden manipuliert oder beschädigt."
            if is_de
            else "Invalid checksum (data_hash) — the lap data was modified or corrupted."
        )

    # Layer 2: Physical telemetry plausibility checks
    lap_time_s = float(payload.get("lap_time_s") or 0.0)
    if not (10.0 <= lap_time_s <= 1800.0):
        raise ValueError(
            f"Unplausible Rundenzeit ({lap_time_s:.3f}s)."
            if is_de
            else f"Implausible lap time ({lap_time_s:.3f}s)."
        )

    trace = payload.get("trace") or {}
    dist = np.asarray(trace.get("dist_m") or [], dtype=np.float64)
    lap_t = np.asarray(trace.get("lap_time_s") or [], dtype=np.float64)
    speed = np.asarray(trace.get("speed_kmh") or [], dtype=np.float64)
    throttle = np.asarray(trace.get("throttle") or [], dtype=np.float64)
    brake = np.asarray(trace.get("brake") or [], dtype=np.float64)

    n = len(dist)
    if n < 20 or len(lap_t) != n or len(speed) != n or len(throttle) != n or len(brake) != n:
        raise ValueError(
            "Telemetrie-Kanäle im Trace sind unvollständig oder ungleich lang."
            if is_de
            else "Telemetry channels in the trace are incomplete or mismatched in length."
        )

    if not (
        np.all(np.isfinite(dist))
        and np.all(np.isfinite(lap_t))
        and np.all(np.isfinite(speed))
        and np.all(np.isfinite(throttle))
        and np.all(np.isfinite(brake))
    ):
        raise ValueError(
            "Telemetrie enthält ungültige Zahlenwerte (NaN/Inf)."
            if is_de
            else "Telemetry contains non-finite numeric values (NaN/Inf)."
        )

    dist_span = float(dist[-1] - dist[0])
    if dist_span < 200.0 or bool(np.any(np.diff(dist) < -0.5)):
        raise ValueError(
            "Unplausible Streckendistanz im Telemetrie-Trace."
            if is_de
            else "Implausible track distance progression in telemetry trace."
        )

    if float(np.min(speed)) < -1.0 or float(np.max(speed)) > 520.0 or float(np.mean(speed)) < 15.0:
        raise ValueError(
            "Unplausible Geschwindigkeitswerte im Telemetrie-Trace."
            if is_de
            else "Implausible speed values in telemetry trace."
        )

    if (
        float(np.min(throttle)) < -1.0
        or float(np.max(throttle)) > 105.0
        or float(np.min(brake)) < -1.0
        or float(np.max(brake)) > 105.0
    ):
        raise ValueError(
            "Unplausible Gas-/Bremswerte im Telemetrie-Trace."
            if is_de
            else "Implausible throttle/brake values in telemetry trace."
        )

    # Trace timestamp progression must roughly match declared lap_time_s
    trace_time_span = float(lap_t[-1] - lap_t[0])
    time_tol = max(2.0, lap_time_s * 0.08)
    if bool(np.any(np.diff(lap_t) < -0.2)) or abs(trace_time_span - lap_time_s) > time_tol:
        raise ValueError(
            "Zeit-Spur im Telemetrie-Trace passt nicht zur angegebenen Rundenzeit."
            if is_de
            else "Trace time progression does not match the declared lap time."
        )

    # Physical speed-distance integration: you cannot complete `dist_span` significantly faster
    # than the integrated travel time of the recorded speed curve.
    ds = np.maximum(np.diff(dist), 0.0)
    v_mps = np.maximum(0.5 * (speed[:-1] + speed[1:]) / 3.6, 2.0)
    phys_time_s = float(np.sum(ds / v_mps))
    if phys_time_s > lap_time_s * 1.25 and (phys_time_s - lap_time_s) > 3.0:
        raise ValueError(
            "Physikalische Plausibilitätsprüfung fehlgeschlagen (Geschwindigkeitskurve passt nicht zur Rundenzeit)."
            if is_de
            else "Physical plausibility check failed (speed trace cannot physically achieve the declared lap time)."
        )

    # Sector consistency when all 3 sectors are present
    s1, s2, s3 = payload.get("s1_s"), payload.get("s2_s"), payload.get("s3_s")
    if s1 is not None and s2 is not None and s3 is not None:
        sec_sum = float(s1) + float(s2) + float(s3)
        if abs(sec_sum - lap_time_s) > max(1.5, lap_time_s * 0.03):
            raise ValueError(
                "Sektorzeiten (S1 + S2 + S3) passen nicht zur Gesamt-Rundenzeit."
                if is_de
                else "Sector split sum (S1 + S2 + S3) does not match the declared lap time."
            )
