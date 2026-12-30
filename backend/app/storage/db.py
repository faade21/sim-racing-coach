from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import settings
from app.models import LapSummary, SessionSummary


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game TEXT NOT NULL,
                    track_id TEXT NOT NULL,
                    track_name TEXT NOT NULL,
                    track_length_m REAL NOT NULL DEFAULT 0,
                    car_id TEXT NOT NULL,
                    car_model TEXT NOT NULL,
                    car_class TEXT NOT NULL DEFAULT '',
                    session_type TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS laps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    lap_number INTEGER NOT NULL,
                    lap_time_s REAL NOT NULL,
                    s1_s REAL,
                    s2_s REAL,
                    s3_s REAL,
                    is_valid INTEGER NOT NULL DEFAULT 1,
                    is_outlap INTEGER NOT NULL DEFAULT 0,
                    is_inlap INTEGER NOT NULL DEFAULT 0,
                    max_speed_kmh REAL NOT NULL DEFAULT 0,
                    avg_tyre_temp_c REAL NOT NULL DEFAULT 0,
                    max_tyre_temp_c REAL NOT NULL DEFAULT 0,
                    fuel_used REAL NOT NULL DEFAULT 0,
                    parquet_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS debriefs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lap_id INTEGER NOT NULL REFERENCES laps(id) ON DELETE CASCADE,
                    reference_lap_id INTEGER NOT NULL,
                    headline TEXT NOT NULL,
                    radio_script TEXT NOT NULL,
                    detailed_markdown TEXT NOT NULL,
                    focus_corners_json TEXT NOT NULL DEFAULT '[]',
                    model_used TEXT NOT NULL,
                    audio_path TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(lap_id, reference_lap_id)
                );

                CREATE INDEX IF NOT EXISTS idx_laps_session ON laps(session_id);
                CREATE INDEX IF NOT EXISTS idx_sessions_combo ON sessions(game, track_id, car_id);
                """
            )
            # Lightweight non-destructive schema migration for imported reference laps & sector/incident analytics
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "is_imported" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN is_imported INTEGER NOT NULL DEFAULT 0")
            if "driver_label" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN driver_label TEXT NOT NULL DEFAULT ''")
            if "reference_notes" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN reference_notes TEXT NOT NULL DEFAULT ''")

            lap_cols = {r["name"] for r in conn.execute("PRAGMA table_info(laps)").fetchall()}
            if "sectors_source" not in lap_cols:
                conn.execute("ALTER TABLE laps ADD COLUMN sectors_source TEXT NOT NULL DEFAULT ''")
            if "incident_tag" not in lap_cols:
                conn.execute("ALTER TABLE laps ADD COLUMN incident_tag TEXT NOT NULL DEFAULT ''")
            if "incident_detail" not in lap_cols:
                conn.execute("ALTER TABLE laps ADD COLUMN incident_detail TEXT NOT NULL DEFAULT ''")

    def create_session(
        self,
        *,
        game: str,
        track_id: str,
        track_name: str,
        track_length_m: float,
        car_id: str,
        car_model: str,
        car_class: str = "",
        session_type: str = "",
        is_demo: bool = False,
        is_imported: bool = False,
        driver_label: str = "",
        reference_notes: str = "",
    ) -> int:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sessions (
                    game, track_id, track_name, track_length_m,
                    car_id, car_model, car_class, session_type,
                    started_at, updated_at, is_demo, is_imported, driver_label, reference_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    game,
                    track_id,
                    track_name,
                    track_length_m,
                    car_id,
                    car_model,
                    car_class,
                    session_type,
                    now,
                    now,
                    1 if is_demo else 0,
                    1 if is_imported else 0,
                    driver_label,
                    reference_notes,
                ),
            )
            return int(cur.lastrowid)

    def update_session_track_length(self, session_id: int, track_length_m: float) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET track_length_m = ?, updated_at = ? WHERE id = ?",
                (track_length_m, _utc_now(), session_id),
            )

    def update_session_metadata(
        self,
        session_id: int,
        *,
        track_id: Optional[str] = None,
        track_name: Optional[str] = None,
        track_length_m: Optional[float] = None,
        car_model: Optional[str] = None,
        car_class: Optional[str] = None,
    ) -> None:
        fields: list[str] = []
        params: list[object] = []
        if track_id is not None:
            fields.append("track_id = ?")
            params.append(track_id)
        if track_name is not None:
            fields.append("track_name = ?")
            params.append(track_name)
        if track_length_m is not None and track_length_m > 0:
            fields.append("track_length_m = ?")
            params.append(round(track_length_m, 1))
        if car_model is not None:
            fields.append("car_model = ?")
            params.append(car_model)
        if car_class is not None:
            fields.append("car_class = ?")
            params.append(car_class)
        if not fields:
            return
        fields.append("updated_at = ?")
        params.append(_utc_now())
        params.append(session_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?", params)

    def backfill_gt7_sessions(self) -> int:
        """Retroactively resolves GT7 numeric car IDs and DT__* synthetic tracks on existing sessions."""
        from app.analysis.gt7_catalog import (
            identify_gt7_track,
            is_gt7_game,
            is_placeholder_track,
            resolve_gt7_car,
        )
        from app.storage.parquet_store import load_lap_trace

        updated_count = 0
        for s in self.list_sessions():
            if not is_gt7_game(s.game):
                continue
            new_car, new_cls = resolve_gt7_car(s.car_id, s.car_model, s.car_class)
            car_changed = (new_car != s.car_model) or (new_cls != s.car_class)

            new_tid: Optional[str] = None
            new_tname: Optional[str] = None
            new_tlen: Optional[float] = None
            if is_placeholder_track(s.track_id, s.track_name):
                laps = self.list_laps(s.id)
                for lap in reversed(laps):
                    row = self.get_lap_row(lap.id)
                    if not row or not row.get("parquet_path"):
                        continue
                    try:
                        df = load_lap_trace(row["parquet_path"])
                        if "pos_x" in df.columns and "pos_z" in df.columns:
                            match = identify_gt7_track(
                                df["pos_x"].to_numpy(),
                                df["pos_z"].to_numpy(),
                                lap_length_m=float(df["dist_m"].iloc[-1]) if len(df) else None,
                                full_lap=True,
                            )
                            if match:
                                new_tid = match.track_id
                                new_tname = match.track_name
                                new_tlen = match.length_m
                                break
                    except Exception:
                        continue

            if car_changed or new_tname:
                self.update_session_metadata(
                    s.id,
                    track_id=new_tid,
                    track_name=new_tname,
                    track_length_m=new_tlen,
                    car_model=new_car if car_changed else None,
                    car_class=new_cls if car_changed else None,
                )
                updated_count += 1
        return updated_count

    def update_lap_analysis_fields(
        self,
        lap_id: int,
        *,
        s1_s: Optional[float],
        s2_s: Optional[float],
        s3_s: Optional[float],
        sectors_source: str,
        is_outlap: bool,
        is_inlap: bool,
        incident_tag: str,
        incident_detail: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE laps
                SET s1_s = ?, s2_s = ?, s3_s = ?, sectors_source = ?,
                    is_outlap = ?, is_inlap = ?,
                    incident_tag = ?, incident_detail = ?
                WHERE id = ?
                """,
                (
                    s1_s,
                    s2_s,
                    s3_s,
                    sectors_source,
                    1 if is_outlap else 0,
                    1 if is_inlap else 0,
                    incident_tag,
                    incident_detail,
                    lap_id,
                ),
            )

    def repair_rolling_start_traces(self) -> int:
        """
        Retroactively trims GT7 rolling-start pre-approach tails (where Lap 1 began 400-900m
        before Start/Finish) from stored Parquet files and marks those laps for sector/incident
        recomputation so track maps & telemetry graphs align meter-for-meter.
        """
        from app.analysis.trace_alignment import trim_rolling_start_trace
        from app.storage.parquet_store import load_lap_trace

        repaired = 0
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, session_id, lap_time_s, parquet_path FROM laps WHERE parquet_path != ''"
            ).fetchall()

        repaired_sessions: set[int] = set()
        for r in rows:
            p = Path(r["parquet_path"])
            if not p.exists():
                continue
            try:
                df = load_lap_trace(p)
                clean_df, trimmed = trim_rolling_start_trace(df, lap_time_s=float(r["lap_time_s"]))
                if trimmed:
                    clean_df.to_parquet(p, index=False, engine="pyarrow")
                    repaired_sessions.add(int(r["session_id"]))
                    repaired += 1
            except Exception:
                continue

        if repaired_sessions:
            with self._connect() as conn:
                for sid in repaired_sessions:
                    conn.execute(
                        "UPDATE laps SET sectors_source = '', incident_tag = '', incident_detail = '' WHERE session_id = ?",
                        (sid,),
                    )
        return repaired

    def repair_short_start_laps(self) -> int:
        """
        Retroactively marks shortened / offset start-finish Lap 1 entries (e.g., Spa 24h layout where
        Start & Finish are ~650m apart so Lap 1 is ~11s shorter than full laps) as `short_start_lap`
        (`is_outlap = 1, is_valid = 0`) and triggers sector/incident recomputation for affected sessions
        so Lap 1 never becomes a bogus PB or corrupts off-track detection for subsequent laps.
        """
        import math
        from app.storage.parquet_store import load_lap_trace

        repaired = 0
        affected_sessions: set[int] = set()

        for s in self.list_sessions():
            with self._connect() as conn:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM laps WHERE session_id = ? ORDER BY lap_number ASC, id ASC",
                        (s.id,),
                    ).fetchall()
                ]
            if not rows:
                continue
            lap1 = next((r for r in rows if int(r["lap_number"]) == 1 and int(r["is_valid"]) == 1), None)
            if lap1 is None:
                continue

            is_short = False
            # Criterion A: open start/finish loop in stored Parquet trace (> 180m start-to-end gap)
            p_str = str(lap1.get("parquet_path") or "")
            if p_str and Path(p_str).exists():
                try:
                    df = load_lap_trace(p_str)
                    if "pos_x" in df.columns and "pos_z" in df.columns and len(df) >= 20:
                        x0, z0 = float(df["pos_x"].iloc[0]), float(df["pos_z"].iloc[0])
                        x1, z1 = float(df["pos_x"].iloc[-1]), float(df["pos_z"].iloc[-1])
                        if (abs(x0) + abs(z0) > 1.0) and (abs(x1) + abs(z1) > 1.0):
                            if math.hypot(x1 - x0, z1 - z0) > 180.0:
                                is_short = True
                except Exception:
                    pass

            # Criterion B: Lap 1 is impossibly faster (> 5.5% faster) than the median of subsequent laps
            if not is_short:
                other_times = sorted(
                    float(r["lap_time_s"])
                    for r in rows
                    if int(r["lap_number"]) >= 2 and float(r["lap_time_s"]) > 15.0 and not int(r["is_outlap"])
                )
                if len(other_times) >= 2:
                    med_other = other_times[len(other_times) // 2]
                    if float(lap1["lap_time_s"]) < med_other * 0.945:
                        is_short = True

            if is_short:
                with self._connect() as conn:
                    conn.execute(
                        """
                        UPDATE laps
                        SET is_valid = 0,
                            is_outlap = 1,
                            incident_tag = 'short_start_lap',
                            incident_detail = 'Verkürzte Startrunde (versetzte Start-/Ziellinie) — von PB & Referenz ausgeschlossen'
                        WHERE id = ?
                        """,
                        (int(lap1["id"]),),
                    )
                    conn.execute(
                        """
                        UPDATE laps
                        SET sectors_source = '', incident_tag = '', incident_detail = ''
                        WHERE session_id = ? AND id != ?
                        """,
                        (s.id, int(lap1["id"])),
                    )
                affected_sessions.add(s.id)
                repaired += 1

        return repaired

    def backfill_lap_sectors_and_incidents(self) -> int:
        """
        Retroactively computes exact 2m-trace sectors (crucial for GT7 where S2/S3 are NULL
        and S1 holds the previous full lap time) and telemetry incident tags (pit_in, pit_out,
        spin, off_track, sector_outlier) for existing sessions.
        """
        from app.analysis.gt7_catalog import is_gt7_game
        from app.analysis.sector_incident_analyzer import detect_lap_incident, resolve_lap_sectors
        from app.analysis.trace_alignment import has_trace_spatial_gap
        from app.storage.parquet_store import load_lap_trace

        updated_laps = 0
        for s in self.list_sessions():
            with self._connect() as conn:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM laps WHERE session_id = ? ORDER BY lap_number ASC, id ASC",
                        (s.id,),
                    ).fetchall()
                ]
            if not rows:
                continue

            needs_work = any(
                not (r.get("sectors_source") or "")
                or r.get("s2_s") is None
                or r.get("s3_s") is None
                for r in rows
            )
            suspect_gap_corruption = any(
                (r.get("incident_tag") in ("off_track", "pit_out"))
                and ("neben" in str(r.get("incident_detail") or "") or "off line" in str(r.get("incident_detail") or "").lower())
                for r in rows
            )
            if not needs_work and not suspect_gap_corruption:
                continue

            # Pass 1: Load traces & pick fastest INTACT valid lap as spatial FIA timing-line reference
            dfs: dict[int, Optional[object]] = {}
            has_gap_map: dict[int, bool] = {}
            for r in rows:
                df = None
                try:
                    if r.get("parquet_path"):
                        df = load_lap_trace(r["parquet_path"])
                except Exception:
                    df = None
                dfs[r["id"]] = df
                has_gap_map[r["id"]] = has_trace_spatial_gap(df, max_step_m=100.0) if df is not None else False

            if not needs_work and not any(has_gap_map.values()):
                continue

            valid_rows = [r for r in rows if r["is_valid"] and not r["is_outlap"] and not r["is_inlap"]]
            if not valid_rows:
                valid_rows = rows
            intact_valid = [r for r in valid_rows if not has_gap_map.get(r["id"], False)]
            ref_pool = intact_valid if intact_valid else valid_rows
            sorted_valid = sorted(ref_pool, key=lambda r: float(r["lap_time_s"]))
            ref_row = sorted_valid[0] if sorted_valid else None
            ref_df = dfs.get(ref_row["id"]) if ref_row else None
            median_times = sorted(float(r["lap_time_s"]) for r in ref_pool)
            session_median = median_times[len(median_times) // 2] if median_times else None

            resolved: dict[int, tuple[Optional[float], Optional[float], Optional[float], str]] = {}
            for r in rows:
                lid = r["id"]
                resolved[lid] = resolve_lap_sectors(
                    dfs[lid],
                    float(r["lap_time_s"]),
                    r.get("s1_s"),
                    r.get("s2_s"),
                    r.get("s3_s"),
                    track_id=s.track_id,
                    track_name=s.track_name,
                    force_trace=is_gt7_game(s.game),
                    ref_df=None if (ref_row and lid == ref_row["id"]) else ref_df,
                )

            def _min_sec(idx: int) -> Optional[float]:
                vals = [resolved[r["id"]][idx] for r in valid_rows if resolved[r["id"]][idx] is not None]
                return min(vals) if vals else None

            best_sectors = (_min_sec(0), _min_sec(1), _min_sec(2))
            session_has_fuel_burn = any(float(x.get("fuel_used") or 0.0) > 0.5 for x in rows)

            # Pass 2: Detect telemetry incidents (pit_in, pit_out, spin, off_track, sector_outlier)
            for r in rows:
                lid = r["id"]
                s1, s2, s3, src = resolved[lid]
                if (r.get("incident_tag") or "") == "short_start_lap":
                    self.update_lap_analysis_fields(
                        lid,
                        s1_s=s1,
                        s2_s=s2,
                        s3_s=s3,
                        sectors_source=src,
                        is_outlap=True,
                        is_inlap=bool(r["is_inlap"]),
                        incident_tag="short_start_lap",
                        incident_detail=str(
                            r.get("incident_detail")
                            or "Verkürzte Startrunde (versetzte Start-/Ziellinie) — von PB & Referenz ausgeschlossen"
                        ),
                    )
                    updated_laps += 1
                    continue
                df = dfs[lid]
                tag, detail, det_out, det_in = detect_lap_incident(
                    df,
                    lap_number=int(r["lap_number"]),
                    lap_time_s=float(r["lap_time_s"]),
                    is_outlap=bool(r["is_outlap"]),
                    is_inlap=bool(r["is_inlap"]),
                    ref_df=None if (ref_row and lid == ref_row["id"]) else ref_df,
                    session_median_lap_s=session_median,
                    sector_times=(s1, s2, s3),
                    session_best_sectors=best_sectors,
                    fuel_used=float(r.get("fuel_used") or 0.0),
                    session_has_fuel_burn=session_has_fuel_burn,
                )
                self.update_lap_analysis_fields(
                    lid,
                    s1_s=s1,
                    s2_s=s2,
                    s3_s=s3,
                    sectors_source=src,
                    is_outlap=bool(r["is_outlap"]) or det_out,
                    is_inlap=bool(r["is_inlap"]) or det_in,
                    incident_tag=tag,
                    incident_detail=detail,
                )
                updated_laps += 1

        return updated_laps

    def get_clean_fuel_pace_samples(
        self,
        game: str,
        track_id: str,
        car_id: str,
        limit: int = 40,
    ) -> list[tuple[float, float]]:
        """Returns historical clean (fuel_used_l, lap_time_s) pairs for the same game/track/car."""
        if not game or not track_id or not car_id:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT l.fuel_used, l.lap_time_s
                FROM laps l
                JOIN sessions s ON s.id = l.session_id
                WHERE s.game = ? AND s.track_id = ? AND s.car_id = ?
                  AND l.is_valid = 1 AND l.is_outlap = 0 AND l.is_inlap = 0
                  AND COALESCE(l.incident_tag, '') = ''
                  AND l.fuel_used > 0.2 AND l.fuel_used < 85.0
                  AND l.lap_time_s > 20.0 AND l.lap_time_s < 600.0
                ORDER BY l.id DESC
                LIMIT ?
                """,
                (game, track_id, car_id, limit),
            ).fetchall()
        return [(float(r["fuel_used"]), float(r["lap_time_s"])) for r in rows]

    def insert_lap(
        self,
        *,
        session_id: int,
        lap_number: int,
        lap_time_s: float,
        s1_s: Optional[float],
        s2_s: Optional[float],
        s3_s: Optional[float],
        is_valid: bool,
        is_outlap: bool,
        is_inlap: bool,
        max_speed_kmh: float,
        avg_tyre_temp_c: float,
        max_tyre_temp_c: float,
        fuel_used: float,
        parquet_path: str,
        sectors_source: str = "",
        incident_tag: str = "",
        incident_detail: str = "",
        created_at: Optional[str] = None,
    ) -> int:
        now = _utc_now()
        lap_created_at = (created_at or "").strip() or now
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO laps (
                    session_id, lap_number, lap_time_s, s1_s, s2_s, s3_s,
                    sectors_source, is_valid, is_outlap, is_inlap,
                    incident_tag, incident_detail, max_speed_kmh,
                    avg_tyre_temp_c, max_tyre_temp_c, fuel_used,
                    parquet_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    lap_number,
                    lap_time_s,
                    s1_s,
                    s2_s,
                    s3_s,
                    sectors_source,
                    1 if is_valid else 0,
                    1 if is_outlap else 0,
                    1 if is_inlap else 0,
                    incident_tag,
                    incident_detail,
                    max_speed_kmh,
                    avg_tyre_temp_c,
                    max_tyre_temp_c,
                    fuel_used,
                    parquet_path,
                    lap_created_at,
                ),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
            return int(cur.lastrowid)

    def list_sessions(
        self,
        game: Optional[str] = None,
        driver: Optional[str] = None,
        track_id: Optional[str] = None,
        car_id: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        include_imported: bool = False,
    ) -> list[SessionSummary]:
        query = """
            SELECT
                s.*,
                COUNT(l.id) AS lap_count,
                MIN(CASE WHEN l.is_valid = 1 AND l.is_outlap = 0 AND l.is_inlap = 0 THEN l.lap_time_s END) AS best_lap_time_s
            FROM sessions s
            LEFT JOIN laps l ON l.session_id = s.id
        """
        where_clauses: list[str] = []
        params: list[object] = []
        if not include_imported:
            where_clauses.append("COALESCE(s.is_imported, 0) = 0")
        if game:
            where_clauses.append("LOWER(s.game) = LOWER(?)")
            params.append(game)
        if track_id:
            where_clauses.append("LOWER(s.track_id) = LOWER(?)")
            params.append(track_id)
        if car_id:
            where_clauses.append("LOWER(s.car_id) = LOWER(?)")
            params.append(car_id)
        if driver == "__unassigned__":
            where_clauses.append("TRIM(COALESCE(s.driver_label, '')) = ''")
        elif driver:
            where_clauses.append("LOWER(TRIM(COALESCE(s.driver_label, ''))) = LOWER(TRIM(?))")
            params.append(driver)
        if date_from:
            df_val = date_from.strip()
            if len(df_val) == 10:
                df_val = f"{df_val}T00:00:00+00:00"
            where_clauses.append("s.started_at >= ?")
            params.append(df_val)
        if date_to:
            dt_val = date_to.strip()
            if len(dt_val) == 10:
                dt_val = f"{dt_val}T23:59:59.999999+00:00"
            where_clauses.append("s.started_at <= ?")
            params.append(dt_val)
        if where_clauses:
            query += " WHERE " + " AND ".join(where_clauses)
        query += " GROUP BY s.id ORDER BY s.started_at DESC, s.id DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            SessionSummary(
                id=row["id"],
                game=row["game"],
                track_id=row["track_id"],
                track_name=row["track_name"],
                track_length_m=row["track_length_m"],
                car_id=row["car_id"],
                car_model=row["car_model"],
                car_class=row["car_class"],
                session_type=row["session_type"],
                started_at=row["started_at"],
                updated_at=row["updated_at"],
                is_demo=bool(row["is_demo"]),
                is_imported=bool(row["is_imported"]) if "is_imported" in row.keys() else False,
                driver_label=row["driver_label"] if "driver_label" in row.keys() else "",
                reference_notes=row["reference_notes"] if "reference_notes" in row.keys() else "",
                lap_count=int(row["lap_count"] or 0),
                best_lap_time_s=row["best_lap_time_s"],
            )
            for row in rows
        ]

    def list_session_drivers(self) -> tuple[list[str], bool]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT TRIM(COALESCE(driver_label, '')) AS drv
                FROM sessions
                WHERE COALESCE(is_imported, 0) = 0
                ORDER BY LOWER(drv) ASC
                """
            ).fetchall()
        drivers: list[str] = []
        has_unassigned = False
        for r in rows:
            val = str(r["drv"] or "").strip()
            if not val:
                has_unassigned = True
            else:
                drivers.append(val)
        return drivers, has_unassigned

    def list_session_filter_options(self, game: Optional[str] = None) -> dict:
        where_sql = "WHERE COALESCE(is_imported, 0) = 0"
        params: list[object] = []
        if game:
            where_sql += " AND LOWER(game) = LOWER(?)"
            params.append(game)

        with self._connect() as conn:
            d_rows = conn.execute(
                f"""
                SELECT DISTINCT TRIM(COALESCE(driver_label, '')) AS drv
                FROM sessions
                {where_sql}
                ORDER BY LOWER(drv) ASC
                """,
                params,
            ).fetchall()
            t_rows = conn.execute(
                f"""
                SELECT track_id, MAX(track_name) AS track_name, COUNT(*) AS cnt
                FROM sessions
                {where_sql} AND TRIM(track_id) != ''
                GROUP BY LOWER(track_id)
                ORDER BY LOWER(MAX(track_name)) ASC
                """,
                params,
            ).fetchall()
            c_rows = conn.execute(
                f"""
                SELECT car_id, MAX(car_model) AS car_model, COUNT(*) AS cnt
                FROM sessions
                {where_sql} AND TRIM(car_id) != ''
                GROUP BY LOWER(car_id)
                ORDER BY LOWER(MAX(car_model)) ASC
                """,
                params,
            ).fetchall()

        drivers: list[str] = []
        has_unassigned = False
        for r in d_rows:
            val = str(r["drv"] or "").strip()
            if not val:
                has_unassigned = True
            else:
                drivers.append(val)

        return {
            "drivers": drivers,
            "has_unassigned": has_unassigned,
            "tracks": [
                {"track_id": r["track_id"], "track_name": r["track_name"] or r["track_id"], "count": int(r["cnt"])}
                for r in t_rows
            ],
            "cars": [
                {"car_id": r["car_id"], "car_model": r["car_model"] or r["car_id"], "count": int(r["cnt"])}
                for r in c_rows
            ],
        }

    def update_session_driver(self, session_id: int, driver_label: str) -> Optional[SessionSummary]:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE sessions SET driver_label = ?, updated_at = ? WHERE id = ?",
                (driver_label.strip(), _utc_now(), session_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_session(session_id)

    def update_reference_metadata(
        self,
        session_id: int,
        *,
        driver_label: Optional[str] = None,
        reference_notes: Optional[str] = None,
    ) -> Optional[dict]:
        fields: list[str] = []
        params: list[object] = []
        if driver_label is not None:
            fields.append("driver_label = ?")
            params.append(driver_label.strip())
        if reference_notes is not None:
            fields.append("reference_notes = ?")
            params.append(reference_notes.strip())
        if not fields:
            return None
        fields.append("updated_at = ?")
        params.append(_utc_now())
        params.append(session_id)
        with self._connect() as conn:
            cur = conn.execute(
                f"UPDATE sessions SET {', '.join(fields)} WHERE id = ? AND is_imported = 1",
                params,
            )
            if cur.rowcount == 0:
                return None
        refs = [r for r in self.list_imported_reference_laps() if r["session_id"] == session_id]
        return refs[0] if refs else None

    def get_session(self, session_id: int) -> Optional[SessionSummary]:
        sessions = [s for s in self.list_sessions(include_imported=True) if s.id == session_id]
        return sessions[0] if sessions else None

    def list_laps(self, session_id: int) -> list[LapSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM laps WHERE session_id = ? ORDER BY lap_number ASC, id ASC",
                (session_id,),
            ).fetchall()

        valid_times = [
            row["lap_time_s"]
            for row in rows
            if row["is_valid"] and not row["is_outlap"] and not row["is_inlap"]
        ]
        best_time = min(valid_times) if valid_times else None

        return [
            LapSummary(
                id=row["id"],
                session_id=row["session_id"],
                lap_number=row["lap_number"],
                lap_time_s=row["lap_time_s"],
                s1_s=row["s1_s"],
                s2_s=row["s2_s"],
                s3_s=row["s3_s"],
                sectors_source=row["sectors_source"] if "sectors_source" in row.keys() else "",
                is_valid=bool(row["is_valid"]),
                is_outlap=bool(row["is_outlap"]),
                is_inlap=bool(row["is_inlap"]),
                incident_tag=row["incident_tag"] if "incident_tag" in row.keys() else "",
                incident_detail=row["incident_detail"] if "incident_detail" in row.keys() else "",
                max_speed_kmh=row["max_speed_kmh"],
                avg_tyre_temp_c=row["avg_tyre_temp_c"],
                max_tyre_temp_c=row["max_tyre_temp_c"],
                fuel_used=row["fuel_used"],
                delta_to_best_s=round(row["lap_time_s"] - best_time, 3) if best_time is not None else None,
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_lap_row(self, lap_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM laps WHERE id = ?", (lap_id,)).fetchone()
        return dict(row) if row else None

    def get_best_reference_lap_id(
        self,
        session_id: int,
        exclude_lap_id: Optional[int] = None,
        all_time: bool = False,
    ) -> Optional[int]:
        session = self.get_session(session_id)
        if not session:
            return None

        with self._connect() as conn:
            if all_time:
                query = """
                    SELECT l.id
                    FROM laps l
                    JOIN sessions s ON s.id = l.session_id
                    WHERE s.game = ? AND s.track_id = ? AND s.car_id = ?
                      AND l.is_valid = 1 AND l.is_outlap = 0 AND l.is_inlap = 0
                """
                params: list[object] = [session.game, session.track_id, session.car_id]
            else:
                query = """
                    SELECT l.id
                    FROM laps l
                    WHERE l.session_id = ?
                      AND l.is_valid = 1 AND l.is_outlap = 0 AND l.is_inlap = 0
                """
                params = [session_id]

            if exclude_lap_id is not None:
                query += " AND l.id != ?"
                params.append(exclude_lap_id)

            query += " ORDER BY l.lap_time_s ASC LIMIT 1"
            row = conn.execute(query, params).fetchone()
            return int(row["id"]) if row else None

    def save_debrief(
        self,
        *,
        lap_id: int,
        reference_lap_id: int,
        headline: str,
        radio_script: str,
        detailed_markdown: str,
        focus_corners: list[str],
        model_used: str,
        audio_path: Optional[str] = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO debriefs (
                    lap_id, reference_lap_id, headline, radio_script,
                    detailed_markdown, focus_corners_json, model_used, audio_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(lap_id, reference_lap_id) DO UPDATE SET
                    headline = excluded.headline,
                    radio_script = excluded.radio_script,
                    detailed_markdown = excluded.detailed_markdown,
                    focus_corners_json = excluded.focus_corners_json,
                    model_used = excluded.model_used,
                    audio_path = COALESCE(excluded.audio_path, debriefs.audio_path),
                    created_at = excluded.created_at
                """,
                (
                    lap_id,
                    reference_lap_id,
                    headline,
                    radio_script,
                    detailed_markdown,
                    json.dumps(focus_corners, ensure_ascii=False),
                    model_used,
                    audio_path,
                    now,
                ),
            )

    def get_debrief(self, lap_id: int, reference_lap_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM debriefs WHERE lap_id = ? AND reference_lap_id = ?",
                (lap_id, reference_lap_id),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["focus_corners"] = json.loads(d.pop("focus_corners_json") or "[]")
        return d

    def has_any_sessions(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM sessions").fetchone()
            return bool(row and row["cnt"] > 0)

    def list_imported_reference_laps(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    l.id AS lap_id,
                    l.session_id,
                    l.lap_number,
                    l.lap_time_s,
                    l.s1_s,
                    l.s2_s,
                    l.s3_s,
                    l.max_speed_kmh,
                    s.game,
                    s.track_id,
                    s.track_name,
                    s.car_id,
                    s.car_model,
                    s.driver_label,
                    COALESCE(s.reference_notes, '') AS reference_notes,
                    l.created_at
                FROM laps l
                JOIN sessions s ON s.id = l.session_id
                WHERE s.is_imported = 1
                ORDER BY l.lap_time_s ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_session(self, session_id: int) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT parquet_path FROM laps WHERE session_id = ?",
                (session_id,),
            ).fetchall()
            paths = [r["parquet_path"] for r in rows if r["parquet_path"]]
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        return paths

    def cleanup_empty_sessions(self) -> int:
        """Removes orphaned 0-lap non-imported ghost sessions (e.g. aborted GT7_NATIVE placeholders)."""
        with self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM sessions
                WHERE is_imported = 0
                  AND is_demo = 0
                  AND NOT EXISTS (SELECT 1 FROM laps WHERE laps.session_id = sessions.id)
                """
            )
            return int(cur.rowcount or 0)

    def rename_driver_label(self, old_name: str, new_name: str) -> int:
        """Migrates all historical sessions from `old_name` to `new_name` (case-insensitive match)."""
        old_clean = (old_name or "").strip()
        new_clean = (new_name or "").strip()
        if not old_clean or not new_clean:
            return 0
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE sessions
                SET driver_label = ?
                WHERE lower(trim(driver_label)) = lower(?)
                """,
                (new_clean, old_clean),
            )
            return int(cur.rowcount or 0)
