from __future__ import annotations

import asyncio
from collections import Counter
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

import numpy as np
import pandas as pd

from app.analysis.gt7_catalog import (
    identify_gt7_track,
    is_gt7_game,
    is_placeholder_track,
    resolve_gt7_car,
)
from app.analysis.sector_incident_analyzer import detect_lap_incident, resolve_lap_sectors
from app.analysis.trace_alignment import has_trace_spatial_gap, trim_rolling_start_frames
from app.models import TelemetryFrame
from app.storage.db import Database
from app.storage.parquet_store import load_lap_trace, save_lap_trace

logger = logging.getLogger(__name__)

GRID_STEP_M = 2.0


def parse_gear(gear_str: str) -> int:
    if not gear_str:
        return 0
    g = gear_str.strip().upper()
    if g == "R":
        return -1
    if g == "N":
        return 0
    try:
        return int(g)
    except ValueError:
        return 0


@dataclass
class _ActiveLapBuffer:
    frames: list[TelemetryFrame] = field(default_factory=list)
    cum_dist_m: list[float] = field(default_factory=list)
    started_in_pit: bool = False
    invalidated: bool = False
    start_fuel: float = 0.0
    lap_number: int = 1


class LapSlicer:
    """
    Collects 60Hz TelemetryFrames from SimHub, tracks session boundaries,
    normalizes completed laps onto a uniform 2-meter distance grid
    (with automatic 3D-coordinate / speed integration fallback for GT7),
    and stores them in SQLite + Parquet.
    """

    def __init__(
        self,
        db: Database,
        on_lap_completed: Optional[Callable[[int, int, bool], Awaitable[None]]] = None,
        get_active_driver: Optional[Callable[[], str]] = None,
    ) -> None:
        self.db = db
        self.on_lap_completed = on_lap_completed
        self.get_active_driver = get_active_driver

        self._session_id: Optional[int] = None
        self._session_key: Optional[tuple[str, str, str, str]] = None
        self._pending_session_meta: Optional[dict] = None
        self._buf: Optional[_ActiveLapBuffer] = None
        self._last_frame: Optional[TelemetryFrame] = None
        self._last_frame_mono: float = 0.0
        self._lap_counter: int = 0
        self._saved_laps_in_session: int = 0
        self._last_saved_lap_number: int = 0
        self._bg_tasks: set[asyncio.Task] = set()
        self._estimated_track_length_m: float = 0.0
        self._is_gt7_session: bool = False
        self._track_identified_partial: bool = False
        self._track_identified_full: bool = False
        self._confirmed_gt7_track_id: str = ""
        self.current_track_name: str = ""
        self.current_car_model: str = ""

    def _is_session_restart_or_gap(self, prev: TelemetryFrame, curr: TelemetryFrame, now_mono: float) -> tuple[bool, str]:
        """
        Detects when the driver exited to menu, restarted an event, or teleported to another track
        while SimHub kept the same synthetic track_id (common on GT7 where DT__... persists all day!).
        Carefully preserves mid-race GT7 pauses (same lap & position) and GT7 pit-stop cutscenes (200m).
        """
        # Compute 3D jump first so pause-resume vs menu-change can be distinguished cleanly
        jump_m = 0.0
        if (
            curr.pos_x is not None
            and curr.pos_z is not None
            and prev.pos_x is not None
            and prev.pos_z is not None
            and not (curr.is_in_pit or curr.is_in_pit_lane or prev.is_in_pit or prev.is_in_pit_lane)
        ):
            jump_m = math.hypot(curr.pos_x - prev.pos_x, curr.pos_z - prev.pos_z)

        # 1. Lap counter jumped backwards (race / time-trial restart!)
        if prev.completed_laps > 0 and curr.completed_laps < prev.completed_laps:
            return (True, f"completed_laps reset {prev.completed_laps}->{curr.completed_laps}")
        if prev.current_lap >= 2 and 0 < curr.current_lap < prev.current_lap:
            return (True, f"current_lap reset {prev.current_lap}->{curr.current_lap}")

        # 2. Telemetry silence:
        # - >= 300s (5 min) -> always new session
        # - >= 45s ONLY if car moved > 120m or lap reset to 0/1 (ignores simple GT7 mid-race Pause/Unpause!)
        ts_gap_s = ((curr.ts_ms - prev.ts_ms) / 1000.0) if (curr.ts_ms > 0 and prev.ts_ms > 0) else 0.0
        mono_gap_s = (now_mono - self._last_frame_mono) if self._last_frame_mono > 0 else 0.0
        gap_s = max(ts_gap_s, mono_gap_s)
        if gap_s >= 300.0:
            return (True, f"long telemetry gap {gap_s:.0f}s")
        if gap_s >= 45.0 and (jump_m > 120.0 or curr.current_lap <= 1):
            return (True, f"menu/event gap {gap_s:.0f}s")

        # 3. Massive 3D coordinate teleport (> 600m = track change, or > 150m on Lap 0/1 restart)
        # Note: GT7 pit-stop cutscenes can teleport 150-1200m mid-race (lap >= 2, same/next lap)
        # on long pit lanes (Spa, Le Mans, Nordschleife) while exiting at pit speed (<= 95 km/h) or after refueling!
        mid_race_pit_cutscene = (
            prev.current_lap >= 2
            and curr.current_lap in (prev.current_lap, prev.current_lap + 1)
            and (curr.speed_kmh <= 95.0 or curr.fuel > prev.fuel + 1.5)
        )
        max_jump_m = 1500.0 if mid_race_pit_cutscene else 600.0
        if jump_m > max_jump_m or (jump_m > 150.0 and curr.current_lap <= 1):
            return (True, f"3D teleport {jump_m:.0f}m")

        return (False, "")

    async def process_frame(self, frame: TelemetryFrame) -> Optional[int]:
        if frame.is_replay:
            return None
        if not frame.track_id and not frame.track_name:
            return None

        now_mono = time.monotonic()
        track_id = frame.track_id or frame.track_name
        car_id = frame.car_id or frame.car_model or "UnknownCar"
        driver_label = (self.get_active_driver() if self.get_active_driver else "").strip()
        session_key = (frame.game, track_id, car_id, driver_label)

        # Start new session if game, track, car, or logged-in driver changed
        if session_key != self._session_key:
            self._start_new_session(frame, session_key)
        elif self._last_frame is not None:
            restarted, reason = self._is_session_restart_or_gap(self._last_frame, frame, now_mono)
            if restarted:
                if self._saved_laps_in_session > 0:
                    logger.info(
                        "Detected session boundary (%s) after %s saved lap(s) — starting fresh session",
                        reason,
                        self._saved_laps_in_session,
                    )
                    self._start_new_session(frame, session_key)
                else:
                    # No laps saved yet in this session: cleanly discard partial pre-restart buffer & reset counters
                    logger.info("Resetting active lap buffer (%s)", reason)
                    self._buf = None
                    self._last_frame = None
                    self._lap_counter = 0
                    if self._is_gt7_session:
                        self._track_identified_partial = False
                        self._track_identified_full = False
                        self._confirmed_gt7_track_id = ""
                        self._estimated_track_length_m = max(frame.track_length_m, 0.0)

        if self._buf is None:
            self._begin_lap(frame)

        assert self._buf is not None
        prev = self._last_frame
        completed_lap_id: Optional[int] = None

        if prev is not None and self._is_lap_transition(prev, frame):
            completed_lap_id = await self._finalize_current_lap(frame)
            self._begin_lap(frame)

        self._append_frame(frame, prev)
        self._last_frame = frame
        self._last_frame_mono = now_mono
        return completed_lap_id

    def _start_new_session(self, frame: TelemetryFrame, key: tuple[str, str, str, str]) -> None:
        self._session_key = key
        self._lap_counter = 0
        self._saved_laps_in_session = 0
        self._last_saved_lap_number = 0
        self._estimated_track_length_m = max(frame.track_length_m, 0.0)
        self._is_gt7_session = is_gt7_game(frame.game)
        self._track_identified_partial = not is_placeholder_track(key[1], frame.track_name or key[1])
        self._track_identified_full = self._track_identified_partial
        self._confirmed_gt7_track_id = ""

        car_model = frame.car_model or key[2]
        car_class = frame.car_class
        if self._is_gt7_session:
            car_model, car_class = resolve_gt7_car(key[2], car_model, car_class)

        track_name = frame.track_name or key[1]
        self.current_track_name = track_name
        self.current_car_model = car_model

        # Defer DB persistence until the 1st real lap completes so abandoned/menu/car-swap
        # sessions NEVER leave empty "GT7_NATIVE (0R • 0.0km)" ghost entries in SQLite.
        self._session_id = None
        self._pending_session_meta = {
            "game": frame.game,
            "track_id": key[1],
            "track_name": track_name,
            "track_length_m": self._estimated_track_length_m,
            "car_id": key[2],
            "car_model": car_model,
            "car_class": car_class,
            "session_type": frame.session_type,
            "driver_label": key[3],
        }
        self._buf = None
        self._last_frame = None
        logger.info(
            "Prepared live telemetry session (%s | %s | %s | driver=%s; will persist on lap 1)",
            key[0],
            track_name,
            car_model,
            key[3] or "Nicht angemeldet",
        )

    def _ensure_session_persisted(self, track_len: float) -> int:
        if self._session_id is not None:
            return self._session_id
        meta = self._pending_session_meta or {}
        final_len = round(max(float(meta.get("track_length_m") or 0.0), track_len), 1)
        self._session_id = self.db.create_session(
            game=str(meta.get("game") or (self._session_key[0] if self._session_key else "Unknown")),
            track_id=str(meta.get("track_id") or (self._session_key[1] if self._session_key else "")),
            track_name=str(meta.get("track_name") or self.current_track_name or "Unknown Track"),
            track_length_m=final_len,
            car_id=str(meta.get("car_id") or (self._session_key[2] if self._session_key else "UnknownCar")),
            car_model=str(meta.get("car_model") or self.current_car_model or "UnknownCar"),
            car_class=str(meta.get("car_class") or ""),
            session_type=str(meta.get("session_type") or ""),
            driver_label=str(meta.get("driver_label") or (self._session_key[3] if self._session_key else "")),
        )
        logger.info(
            "Persisted telemetry session #%s (%s | %s | %s | %.0fm)",
            self._session_id,
            meta.get("game"),
            meta.get("track_name"),
            meta.get("car_model"),
            final_len,
        )
        return self._session_id

    def _begin_lap(self, frame: TelemetryFrame) -> None:
        self._lap_counter += 1
        lap_num = frame.current_lap if frame.current_lap > 0 else self._lap_counter
        # Guard against sims (esp. GT7) where completed_laps increments 1 frame before current_lap updates:
        # guarantee strictly increasing lap numbers within a single session so laps never collide!
        if self._last_saved_lap_number > 0 and lap_num <= self._last_saved_lap_number:
            lap_num = self._last_saved_lap_number + 1
        self._buf = _ActiveLapBuffer(
            started_in_pit=frame.is_in_pit or frame.is_in_pit_lane,
            invalidated=frame.lap_invalidated or (not frame.is_lap_valid),
            start_fuel=frame.fuel,
            lap_number=lap_num,
        )

    def _append_frame(self, frame: TelemetryFrame, prev: Optional[TelemetryFrame]) -> None:
        assert self._buf is not None
        if frame.lap_invalidated or not frame.is_lap_valid:
            self._buf.invalidated = True

        # Compute incremental distance (used as GT7 / missing TrackPositionPercent fallback)
        if not self._buf.cum_dist_m:
            dist = 0.0
        else:
            prev_dist = self._buf.cum_dist_m[-1]
            step = 0.0
            if (
                prev is not None
                and frame.pos_x is not None
                and frame.pos_z is not None
                and prev.pos_x is not None
                and prev.pos_z is not None
            ):
                dx = frame.pos_x - prev.pos_x
                dz = frame.pos_z - prev.pos_z
                dy = (frame.pos_y - prev.pos_y) if (frame.pos_y is not None and prev.pos_y is not None) else 0.0
                step = math.sqrt(dx * dx + dy * dy + dz * dz)
                # Guard against teleport/reset jumps
                if step > 40.0:
                    step = 0.0
            elif prev is not None and frame.ts_ms > prev.ts_ms:
                dt = min((frame.ts_ms - prev.ts_ms) / 1000.0, 0.25)
                step = max(frame.speed_kmh, 0.0) / 3.6 * dt
            dist = prev_dist + step

        # Capture first valid fuel reading of the lap (guards against GT7 fuel=0 right after pause)
        if self._buf.start_fuel <= 0.05 and frame.fuel > 0.05:
            self._buf.start_fuel = frame.fuel

        self._buf.frames.append(frame)
        self._buf.cum_dist_m.append(dist)

        # Live GT7 track identification during Lap 1 (wait until >= 450m driven so corners make match unambiguous!)
        if (
            self._is_gt7_session
            and not self._track_identified_partial
            and len(self._buf.frames) >= 90
            and len(self._buf.frames) % 30 == 0
            and dist > 450.0
        ):
            xs = np.array([f.pos_x or 0.0 for f in self._buf.frames], dtype=np.float64)
            zs = np.array([f.pos_z or 0.0 for f in self._buf.frames], dtype=np.float64)
            match = identify_gt7_track(xs, zs, full_lap=False)
            if match:
                self._track_identified_partial = True
                self.current_track_name = match.track_name
                if match.length_m > 300.0:
                    self._estimated_track_length_m = match.length_m
                if self._pending_session_meta is not None:
                    self._pending_session_meta["track_id"] = match.track_id
                    self._pending_session_meta["track_name"] = match.track_name
                    if match.length_m > 300.0:
                        self._pending_session_meta["track_length_m"] = match.length_m
                if self._session_id is not None:
                    self.db.update_session_metadata(
                        self._session_id,
                        track_id=match.track_id,
                        track_name=match.track_name,
                        track_length_m=match.length_m,
                    )
                logger.info(
                    "Live-identified GT7 track for session #%s: %s (%.0fm, err=%.1fm)",
                    self._session_id if self._session_id is not None else "pending",
                    match.track_name,
                    match.length_m,
                    match.mean_error_m,
                )

    def _is_lap_transition(self, prev: TelemetryFrame, curr: TelemetryFrame) -> bool:
        assert self._buf is not None
        if len(self._buf.frames) < 40:
            return False

        # Primary: SimHub completed_laps or current_lap incremented
        if curr.completed_laps > prev.completed_laps and prev.completed_laps >= 0:
            return True
        if curr.current_lap > prev.current_lap and prev.current_lap > 0:
            return True

        # Secondary: TrackPositionPercent wrap-around (e.g., 0.96 -> 0.02)
        if prev.track_pos_pct > 0.85 and curr.track_pos_pct < 0.15:
            elapsed = self._estimate_elapsed_s(self._buf.frames)
            if elapsed > 20.0:
                return True

        return False

    @staticmethod
    def _estimate_elapsed_s(frames: list[TelemetryFrame]) -> float:
        if len(frames) < 2:
            return 0.0
        ts_delta = (frames[-1].ts_ms - frames[0].ts_ms) / 1000.0
        if ts_delta > 1.0:
            return ts_delta
        return max(f.current_lap_time_s for f in frames)

    async def _finalize_current_lap(self, next_frame: TelemetryFrame) -> Optional[int]:
        assert self._buf is not None
        frames = self._buf.frames
        cum_dist = self._buf.cum_dist_m
        if len(frames) < 60:
            if self._saved_laps_in_session == 0:
                self._lap_counter = 0
            return None

        # Trim GT7 rolling-start pre-approach (where Lap 1 starts 400-900m before Start/Finish!)
        frames, cum_dist, was_trimmed = trim_rolling_start_frames(frames, cum_dist)
        if was_trimmed:
            logger.info(
                "Trimmed rolling-start approach before Start/Finish on lap #%s (%s frames remaining)",
                self._buf.lap_number,
                len(frames),
            )

        # Determine lap time: prefer SimHub's official last_lap_time_s if sane
        raw_elapsed = self._estimate_elapsed_s(frames)
        lap_time_s = (
            next_frame.last_lap_time_s
            if 15.0 < next_frame.last_lap_time_s < 900.0
            else max(frames[-1].current_lap_time_s, raw_elapsed)
        )
        if lap_time_s < 15.0:
            if self._saved_laps_in_session == 0:
                self._lap_counter = 0
            return None

        # Resolve authoritative lap number from the actual driven frames (mode of current_lap > 0),
        # preventing GT7 pre-start rolling approaches (current_lap=0) or discarded pre-race restarts
        # from inflating the very first saved lap to #2, #3, or #5!
        pos_laps = [f.current_lap for f in frames if f.current_lap > 0]
        if pos_laps:
            counts = Counter(pos_laps)
            max_cnt = max(counts.values())
            resolved_lap_num = min(k for k, v in counts.items() if v == max_cnt)
        else:
            resolved_lap_num = self._saved_laps_in_session + 1
        if self._last_saved_lap_number > 0 and resolved_lap_num <= self._last_saved_lap_number:
            resolved_lap_num = self._last_saved_lap_number + 1
        self._buf.lap_number = resolved_lap_num

        # Full-lap GT7 track disambiguation + automatic session split if driver changed GT7 track under same DT__ id!
        if self._is_gt7_session:
            xs = np.array([f.pos_x or 0.0 for f in frames], dtype=np.float64)
            zs = np.array([f.pos_z or 0.0 for f in frames], dtype=np.float64)
            cum_len = cum_dist[-1] if cum_dist else None
            match = identify_gt7_track(xs, zs, lap_length_m=cum_len, full_lap=True)
            if match:
                # If this session ALREADY had saved laps on a DIFFERENT confirmed GT7 track, split into a new session!
                if (
                    self._confirmed_gt7_track_id
                    and match.track_id != self._confirmed_gt7_track_id
                    and self._saved_laps_in_session > 0
                    and self._session_key is not None
                ):
                    logger.info(
                        "GT7 track changed mid-stream (%s -> %s) under same SimHub ID — starting new session",
                        self._confirmed_gt7_track_id,
                        match.track_id,
                    )
                    preserved_buf = self._buf
                    self._start_new_session(frames[0], self._session_key)
                    self._buf = preserved_buf
                    self._buf.lap_number = 1

                self._track_identified_partial = True
                self._track_identified_full = True
                self._confirmed_gt7_track_id = match.track_id
                self.current_track_name = match.track_name
                if match.length_m > 300.0:
                    self._estimated_track_length_m = match.length_m
                if self._pending_session_meta is not None:
                    self._pending_session_meta["track_id"] = match.track_id
                    self._pending_session_meta["track_name"] = match.track_name
                    if match.length_m > 300.0:
                        self._pending_session_meta["track_length_m"] = match.length_m
                if self._session_id is not None:
                    self.db.update_session_metadata(
                        self._session_id,
                        track_id=match.track_id,
                        track_name=match.track_name,
                        track_length_m=match.length_m,
                    )
                logger.info(
                    "Confirmed GT7 track for session #%s: %s (%.0fm, err=%.1fm)",
                    self._session_id if self._session_id is not None else "pending",
                    match.track_name,
                    match.length_m,
                    match.mean_error_m,
                )

        # Determine track length
        if self._is_gt7_session and self._track_identified_full and self._estimated_track_length_m > 300.0:
            track_len = self._estimated_track_length_m
        else:
            track_len = max(
                next_frame.track_length_m,
                self._estimated_track_length_m,
                cum_dist[-1] if cum_dist else 0.0,
            )
            if track_len < 300.0:
                return None
            if track_len > self._estimated_track_length_m:
                self._estimated_track_length_m = track_len
                if self._pending_session_meta is not None:
                    self._pending_session_meta["track_length_m"] = round(track_len, 1)
                if self._session_id is not None:
                    self.db.update_session_track_length(self._session_id, round(track_len, 1))

        # Build distance axis (prefer TrackPositionPercent/Meters, fallback to cum_dist_m for GT7)
        pcts = np.array([f.track_pos_pct for f in frames], dtype=np.float64)
        pct_span = float(np.nanmax(pcts) - np.nanmin(pcts)) if len(pcts) else 0.0
        if pct_span > 0.65:
            # Handle occasional leading wrap values from previous lap
            raw_dist = pcts * track_len
        else:
            raw_dist = np.array(cum_dist, dtype=np.float64)
            if raw_dist[-1] > 100.0:
                raw_dist = raw_dist * (track_len / raw_dist[-1])

        df = self._resample_to_distance_grid(frames, raw_dist, track_len, lap_time_s)
        if df is None or len(df) < 50:
            return None

        # Only persist the session to SQLite once we have a genuine, resampled lap ready to save!
        session_id = self._ensure_session_persisted(track_len)

        is_inlap = next_frame.is_in_pit or next_frame.is_in_pit_lane or frames[-1].is_in_pit_lane
        is_outlap = self._buf.started_in_pit

        # Detect shortened / offset start-finish opening laps (e.g., Spa 24h Endurance layout where
        # Lap 1 starts ~650m after the F1 timing line -> ~11s shorter than a real lap!).
        # Keep Lap 1 visible in the session list, but exclude it from PB & spatial reference traces.
        is_short_start_lap = False
        if self._buf.lap_number == 1 and len(frames) >= 2:
            f0, f1 = frames[0], frames[-1]
            if (
                f0.pos_x is not None
                and f0.pos_z is not None
                and f1.pos_x is not None
                and f1.pos_z is not None
                and (abs(f0.pos_x) + abs(f0.pos_z) > 1.0)
                and (abs(f1.pos_x) + abs(f1.pos_z) > 1.0)
            ):
                sf_gap_m = math.hypot(f1.pos_x - f0.pos_x, f1.pos_z - f0.pos_z)
                if sf_gap_m > 180.0:
                    is_short_start_lap = True
            driven_m = cum_dist[-1] if cum_dist else 0.0
            if not is_short_start_lap and track_len > 500.0 and driven_m > 200.0 and driven_m < track_len * 0.93:
                is_short_start_lap = True
        if is_short_start_lap:
            is_outlap = True

        # Compare against session's existing clean laps (excluding pit/spin/off-track laps!)
        existing_laps = self.db.list_laps(session_id)
        clean_prev = [
            l
            for l in existing_laps
            if l.is_valid and not l.is_outlap and not l.is_inlap and not (l.incident_tag or "")
        ]
        ref_df = None
        session_median: Optional[float] = None
        best_sectors: Optional[tuple[Optional[float], Optional[float], Optional[float]]] = None
        if clean_prev:
            sorted_prev = sorted(clean_prev, key=lambda l: l.lap_time_s)
            session_median = sorted_prev[len(sorted_prev) // 2].lap_time_s
            b1_vals = [l.s1_s for l in clean_prev if l.s1_s is not None]
            b2_vals = [l.s2_s for l in clean_prev if l.s2_s is not None]
            b3_vals = [l.s3_s for l in clean_prev if l.s3_s is not None]
            best_sectors = (
                min(b1_vals) if b1_vals else None,
                min(b2_vals) if b2_vals else None,
                min(b3_vals) if b3_vals else None,
            )
            for cand in sorted_prev:
                cand_row = self.db.get_lap_row(cand.id)
                if cand_row and cand_row.get("parquet_path"):
                    try:
                        cand_df = load_lap_trace(cand_row["parquet_path"])
                    except Exception:
                        cand_df = None
                    if cand_df is not None and not has_trace_spatial_gap(cand_df, max_step_m=100.0):
                        ref_df = cand_df
                        break

        # Compute exact sectors (official SimHub S1/S2/S3 if valid, otherwise spatial FIA-line 2m-trace sectors for GT7)
        track_id = (
            str(self._pending_session_meta.get("track_id"))
            if self._pending_session_meta and self._pending_session_meta.get("track_id")
            else (self._session_key[1] if self._session_key else "")
        )
        s1_s, s2_s, s3_s, sectors_source = resolve_lap_sectors(
            df,
            lap_time_s,
            next_frame.s1_last_s,
            next_frame.s2_last_s,
            next_frame.s3_last_s,
            track_id=track_id,
            track_name=self.current_track_name,
            force_trace=self._is_gt7_session,
            ref_df=ref_df,
        )

        end_fuel = 0.0
        for f_tail in reversed(frames):
            if f_tail.fuel > 0.05:
                end_fuel = f_tail.fuel
                break
        fuel_used = max(0.0, self._buf.start_fuel - end_fuel) if (self._buf.start_fuel > 0.05 and end_fuel > 0.05) else 0.0
        valid_fuels = [f.fuel for f in frames if f.fuel > 0.05 and f.speed_kmh >= 0.0]
        min_fuel_in_lap = min(valid_fuels) if valid_fuels else 0.0
        refueled_in_lap = bool(
            (self._buf.start_fuel > 0.05 and end_fuel > self._buf.start_fuel + 1.5)
            or (min_fuel_in_lap > 0.05 and end_fuel > min_fuel_in_lap + 2.5)
        )
        session_has_fuel_burn = any(l.fuel_used > 0.5 for l in existing_laps) or (fuel_used > 0.5)

        incident_tag, incident_detail, det_outlap, det_inlap = detect_lap_incident(
            df,
            lap_number=self._buf.lap_number,
            lap_time_s=lap_time_s,
            is_outlap=is_outlap,
            is_inlap=is_inlap,
            ref_df=ref_df,
            session_median_lap_s=session_median,
            sector_times=(s1_s, s2_s, s3_s),
            session_best_sectors=best_sectors,
            fuel_used=fuel_used,
            session_has_fuel_burn=session_has_fuel_burn,
            refueled_in_lap=refueled_in_lap,
        )
        is_outlap = is_outlap or det_outlap
        is_inlap = is_inlap or det_inlap
        if is_short_start_lap:
            incident_tag = "short_start_lap"
            incident_detail = "Verkürzte Startrunde (versetzte Start-/Ziellinie) — von PB & Referenz ausgeschlossen"
            is_outlap = True
        is_valid = (not self._buf.invalidated) and (not is_outlap) and (not is_inlap) and (not is_short_start_lap)

        tyre_cols = ["tyre_temp_fl", "tyre_temp_fr", "tyre_temp_rl", "tyre_temp_rr"]
        tyre_vals = df[tyre_cols].to_numpy()
        valid_tyres = tyre_vals[tyre_vals > 1.0]
        avg_tyre = float(np.mean(valid_tyres)) if valid_tyres.size else 0.0
        max_tyre = float(np.max(valid_tyres)) if valid_tyres.size else 0.0

        parquet_path = save_lap_trace(self._session_id, self._buf.lap_number, df)

        lap_id = self.db.insert_lap(
            session_id=self._session_id,
            lap_number=self._buf.lap_number,
            lap_time_s=round(lap_time_s, 4),
            s1_s=s1_s,
            s2_s=s2_s,
            s3_s=s3_s,
            sectors_source=sectors_source,
            is_valid=is_valid,
            is_outlap=is_outlap,
            is_inlap=is_inlap,
            incident_tag=incident_tag,
            incident_detail=incident_detail,
            max_speed_kmh=round(float(df["speed_kmh"].max()), 2),
            avg_tyre_temp_c=round(avg_tyre, 1),
            max_tyre_temp_c=round(max_tyre, 1),
            fuel_used=round(fuel_used, 3),
            parquet_path=str(parquet_path),
        )

        self._saved_laps_in_session += 1
        self._last_saved_lap_number = max(self._last_saved_lap_number, self._buf.lap_number)

        logger.info(
            "Saved lap #%s (id=%s) time=%.3fs s1=%s s2=%s s3=%s (%s) valid=%s incident=%s",
            self._buf.lap_number,
            lap_id,
            lap_time_s,
            s1_s,
            s2_s,
            s3_s,
            sectors_source or "-",
            is_valid,
            incident_tag or "clean",
        )

        if self.on_lap_completed:
            # Fire-and-forget so post-lap Gemini/TTS never stalls 60Hz telemetry ingestion!
            task = asyncio.create_task(self.on_lap_completed(self._session_id, lap_id, next_frame.radio_muted))
            self._bg_tasks.add(task)

            def _done(t: asyncio.Task) -> None:
                self._bg_tasks.discard(t)
                if not t.cancelled():
                    exc = t.exception()
                    if exc is not None:
                        logger.exception("Post-lap callback failed for lap #%s: %s", lap_id, exc)

            task.add_done_callback(_done)

        return lap_id

    @staticmethod
    def _resample_to_distance_grid(
        frames: list[TelemetryFrame],
        raw_dist: np.ndarray,
        track_len: float,
        lap_time_s: float,
    ) -> Optional[pd.DataFrame]:
        # Build pause-immune monotonic time axis:
        # 1. Prefer sim's pause-free `current_lap_time_s` when populated & advancing.
        # 2. Fall back to wall-clock `ts_ms` deltas, replacing any pause/stall gap (>0.5s between frames)
        #    with physical travel time (ds / v) so pausing GT7 mid-lap NEVER injects a +50s delta jump
        #    or compresses sector times, while real spins/stops (where 20-60Hz frames keep arriving) stay 100% intact.
        n_frames = len(frames)
        t_sim = np.array([f.current_lap_time_s for f in frames], dtype=np.float64)
        ts_s = np.array([f.ts_ms / 1000.0 for f in frames], dtype=np.float64)
        speeds_mps = np.array([max(f.speed_kmh / 3.6, 0.0) for f in frames], dtype=np.float64)

        sim_span = float(t_sim[-1] - t_sim[0]) if n_frames >= 2 else 0.0
        use_sim_clock = sim_span > 2.0 and float(np.sum(np.diff(t_sim) >= -0.05)) >= max(1, int((n_frames - 1) * 0.9))
        base_dt = np.diff(t_sim) if use_sim_clock else np.diff(ts_s)
        ds = np.maximum(np.diff(raw_dist), 0.0)

        clean_dt = np.empty(max(0, n_frames - 1), dtype=np.float64)
        for i in range(n_frames - 1):
            dt = float(base_dt[i])
            if 0.0 <= dt <= 0.5:
                clean_dt[i] = dt
            else:
                v_avg = max(0.5 * (float(speeds_mps[i]) + float(speeds_mps[i + 1])), 1.5)
                clean_dt[i] = min(max(float(ds[i]) / v_avg, 0.0), 1.0)

        t_raw = np.concatenate(([0.0], np.cumsum(clean_dt)))
        if t_raw[-1] > 1.0:
            t_raw = t_raw * (lap_time_s / t_raw[-1])

        # Filter to monotonic forward progression along distance
        order = np.argsort(raw_dist, kind="mergesort")
        d_sorted = raw_dist[order]
        # Keep unique distance points
        keep = np.concatenate(([True], np.diff(d_sorted) > 0.05))
        idx = order[keep]
        if len(idx) < 30:
            return None

        d_clean = raw_dist[idx]
        grid = np.arange(0.0, track_len, GRID_STEP_M, dtype=np.float64)

        def interp(vals: list[float]) -> np.ndarray:
            arr = np.array(vals, dtype=np.float64)[idx]
            return np.interp(grid, d_clean, arr)

        def interp_opt(vals: list[Optional[float]], default: float = 0.0) -> np.ndarray:
            arr = np.array([default if v is None else float(v) for v in vals], dtype=np.float64)[idx]
            return np.interp(grid, d_clean, arr)

        steer_raw = [
            f.steer_angle_deg if f.steer_angle_deg is not None else (f.steer_input * 90.0 if f.steer_input is not None else 0.0)
            for f in frames
        ]

        data = {
            "dist_m": grid,
            "lap_time_s": np.interp(grid, d_clean, t_raw[idx]),
            "speed_kmh": interp([f.speed_kmh for f in frames]),
            "throttle": np.clip(interp([f.throttle for f in frames]), 0.0, 100.0),
            "brake": np.clip(interp([f.brake for f in frames]), 0.0, 100.0),
            "clutch": np.clip(interp([f.clutch for f in frames]), 0.0, 100.0),
            "gear_num": np.rint(interp([float(parse_gear(f.gear)) for f in frames])).astype(int),
            "rpms": interp([f.rpms for f in frames]),
            "steer_deg": interp(steer_raw),
            "accel_surge_g": interp_opt([f.accel_surge_g for f in frames]),
            "accel_sway_g": interp_opt([f.accel_sway_g for f in frames]),
            "abs_active": (interp([float(f.abs_active) for f in frames]) > 0.25).astype(int),
            "tc_active": (interp([float(f.tc_active) for f in frames]) > 0.25).astype(int),
            "pos_x": interp_opt([f.pos_x for f in frames]),
            "pos_y": interp_opt([f.pos_y for f in frames]),
            "pos_z": interp_opt([f.pos_z for f in frames]),
            "tyre_temp_fl": interp([f.tyre_temp_fl for f in frames]),
            "tyre_temp_fr": interp([f.tyre_temp_fr for f in frames]),
            "tyre_temp_rl": interp([f.tyre_temp_rl for f in frames]),
            "tyre_temp_rr": interp([f.tyre_temp_rr for f in frames]),
            "brake_temp_fl": interp([f.brake_temp_fl for f in frames]),
            "brake_temp_fr": interp([f.brake_temp_fr for f in frames]),
            "brake_temp_rl": interp([f.brake_temp_rl for f in frames]),
            "brake_temp_rr": interp([f.brake_temp_rr for f in frames]),
        }
        return pd.DataFrame(data)
