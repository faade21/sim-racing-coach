from __future__ import annotations

import hashlib
import heapq
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)


# Priority tiers (lower number = higher priority):
# 1 = CRITICAL (Safety Flags, Pit Entry Final Call, Box Now) -> interrupts P3/P4!
# 2 = HIGH     (Pit Exit White Line, Pit Confirm, Stay Out, White Flag / Final Lap, Weather Crossover)
# 3 = STRATEGY (Fuel Corridor, Post-Lap Fuel Check, Pit Soon, Plan A/B/C, Coaching, Race Start/Finish)
# 4 = INFO     (Gap updates, motivational overtake / recovery calls)
_KIND_RULES: dict[str, tuple[int, str, float]] = {
    "FLAG_FCY": (1, "flag_fcy", 18.0),
    "FLAG_YELLOW": (1, "flag_yellow", 15.0),
    "FLAG_BLUE": (1, "flag_blue", 14.0),
    "PIT_ENTRY_REMINDER": (1, "pit_entry", 20.0),
    "BOX_NOW": (1, "box_now", 22.0),
    "PIT_EXIT_REMINDER": (2, "pit_exit", 20.0),
    "PIT_CONFIRMED": (2, "pit_confirm", 18.0),
    "STAY_OUT": (2, "pit_confirm", 18.0),
    "FLAG_WHITE": (2, "final_lap", 22.0),
    "FINAL_LAP_FUEL": (2, "final_lap", 22.0),
    "FINAL_LAP_OK": (2, "final_lap", 22.0),
    "WEATHER_CROSSOVER": (2, "weather", 30.0),
    "WHEEL_RADIO_MUTED": (2, "wheel_ack", 12.0),
    "WHEEL_RADIO_UNMUTED": (2, "wheel_ack", 12.0),
    "RACE_START": (3, "race_milestone", 25.0),
    "LAP1_SUMMARY": (3, "race_milestone", 28.0),
    "RACE_FINISH": (3, "race_milestone", 40.0),
    "PIT_SOON": (3, "fuel", 25.0),
    "FUEL_SAVE": (3, "fuel", 25.0),
    "FUEL_CORRIDOR_OVER": (3, "fuel", 20.0),
    "FUEL_CORRIDOR_UNDER": (3, "fuel", 20.0),
    "TACTICAL_PLAN": (3, "tactics", 30.0),
    "COACH_DEBRIEF": (3, "coach", 35.0),
    "OVERTAKE_MADE": (4, "race_event", 16.0),
    "OVERTAKE_LOST": (4, "race_event", 16.0),
    "INCIDENT_RECOVERY": (4, "race_event", 18.0),
    "GAP_UPDATE": (4, "gap", 14.0),
}

_PUNCT_SPACE_RE = re.compile(r"[^a-z0-9äöüß]+", re.IGNORECASE)


def _normalize_script_hash(script: str) -> str:
    cleaned = _PUNCT_SPACE_RE.sub(" ", (script or "").strip().lower()).strip()
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def classify_radio_kind(kind: str) -> tuple[int, str, float]:
    return _KIND_RULES.get((kind or "").upper(), (3, "", 25.0))


@dataclass(order=True)
class RadioQueueItem:
    priority: int
    seq: int
    kind: str = field(compare=False)
    category: str = field(compare=False)
    script: str = field(compare=False)
    wav_path: Optional[Path] = field(compare=False)
    audio_url: Optional[str] = field(compare=False)
    delta: str = field(compare=False, default="")
    expires_mono: float = field(compare=False, default=0.0)


class PitRadioQueue:
    """
    Thread-safe Priority Pit-Radio Queue:
    - Prevents overlapping/cut-off voice messages by playing WAVs sequentially with a short breath gap.
    - Higher-priority calls (P1 safety flags, Pit Entry, Box Now) jump ahead and can interrupt P3/P4 chatter.
    - Replaces stale waiting messages of the same category (e.g. a newer fuel check replaces an unplayed older one).
    - Drops expired messages (TTL) so the driver never hears outdated race calls.
    """

    def __init__(
        self,
        *,
        on_dispatch: Optional[Callable[[RadioQueueItem], None]] = None,
        play_fn: Optional[Callable[[Path], bool]] = None,
        stop_fn: Optional[Callable[[], None]] = None,
        gap_s: float = 0.25,
        max_queue: int = 8,
        dedup_window_s: float = 90.0,
    ) -> None:
        self._on_dispatch = on_dispatch
        self._play_fn = play_fn
        self._stop_fn = stop_fn
        self._gap_s = gap_s
        self._max_queue = max_queue
        self._dedup_window_s = dedup_window_s

        self._cond = threading.Condition()
        self._heap: list[RadioQueueItem] = []
        self._seq: int = 0
        self._running: bool = False
        self._current: Optional[RadioQueueItem] = None
        self._thread: Optional[threading.Thread] = None
        # Normalized script hash -> last enqueued/played monotonic timestamp (prevents duplicate radio spam)
        self._recent_hashes: dict[str, float] = {}

    def start(self) -> None:
        with self._cond:
            if self._running:
                return
            self._running = True
            self._thread = threading.Thread(target=self._worker_loop, name="PitRadioQueue", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._running = False
            self._heap.clear()
            self._cond.notify_all()
        if self._stop_fn:
            try:
                self._stop_fn()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def clear(self) -> None:
        with self._cond:
            self._heap.clear()
            self._recent_hashes.clear()
            self._cond.notify_all()

    def pending_count(self) -> int:
        with self._cond:
            return len(self._heap)

    def enqueue(
        self,
        *,
        kind: str,
        script: str,
        wav_path: Optional[Path],
        audio_url: Optional[str],
        delta: str = "",
    ) -> Optional[RadioQueueItem]:
        priority, category, ttl_s = classify_radio_kind(kind)
        now = time.monotonic()
        script_hash = _normalize_script_hash(script)

        # P1 safety alerts (yellow flag, BOX NOW, pit entry) use a short safety dedup window (15s),
        # while normal strategy/coaching/motivational calls suppress identical repeats for dedup_window_s (90s).
        effective_dedup_s = (
            min(15.0, self._dedup_window_s)
            if priority == 1
            else (0.0 if category == "wheel_ack" else self._dedup_window_s)
        )

        should_interrupt = False
        with self._cond:
            # Prune expired dedup hashes
            if self._recent_hashes:
                cutoff = now - max(self._dedup_window_s, 15.0)
                self._recent_hashes = {h: ts for h, ts in self._recent_hashes.items() if ts >= cutoff}

            if script_hash and effective_dedup_s > 0.0:
                last_seen = self._recent_hashes.get(script_hash)
                if last_seen is not None and (now - last_seen) < effective_dedup_s:
                    logger.debug("Suppressed duplicate pit-radio call [%s]: %.60s", kind, script)
                    return None
                self._recent_hashes[script_hash] = now

            self._seq += 1
            item = RadioQueueItem(
                priority=priority,
                seq=self._seq,
                kind=kind,
                category=category,
                script=script,
                wav_path=wav_path,
                audio_url=audio_url,
                delta=delta,
                expires_mono=now + ttl_s,
            )

            # Prune expired items and replace any unplayed older item in the same category
            if self._heap:
                kept = [
                    it
                    for it in self._heap
                    if it.expires_mono > now and (not category or it.category != category)
                ]
                if len(kept) != len(self._heap):
                    self._heap = kept
                    heapq.heapify(self._heap)

            # Enforce max queue depth by dropping lowest-priority oldest entry
            if len(self._heap) >= self._max_queue:
                worst = max(self._heap, key=lambda it: (it.priority, -it.seq))
                if worst.priority >= item.priority:
                    self._heap.remove(worst)
                    heapq.heapify(self._heap)
                else:
                    return item

            heapq.heappush(self._heap, item)

            # P1 CRITICAL alerts interrupt currently playing P3/P4 chatter immediately!
            if priority == 1 and self._current is not None and self._current.priority >= 3:
                should_interrupt = True

            self._cond.notify()

        if should_interrupt and self._stop_fn:
            try:
                self._stop_fn()
            except Exception:
                pass

        return item

    def _worker_loop(self) -> None:
        while True:
            item: Optional[RadioQueueItem] = None
            with self._cond:
                while self._running and not self._heap:
                    self._cond.wait(timeout=1.0)
                if not self._running:
                    break
                now = time.monotonic()
                while self._heap:
                    cand = heapq.heappop(self._heap)
                    if cand.expires_mono >= now:
                        item = cand
                        break
                self._current = item

            if item is None:
                continue

            try:
                if self._on_dispatch:
                    self._on_dispatch(item)
                if item.wav_path and self._play_fn:
                    self._play_fn(item.wav_path)
                if self._gap_s > 0:
                    time.sleep(self._gap_s)
            except Exception as exc:
                logger.warning("PitRadioQueue playback error [%s]: %s", item.kind, exc)
            finally:
                with self._cond:
                    self._current = None
