from __future__ import annotations

import json
import math
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.config import settings
from app.models import TelemetryFrame


class RaceConfig(BaseModel):
    mode: Literal["auto", "practice", "race"] = "auto"
    distance_override_mode: Literal["auto", "time_min", "laps"] = "auto"
    distance_override_value: float = 30.0
    safety_margin_laps: float = 1.0
    target_tyre_psi: float = 26.8
    tyre_change_wear_threshold_pct: float = 40.0
    mandatory_pit_stops: int = 0
    mandatory_tyre_change: bool = False
    pit_stop_loss_s: float = 25.0
    urgent_flag_radio_enabled: bool = True
    auto_tactics_enabled: bool = True
    weather_override: Literal["auto", "dry", "damp", "wet", "heavy_rain"] = "auto"
    tyre_compound_override: Literal["auto", "hard", "medium", "soft", "slick", "inter", "wet"] = "auto"
    allowed_tyre_compounds: list[Literal["hard", "medium", "soft", "inter", "wet"]] = Field(
        default_factory=lambda: ["hard", "medium", "soft", "inter", "wet"]
    )
    preflight_track_name: str = ""
    preflight_track_length_m: float = 0.0
    preflight_game: str = ""


class RaceConfigUpdate(BaseModel):
    mode: Optional[Literal["auto", "practice", "race"]] = None
    distance_override_mode: Optional[Literal["auto", "time_min", "laps"]] = None
    distance_override_value: Optional[float] = None
    safety_margin_laps: Optional[float] = None
    target_tyre_psi: Optional[float] = None
    tyre_change_wear_threshold_pct: Optional[float] = None
    mandatory_pit_stops: Optional[int] = None
    mandatory_tyre_change: Optional[bool] = None
    pit_stop_loss_s: Optional[float] = None
    pit_stops_completed: Optional[int] = None
    urgent_flag_radio_enabled: Optional[bool] = None
    auto_tactics_enabled: Optional[bool] = None
    weather_override: Optional[Literal["auto", "dry", "damp", "wet", "heavy_rain"]] = None
    tyre_compound_override: Optional[Literal["auto", "hard", "medium", "soft", "slick", "inter", "wet"]] = None
    allowed_tyre_compounds: Optional[list[Literal["hard", "medium", "soft", "inter", "wet"]]] = None
    preflight_track_name: Optional[str] = None
    preflight_track_length_m: Optional[float] = None
    preflight_game: Optional[str] = None


ALL_TYRE_COMPOUNDS: tuple[Literal["hard", "medium", "soft", "inter", "wet"], ...] = (
    "hard",
    "medium",
    "soft",
    "inter",
    "wet",
)

_DRY_FALLBACK_ORDER: dict[str, tuple[Literal["hard", "medium", "soft"], ...]] = {
    "soft": ("soft", "medium", "hard"),
    "medium": ("medium", "hard", "soft"),
    "hard": ("hard", "medium", "soft"),
}


_TYRE_COMPOUND_LABELS: dict[str, str] = {
    "hard": "Hard (RH)",
    "medium": "Medium (RM)",
    "soft": "Soft (RS)",
    "slick": "Slicks",
    "inter": "Intermediates (IM)",
    "wet": "Full Wets (W)",
}


def format_position_speech(position: int, lang: str = "en") -> str:
    """Formats a race position cleanly for TTS ('Platz 10' in German, 'P10' in English)."""
    if position <= 0:
        return ""
    return f"Platz {position}" if lang == "de" else f"P{position}"


def _format_lap_clock(seconds: float) -> str:
    if seconds <= 0:
        return ""
    mins = int(seconds // 60)
    rem = seconds - mins * 60
    return f"{mins}:{rem:06.3f}" if mins > 0 else f"{rem:.3f}s"


class RaceAlert(BaseModel):
    timestamp: str
    kind: str  # "FLAG_YELLOW" | "FLAG_BLUE" | "FLAG_FCY" | "FLAG_WHITE" | "BOX_NOW" | "PIT_SOON" | "FUEL_SAVE" | "GAP_UPDATE"
    severity: Literal["critical", "warning", "info"]
    title: str
    radio_script: str
    urgent: bool = False


class WheelStrategy(BaseModel):
    position: str
    temp_c: float
    pressure_psi: float
    pressure_delta_psi: float
    wear_pct: float
    status: Literal["ok", "warm", "hot", "cold", "worn"]


class RaceStrategyState(BaseModel):
    active_mode: Literal["practice", "race"]
    config: RaceConfig
    simhub_connected: bool = False
    is_simulated_demo: bool = False

    game: str = ""
    track_name: str = ""
    car_model: str = ""
    session_type: str = ""
    position: int = 0
    class_position: int = 0
    opponents_count: int = 0
    current_lap: int = 0
    session_time_left_s: float = 0.0
    laps_remaining_in_race: Optional[float] = None
    distance_source: str = "auto"  # "simhub_time" | "simhub_laps" | "manual_time" | "manual_laps" | "unknown"
    pit_speed_limit_kmh: Optional[float] = None
    tyre_compound: str = ""

    # Flags
    active_flags: list[str] = Field(default_factory=list)
    faster_car_behind: bool = False

    # Fuel & Pit Strategy
    fuel_l: float = 0.0
    max_fuel_l: float = 0.0
    fuel_per_lap_l: float = 0.0
    fuel_burn_source: str = "measuring"  # "laps" | "live_est" | "sim" | "measuring"
    fuel_laps_remaining: float = 0.0
    refuel_required_l: float = 0.0
    pit_stops_remaining: int = 0
    pit_stops_completed: int = 0
    mandatory_stops_remaining: int = 0
    pit_window_laps_left: Optional[float] = None
    fuel_save_possible: bool = False
    fuel_save_deficit_l: float = 0.0
    fuel_target_per_lap_l: Optional[float] = None
    fuel_save_per_lap_l: float = 0.0
    fuel_save_pct: float = 0.0
    fuel_save_target_stops: Optional[int] = None
    fuel_save_net_gain_s: float = 0.0
    fuel_save_model_source: Literal["heuristic", "blended", "telemetry"] = "heuristic"
    fuel_save_sec_per_pct: float = 0.05
    fuel_save_samples_count: int = 0
    live_lap_fuel_projected_l: Optional[float] = None
    fuel_corridor_status: Literal["inactive", "on_target", "over", "under"] = "inactive"
    fuel_corridor_delta_l: float = 0.0
    lap_progress_pct: float = 0.0
    is_final_lap: bool = False
    fuel_status: Literal["ok", "fuel_save", "pit_soon", "box_now", "unknown"] = "unknown"
    pit_recommendation: str = "Waiting for telemetry data..."

    # Traffic & Gaps
    car_ahead_name: str = ""
    car_ahead_class: str = ""
    car_ahead_pos: int = 0
    gap_ahead_s: Optional[float] = None
    gap_ahead_trend_s: Optional[float] = None  # negative = closing in!
    car_behind_name: str = ""
    car_behind_class: str = ""
    car_behind_pos: int = 0
    gap_behind_s: Optional[float] = None
    gap_behind_trend_s: Optional[float] = None  # negative = car behind closing in!

    # Tyres & Pace-Estimated Degradation (works even on GT7 without tyre wear sensors!)
    wheels: list[WheelStrategy] = Field(default_factory=list)
    tyre_wear_available: bool = True
    tyre_pressure_available: bool = True
    stint_laps: int = 0
    stint_base_lap_s: Optional[float] = None
    tyre_deg_delta_s: float = 0.0
    tyre_deg_rate_s_per_lap: float = 0.0
    tyre_deg_status: Literal["unknown", "fresh", "improving", "gradual", "cliff"] = "unknown"
    filtered_outliers_count: int = 0
    last_lap_incident_tag: str = ""
    change_tyres_recommended: bool = False
    tyre_recommendation: str = "Collecting tyre data..."
    pressure_adjustments: list[str] = Field(default_factory=list)

    # Weather, AWD traction slip & tyre crossover strategy
    weather_condition: Literal["dry", "damp", "wet", "heavy_rain"] = "dry"
    track_wetness_pct: float = 0.0
    rain_intensity_pct: float = 0.0
    wetness_source: Literal["sim", "physics", "manual", "none"] = "none"
    accel_slip_avg_pct: float = 0.0
    active_tyre_category: Literal["slick", "inter", "wet", "unknown"] = "unknown"
    effective_tyre_compound: Literal["auto", "hard", "medium", "soft", "slick", "inter", "wet"] = "auto"
    tyre_compound_assumed_on_pit: bool = False
    tyre_set_by_ai_sanity: bool = False
    crossover_status: Literal["optimal", "stay_slicks", "switch_to_inters", "switch_to_wets", "switch_to_slicks"] = "optimal"
    crossover_recommendation: str = ""
    recommended_dry_compound: Literal["", "hard", "medium", "soft"] = ""
    recommended_dry_compound_reason: str = ""

    # Race finish lifecycle (used by frontend to re-open Pre-Race Preflight 2 min after finish)
    race_finished: bool = False
    race_finished_ago_s: Optional[float] = None

    # Recent Race Engineer Radio Alerts
    recent_alerts: list[RaceAlert] = Field(default_factory=list)

    # Pit Confirm ("Box this lap" acknowledged via steering wheel or Pitwall)
    pit_confirmed: bool = False
    pit_confirm_checklist: str = ""

    # Latest hands-free Tactical Strategy Plan (auto-pushed over WS)
    latest_tactical_plan: Optional[dict] = None
    last_tactical_trigger: str = ""
    last_tactical_updated_at: str = ""
    selected_plan_code: str = ""
    selected_plan_title: str = ""
    tactical_sanity_checking: bool = False


def _utc_hhmmss() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


class RaceStrategyEngine:
    """
    Deterministic Race Engineer & Pitwall Strategy Engine.
    - In Race Mode: zero driving-style tips; focuses strictly on flags, traffic gaps,
      fuel/refuel math, pit windows, and tyre/pressure strategy.
    - Auto-reads remaining race time/laps from SimHub (ACC, iRacing, LMU, GT7),
      with optional manual override if a sim doesn't report race length.
    """

    def __init__(self) -> None:
        self.config = self._load_config()
        self._last_frame: Optional[TelemetryFrame] = None
        self._last_frame_mono: float = 0.0
        self._is_demo: bool = False

        self._lap_times_s: deque[float] = deque(maxlen=6)
        self._fuel_burns_l: deque[float] = deque(maxlen=6)
        self._race_session_sig: tuple[str, str, str] = ("", "", "")
        self._last_valid_fuel_l: float = 0.0
        self._last_valid_max_fuel_l: float = 0.0
        self._stint_fuel_start_l: float = 0.0
        self._stint_dist_m: float = 0.0
        self._lap_start_fuel_l: float = 0.0
        self._lap_dist_m: float = 0.0
        self._est_track_length_m: float = 0.0
        self._last_seen_lap_num: int = 0
        self._last_lap_fuel_used_l: float = 0.0
        self._corridor_checks_done: set[int] = set()
        self._pit_entry_called_lap: int = -1
        self._pending_pit_exit_callout: bool = False
        self._prev_pos_xz: Optional[tuple[float, float]] = None
        self._prev_live_ts_ms: int = 0
        self._live_fuel_per_lap_l: Optional[float] = None
        self._prev_lap_gap_ahead: Optional[float] = None
        self._prev_lap_gap_behind: Optional[float] = None
        self._gap_ahead_trend_s: Optional[float] = None
        self._gap_behind_trend_s: Optional[float] = None

        self._alert_cooldowns: dict[str, float] = {}
        self._white_flag_announced: bool = False
        self._recent_alerts: deque[RaceAlert] = deque(maxlen=12)

        # Hands-free automatic tactical planner state
        self._latest_tactical_plan: Optional[dict] = None
        self._last_tactical_trigger: str = ""
        self._last_tactical_updated_at: str = ""
        self._last_recommended_plan: str = ""
        self._selected_plan_code: str = ""
        self._selected_plan_title: str = ""
        self._tactical_sanity_checking: bool = False
        self._initial_plan_done: bool = False
        self._pit_window_plan_done: bool = False
        self._last_tactic_lap: int = 0
        self._last_strategy_req_seq: int = 0
        self._strategy_seq_initialized: bool = False
        self._tactic_cooldown_mono: float = 0.0

        # Pit Confirm & Stint/Mandatory Pit Stop tracking
        self._pit_confirmed: bool = False
        self._pit_confirm_checklist: str = ""
        self._was_in_pit_lane: bool = False
        self._pit_stops_completed: int = 0
        self._last_pit_count_mono: float = 0.0
        self._entered_pit_after_racing: bool = False
        self._stint_lap_times: list[float] = []
        self._stint_sector_bests: list[Optional[float]] = [None, None, None]
        self._filtered_outliers_count: int = 0
        self._last_lap_incident_tag: str = ""
        self._clean_fuel_pace_samples: list[tuple[float, float]] = []
        self._historical_fuel_pace_samples: list[tuple[float, float]] = []
        self._cliff_tactic_triggered: bool = False

        # Atmospheric race radio milestones & event tracking (strictly Race Mode only)
        self._race_start_announced: bool = False
        self._race_start_mono: float = 0.0
        self._race_start_position: int = 0
        self._race_start_pos1_since_mono: float = 0.0
        self._race_finish_announced: bool = False
        self._race_finished_mono: float = 0.0
        self._last_pit_exit_mono: float = 0.0
        self._lap1_summary_done: bool = False
        self._stable_position: int = 0
        self._pending_position: int = 0
        self._pending_position_since_mono: float = 0.0
        self._overtake_made_count: int = 0
        self._overtake_lost_count: int = 0
        self._recent_high_speed_mono: float = 0.0

        # Weather, AWD traction slip & tyre crossover tracking
        # Traction-zone buffers (55-165 km/h, throttle >= 50%, gear <= 4 — ignores straights & gravel!)
        self._accel_slip_samples: deque[float] = deque(maxlen=900)
        self._tc_samples: deque[int] = deque(maxlen=900)
        self._tyre_temp_samples: deque[float] = deque(maxlen=600)
        self._dry_tyre_temp_c: Optional[float] = None
        self._dry_base_lap_s: Optional[float] = None
        self._last_dry_stint_compound: str = ""
        self._last_dry_stint_laps: int = 0
        self._last_dry_stint_deg_status: str = "unknown"
        self._last_dry_stint_deg_rate: float = 0.0
        self._last_crossover_announced: str = "optimal"
        self._crossover_tactic_triggered: str = "optimal"
        self._pending_crossover_status: str = "optimal"
        self._pending_crossover_since_mono: float = 0.0
        # Combined pit-stop tyre tracking: auto-assumed on crossover pit stop, manual selection always wins!
        self._manual_tyre_set_mono: float = 0.0
        self._pit_assumed_tyre_compound: str = ""
        self._pit_assumed_tyre_set_mono: float = 0.0
        self._tyre_set_by_ai_sanity: bool = False

        # Manual timer baseline when user sets manual time override
        self._manual_start_mono: float = time.monotonic()
        self._manual_start_lap: int = 0

    def set_tactical_plan(self, plan_dict: dict, trigger_reason: str) -> bool:
        """Stores the latest Plan A/B/C for live WS broadcast; returns True if recommended plan changed."""
        new_rec = str(plan_dict.get("recommended_plan") or "")
        changed = bool(self._last_recommended_plan and new_rec and new_rec != self._last_recommended_plan)
        self._last_recommended_plan = new_rec
        self._latest_tactical_plan = plan_dict
        self._last_tactical_trigger = trigger_reason
        self._last_tactical_updated_at = _utc_hhmmss()
        self._tactic_cooldown_mono = time.monotonic()
        return changed

    def set_tactical_sanity_checking(self, active: bool) -> None:
        self._tactical_sanity_checking = bool(active)

    def apply_pre_race_ai_start_tyre(self, compound: str) -> bool:
        """Applies AI Sanity Check's recommended Stint-1 starting tyre while still in Pre-Race Standby."""
        c = (compound or "").strip().lower()
        if c not in ALL_TYRE_COMPOUNDS:
            return False
        allowed = self.config.allowed_tyre_compounds or list(ALL_TYRE_COMPOUNDS)
        if c not in allowed:
            return False
        now = time.monotonic()
        connected = self._is_demo or (self._last_frame_mono > 0 and (now - self._last_frame_mono) < 4.0)
        if connected:
            return False
        self.config.tyre_compound_override = c  # type: ignore[assignment]
        self._pit_assumed_tyre_compound = ""
        self._tyre_set_by_ai_sanity = True
        self._save_config()
        return True

    def select_tactical_plan(
        self,
        plan_code: str,
        plan_title: str = "",
        *,
        lang: Optional[str] = None,
    ) -> RaceAlert:
        """Selects (or toggles back to Auto) a driver-chosen tactical plan (Plan A / B / C)."""
        is_de = settings.get_language(lang) == "de"
        code = (plan_code or "").strip()
        if not code or code == self._selected_plan_code:
            self._selected_plan_code = ""
            self._selected_plan_title = ""
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="PLAN_SELECTED",
                    severity="info",
                    title="Strategie: Auto-Empfehlung" if is_de else "Strategy: Auto Recommendation",
                    radio_script=(
                        "Verstanden — wir folgen wieder der Auto-Empfehlung vom Chefstrategen."
                        if is_de
                        else "Copy — back to the Chief Strategist's auto recommendation."
                    ),
                    urgent=False,
                )
            )

        resolved_title = (plan_title or "").strip()
        if not resolved_title and isinstance(self._latest_tactical_plan, dict):
            for v in self._latest_tactical_plan.get("variants") or []:
                if str(v.get("plan_code") or "").strip() == code:
                    resolved_title = str(v.get("title") or "").strip()
                    break

        self._selected_plan_code = code
        self._selected_plan_title = resolved_title
        title_suffix = f" — {resolved_title}" if resolved_title else ""
        return self._record_alert(
            RaceAlert(
                timestamp=_utc_hhmmss(),
                kind="PLAN_SELECTED",
                severity="info",
                title=f"Aktive Strategie: {code}" if is_de else f"Active Strategy: {code}",
                radio_script=(
                    f"Verstanden — wir gehen auf {code}{title_suffix}."
                    if is_de
                    else f"Copy — switching to {code}{title_suffix}."
                ),
                urgent=False,
            )
        )

    def mark_strategy_seq(self, seq: int) -> None:
        """Records a strategy request sequence already handled via instant UDP command."""
        self._strategy_seq_initialized = True
        if seq > self._last_strategy_req_seq:
            self._last_strategy_req_seq = seq

    def check_live_tactical_trigger(self, frame: TelemetryFrame) -> Optional[tuple[str, bool]]:
        """
        Hands-free real-time tactical triggers (no clicking required):
        - Steering-wheel button 'RequestStrategyUpdate' -> immediate spoken Plan A/B/C
        - Full Course Yellow while a pit stop is still needed -> immediate FCY stop evaluation
        Returns (trigger_reason, force_speak) or None.
        """
        # Sync initial seq on first frame after backend startup to avoid stale re-triggers
        if not self._strategy_seq_initialized:
            self._strategy_seq_initialized = True
            self._last_strategy_req_seq = frame.strategy_request_seq

        # 1. Steering wheel button request (works even outside cooldown)
        is_de = settings.get_language() == "de"
        if frame.strategy_request_seq > self._last_strategy_req_seq:
            self._last_strategy_req_seq = frame.strategy_request_seq
            return (
                "Lenkrad-Taste: Aktuelles Strategie-Update"
                if is_de
                else "Steering wheel button: Live strategy update",
                True,
            )

        if (
            not self.is_race_mode_active()
            or not self.config.auto_tactics_enabled
            or self._race_finish_announced
            or frame.flag_checkered
        ):
            return None

        now = time.monotonic()
        if now - self._tactic_cooldown_mono < 30.0:
            return None

        # 2. Full Course Yellow opportunistic pit-stop evaluation
        if frame.flag_fcy and self._can_fire_alert("TACTIC_FCY", 90.0):
            st = self.get_state()
            if st.pit_stops_remaining > 0:
                return (
                    "Full Course Yellow ausgelöst — FCY-Boxenstopp prüfen"
                    if is_de
                    else "Full Course Yellow deployed — evaluate FCY pit stop",
                    True,
                )

        # 3. Weather / Tyre Crossover automatic Plan A/B/C refresh (skip final 2 laps & unknown compound!)
        st_w = self.get_state()
        near_finish = (
            st_w.is_final_lap
            or frame.flag_white
            or (st_w.laps_remaining_in_race is not None and st_w.laps_remaining_in_race <= 2.2)
            or (frame.total_laps > 0 and frame.current_lap >= frame.total_laps - 1)
        )
        if (
            not near_finish
            and st_w.crossover_status in ("switch_to_inters", "switch_to_wets", "switch_to_slicks")
            and st_w.crossover_status != self._crossover_tactic_triggered
            and st_w.active_tyre_category != "unknown"
            and self._can_fire_alert("TACTIC_CROSSOVER", 150.0)
        ):
            self._crossover_tactic_triggered = st_w.crossover_status
            reason_de = {
                "switch_to_inters": "Wetter-Crossover: Wechsel auf Intermediates prüfen",
                "switch_to_wets": "Starkregen-Crossover: Wechsel auf Regenreifen (Wets) prüfen",
                "switch_to_slicks": "Strecke trocknet ab: Wechsel zurück auf Slicks prüfen",
            }[st_w.crossover_status]
            reason_en = {
                "switch_to_inters": "Weather crossover: evaluate switch to Intermediates",
                "switch_to_wets": "Heavy rain crossover: evaluate switch to Full Wets",
                "switch_to_slicks": "Track drying: evaluate switch back to Slicks",
            }[st_w.crossover_status]
            return (reason_de if is_de else reason_en, False)

        return None

    def check_post_lap_tactical_trigger(self, completed_lap_num: int) -> Optional[tuple[str, bool]]:
        """
        Hands-free post-lap tactical triggers (runs automatically after Start/Finish):
        - Lap 2: Initial full race strategy once real burn & lap time exist (speaks once)
        - Entering Pit Window (<= 4 laps fuel left, 1x per stint): speaks recommendation
        - Every 5 laps: Silent Pitwall refresh (speaks ONLY if recommended plan changed!)
        """
        if not self.is_race_mode_active() or not self.config.auto_tactics_enabled or self._race_finish_announced:
            return None

        is_de = settings.get_language() == "de"
        st = self.get_state()
        # Reset pit-window flag after a pit stop refilled the tank
        if st.fuel_laps_remaining > st.config.safety_margin_laps + 6.0:
            self._pit_window_plan_done = False

        if not self._initial_plan_done and completed_lap_num >= 2 and len(self._fuel_burns_l) >= 1:
            self._initial_plan_done = True
            self._last_tactic_lap = completed_lap_num
            return (
                f"Runde {completed_lap_num}: Initialer Renn-Strategieplan"
                if is_de
                else f"Lap {completed_lap_num}: Initial race strategy plan",
                True,
            )

        if (
            not self._cliff_tactic_triggered
            and not self._pit_confirmed
            and st.tyre_deg_status == "cliff"
        ):
            self._cliff_tactic_triggered = True
            self._last_tactic_lap = completed_lap_num
            return (
                f"Runde {completed_lap_num}: Reifen-Einbruch erkannt (+{st.tyre_deg_delta_s:.1f}s/R) — Stopp prüfen"
                if is_de
                else f"Lap {completed_lap_num}: Tyre cliff detected (+{st.tyre_deg_delta_s:.1f}s/lap) — evaluate pit stop",
                True,
            )

        if (
            not self._pit_window_plan_done
            and not self._pit_confirmed
            and st.pit_stops_remaining > 0
            and (
                st.fuel_laps_remaining <= st.config.safety_margin_laps + 4.0
                or (st.mandatory_stops_remaining > 0 and st.laps_remaining_in_race is not None and st.laps_remaining_in_race <= 4.5)
            )
        ):
            self._pit_window_plan_done = True
            self._last_tactic_lap = completed_lap_num
            return (
                f"Runde {completed_lap_num}: Boxenfenster nähert sich ({st.fuel_laps_remaining:.1f} R Sprit)"
                if is_de
                else f"Lap {completed_lap_num}: Pit window approaching ({st.fuel_laps_remaining:.1f} laps fuel)",
                True,
            )

        if completed_lap_num - self._last_tactic_lap >= 5:
            self._last_tactic_lap = completed_lap_num
            return (
                f"Runde {completed_lap_num}: Automatisches Stint-Update"
                if is_de
                else f"Lap {completed_lap_num}: Automatic stint update",
                False,
            )

        return None

    @property
    def _config_path(self) -> Path:
        return settings.data_dir / "race_config.json"

    def _load_config(self) -> RaceConfig:
        try:
            if self._config_path.exists():
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                return RaceConfig.model_validate(raw)
        except Exception:
            pass
        return RaceConfig()

    def _save_config(self) -> None:
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            self._config_path.write_text(
                json.dumps(self.config.model_dump(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def update_config(self, patch: RaceConfigUpdate) -> RaceConfig:
        updates = patch.model_dump(exclude_none=True)
        if "pit_stops_completed" in updates:
            self._pit_stops_completed = max(0, int(updates.pop("pit_stops_completed")))
        merged = self.config.model_dump()
        merged.update(updates)
        if "allowed_tyre_compounds" in updates:
            raw_allowed = merged.get("allowed_tyre_compounds") or []
            filtered_allowed = [c for c in ALL_TYRE_COMPOUNDS if c in raw_allowed]
            merged["allowed_tyre_compounds"] = filtered_allowed or list(ALL_TYRE_COMPOUNDS)
        allowed = merged.get("allowed_tyre_compounds") or list(ALL_TYRE_COMPOUNDS)
        cur_override = str(merged.get("tyre_compound_override") or "auto").lower()
        if cur_override in ALL_TYRE_COMPOUNDS and cur_override not in allowed:
            if cur_override in ("hard", "medium", "soft"):
                pref_order = _DRY_FALLBACK_ORDER[cur_override]
                fallback = next((c for c in pref_order if c in allowed), allowed[0])
            else:
                wet_order = ("inter", "wet") if cur_override == "inter" else ("wet", "inter")
                fallback = next((c for c in wet_order if c in allowed), allowed[0])
            merged["tyre_compound_override"] = fallback
            updates["tyre_compound_override"] = fallback
        if int(merged.get("mandatory_pit_stops") or 0) <= 0:
            merged["mandatory_tyre_change"] = False
        self.config = RaceConfig.model_validate(merged)
        if "preflight_track_length_m" in updates and float(updates["preflight_track_length_m"] or 0.0) > 300.0:
            if self._est_track_length_m <= 300.0:
                self._est_track_length_m = float(updates["preflight_track_length_m"])
        self._save_config()
        if "distance_override_mode" in updates or "distance_override_value" in updates:
            self._manual_start_mono = time.monotonic()
            self._manual_start_lap = self._last_frame.current_lap if self._last_frame else 0
        if "weather_override" in updates or "tyre_compound_override" in updates:
            self._last_crossover_announced = "optimal"
            self._crossover_tactic_triggered = "optimal"
            self._pending_crossover_status = "optimal"
            self._pending_crossover_since_mono = 0.0
        if "tyre_compound_override" in updates:
            # Manual selection is always 100% truth — immediately clears any pit-assumed or AI-suggested compound!
            self._manual_tyre_set_mono = time.monotonic()
            self._pit_assumed_tyre_compound = ""
            self._pit_assumed_tyre_set_mono = 0.0
            self._tyre_set_by_ai_sanity = False
        return self.config

    def is_race_mode_active(self) -> bool:
        if self.config.mode == "race":
            return True
        if self.config.mode == "practice":
            return False
        # Auto mode: switch to race mode when SimHub reports Race session
        if self._last_frame and self._last_frame.session_is_race:
            return True
        return False

    def _can_fire_alert(self, kind: str, cooldown_s: float) -> bool:
        now = time.monotonic()
        last = self._alert_cooldowns.get(kind, 0.0)
        if now - last >= cooldown_s:
            self._alert_cooldowns[kind] = now
            return True
        return False

    def _record_alert(self, alert: RaceAlert) -> RaceAlert:
        self._recent_alerts.appendleft(alert)
        return alert

    def set_pit_confirmed(self, confirmed: bool, lang: Optional[str] = None) -> RaceAlert:
        """Toggles Pit Confirm ('Box this lap') vs 'Stay Out' and returns a crisp spoken checklist alert."""
        self._pit_confirmed = confirmed
        is_de = settings.get_language(lang) == "de"
        if confirmed:
            st = self.get_state(lang=lang)
            parts: list[str] = ["Box bestätigt." if is_de else "Pit confirmed."]
            if st.refuel_required_l > 0.5:
                parts.append(
                    f"Nachtanken {st.refuel_required_l:.1f} Liter"
                    if is_de
                    else f"add {st.refuel_required_l:.1f} liters"
                )
            elif st.simhub_connected or st.is_simulated_demo:
                parts.append("kein Nachtanken nötig" if is_de else "no fuel needed")
            if st.simhub_connected or st.is_simulated_demo:
                parts.append(
                    ("Reifen wechseln" if st.change_tyres_recommended else "ohne Reifenwechsel")
                    if is_de
                    else ("change tyres" if st.change_tyres_recommended else "no tyre change")
                )
            if st.pit_speed_limit_kmh and st.pit_speed_limit_kmh > 10:
                parts.append(
                    f"Speed-Limit {int(round(st.pit_speed_limit_kmh))} km/h"
                    if is_de
                    else f"pit speed limit {int(round(st.pit_speed_limit_kmh))} km/h"
                )
            if len(parts) == 1:
                parts.append(
                    "Boxencrew ist bereit — Speed-Limit beachten"
                    if is_de
                    else "pit crew is ready — watch the speed limit"
                )
            checklist = parts[0] + " " + ", ".join(parts[1:]) + "."
            self._pit_confirm_checklist = checklist
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="PIT_CONFIRMED",
                    severity="info",
                    title="BOX BESTÄTIGT — Crew bereit" if is_de else "PIT CONFIRMED — Crew ready",
                    radio_script=checklist,
                    urgent=True,
                )
            )

        self._pit_confirm_checklist = ""
        return self._record_alert(
            RaceAlert(
                timestamp=_utc_hhmmss(),
                kind="STAY_OUT",
                severity="info",
                title="STAY OUT — Boxenstopp abgebrochen" if is_de else "STAY OUT — Pit stop cancelled",
                radio_script=(
                    "Verstanden, Stay Out. Du bleibst draußen."
                    if is_de
                    else "Copy, stay out. Keep running."
                ),
                urgent=True,
            )
        )

    def reset_pit_confirm_on_pit_exit(self) -> None:
        """Auto-resets Pit Confirm & stint degradation once the driver leaves the pit lane for a fresh stint."""
        self._pit_confirmed = False
        self._pit_confirm_checklist = ""
        self._pit_window_plan_done = False
        self._cliff_tactic_triggered = False
        self._stint_lap_times.clear()
        self._stint_sector_bests = [None, None, None]
        self._filtered_outliers_count = 0

    def seed_historical_fuel_samples(self, samples: list[tuple[float, float]]) -> None:
        """Seeds historical clean (fuel_used_l, lap_time_s) samples for the active game/track/car combo."""
        self._historical_fuel_pace_samples = [
            (f, t) for (f, t) in samples if 0.2 < f < 85.0 and 20.0 < t < 600.0
        ][:40]

    def _estimate_fuel_save_cost_per_lap(
        self,
        save_pct: float,
    ) -> tuple[float, Literal["heuristic", "blended", "telemetry"], float, int]:
        """
        Estimates pace loss (s/lap) for saving `save_pct`% of fuel.
        Starts with a progressive motorsport empirical prior (~0.05 s/% up to 8%, ~0.09 s/% above 8%),
        and smoothly blends in a robust Theil-Sen median slope learned from clean telemetry
        (fuel_used_l, lap_time_s) pairs once >= 4 clean laps with >= 4% fuel spread exist.
        Returns (cost_per_lap_s, model_source, effective_sec_per_pct, samples_count).
        """
        prior_cost = min(save_pct, 8.0) * 0.05 + max(0.0, save_pct - 8.0) * 0.09
        prior_rate = (prior_cost / save_pct) if save_pct > 0.05 else 0.05

        samples = list(self._historical_fuel_pace_samples) + list(self._clean_fuel_pace_samples)
        n = len(samples)
        if n < 4:
            return (prior_cost, "heuristic", round(prior_rate, 3), n)

        fuels = [s[0] for s in samples]
        mean_f = sum(fuels) / n
        if mean_f <= 0.1:
            return (prior_cost, "heuristic", round(prior_rate, 3), n)

        spread_pct = ((max(fuels) - min(fuels)) / mean_f) * 100.0
        if spread_pct < 4.0:
            return (prior_cost, "heuristic", round(prior_rate, 3), n)

        # Robust pairwise Theil-Sen slopes: dt_s / (-dfuel_pct) for pairs with >= 2.5% fuel difference
        slopes: list[float] = []
        for i in range(n):
            f_i, t_i = samples[i]
            for j in range(i + 1, n):
                f_j, t_j = samples[j]
                df_pct = ((f_i - f_j) / mean_f) * 100.0
                if abs(df_pct) < 2.5:
                    continue
                # If f_i < f_j (saved fuel), df_pct < 0 -> pace cost = (t_i - t_j) / (-df_pct)
                slope = (t_i - t_j) / (-df_pct)
                # Clamp extreme driver-learning / traffic outliers to physical motorsport bounds
                slopes.append(max(0.015, min(0.16, slope)))

        if len(slopes) < 3:
            return (prior_cost, "heuristic", round(prior_rate, 3), n)

        slopes.sort()
        learned_rate = slopes[len(slopes) // 2]

        # Confidence weight grows with number of fuel-differentiated pairs & spread
        w = min(1.0, (len(slopes) / 10.0) * min(1.0, spread_pct / 8.0))
        blended_rate = (1.0 - w) * prior_rate + w * learned_rate
        # Above 8% saving, preserve mild nonlinearity (+30% marginal penalty)
        eff_cost = min(save_pct, 8.0) * blended_rate + max(0.0, save_pct - 8.0) * (blended_rate * 1.35)
        eff_rate = (eff_cost / save_pct) if save_pct > 0.05 else blended_rate

        source: Literal["heuristic", "blended", "telemetry"]
        if w >= 0.70:
            source = "telemetry"
        elif w >= 0.25:
            source = "blended"
        else:
            source = "heuristic"

        return (eff_cost, source, round(eff_rate, 3), n)

    def _reset_race_lifecycle_state(self, *, reset_manual_tyre: bool = False) -> None:
        """
        Resets per-race lifecycle flags (start/finish/Lap-1/crossover/pit/tactics) whenever a new race
        or a restart of the same race begins so radio & auto-tactics never remain locked after RACE_FINISH.
        """
        self._pit_stops_completed = 0
        self._entered_pit_after_racing = False
        self._pit_confirmed = False
        self._pit_confirm_checklist = ""
        self._white_flag_announced = False
        self._selected_plan_code = ""
        self._selected_plan_title = ""
        self._initial_plan_done = False
        self._pit_window_plan_done = False
        self._cliff_tactic_triggered = False
        self._last_tactic_lap = 0
        self._tactic_cooldown_mono = 0.0
        self._stint_lap_times.clear()
        self._stint_sector_bests = [None, None, None]
        self._filtered_outliers_count = 0
        self._last_lap_incident_tag = ""
        self._stint_fuel_start_l = 0.0
        self._stint_dist_m = 0.0
        self._lap_start_fuel_l = 0.0
        self._lap_dist_m = 0.0
        self._last_seen_lap_num = 0
        self._corridor_checks_done.clear()
        self._pit_entry_called_lap = -1
        self._pending_pit_exit_callout = False
        self._live_fuel_per_lap_l = None
        self._prev_pos_xz = None
        self._prev_live_ts_ms = 0
        self._race_start_announced = False
        self._race_start_mono = 0.0
        self._race_start_position = 0
        self._race_start_pos1_since_mono = 0.0
        self._race_finish_announced = False
        self._race_finished_mono = 0.0
        self._last_pit_exit_mono = 0.0
        self._lap1_summary_done = False
        self._stable_position = 0
        self._pending_position = 0
        self._pending_position_since_mono = 0.0
        self._overtake_made_count = 0
        self._overtake_lost_count = 0
        self._recent_high_speed_mono = 0.0
        self._accel_slip_samples.clear()
        self._tc_samples.clear()
        self._tyre_temp_samples.clear()
        self._dry_tyre_temp_c = None
        self._dry_base_lap_s = None
        self._last_dry_stint_compound = ""
        self._last_dry_stint_laps = 0
        self._last_dry_stint_deg_status = "unknown"
        self._last_dry_stint_deg_rate = 0.0
        self._last_crossover_announced = "optimal"
        self._crossover_tactic_triggered = "optimal"
        self._pending_crossover_status = "optimal"
        self._pending_crossover_since_mono = 0.0
        self._pit_assumed_tyre_compound = ""
        self._pit_assumed_tyre_set_mono = 0.0
        self._alert_cooldowns.clear()
        if reset_manual_tyre and self.config.tyre_compound_override != "auto":
            self.config.tyre_compound_override = "auto"
            self._save_config()

    def _register_completed_pit_stop(self) -> None:
        """Counts a completed pit stop once (30s dedup) and auto-assumes crossover target tyre unless manually set."""
        now = time.monotonic()
        if now - self._last_pit_count_mono < 30.0:
            return
        self._last_pit_count_mono = now
        self._last_pit_exit_mono = now
        self._pit_stops_completed += 1
        self._entered_pit_after_racing = False

        # Snapshot completed dry-stint wear before resetting stint data so later Inter -> Slick
        # crossover calls can choose Hard/Medium/Soft based on real measured wear!
        eff_prev, _ = self._resolve_effective_compound_key()
        if eff_prev in ("soft", "medium", "hard") and len(self._stint_lap_times) >= 2:
            st_laps, _, _, deg_rate, deg_st = self._compute_pace_degradation()
            self._last_dry_stint_compound = eff_prev
            self._last_dry_stint_laps = st_laps
            self._last_dry_stint_deg_status = deg_st
            self._last_dry_stint_deg_rate = deg_rate

        # Synchronize position silently on pit stop so pit-lane position loss never triggers OVERTAKE_LOST
        if self._last_frame is not None and self._last_frame.position > 0:
            self._stable_position = self._last_frame.position
            self._pending_position = 0

        # Combined pit-stop tyre tracking: if a weather crossover recommendation was active and the driver
        # did NOT manually pick a tyre within the last 60s (pit lane), auto-assume the recommended target tyre!
        if self._last_frame is not None and (now - self._manual_tyre_set_mono) > 60.0:
            w_info = self._compute_weather_and_crossover(self._last_frame, is_de=True)
            x_st = w_info["crossover_status"]
            target_map = {
                "switch_to_inters": "inter",
                "switch_to_wets": "wet",
                "switch_to_slicks": w_info.get("recommended_dry_compound") or "medium",
            }
            if x_st in target_map:
                self._pit_assumed_tyre_compound = target_map[x_st]
                self._pit_assumed_tyre_set_mono = now
                self._last_crossover_announced = "optimal"
                self._crossover_tactic_triggered = "optimal"
                self._pending_crossover_status = "optimal"
                self._pending_crossover_since_mono = 0.0

        self.reset_pit_confirm_on_pit_exit()

    def _compute_pace_degradation(
        self,
    ) -> tuple[int, Optional[float], float, float, Literal["unknown", "fresh", "improving", "gradual", "cliff"]]:
        """
        Estimates tyre degradation purely from stint lap-time progression (ideal for GT7 where
        tyre wear telemetry is unavailable). Filters out single-lap traffic/spin outliers and detects
        improving/drying tracks so lap-time-based wear estimation pauses instead of showing +0.00s.
        """
        n = len(self._stint_lap_times)
        if n == 0:
            return (0, None, 0.0, 0.0, "unknown")
        if n < 3:
            return (n, round(min(self._stint_lap_times), 3), 0.0, 0.0, "fresh")

        # True stint best lap (updates dynamically when track is drying or driver settles in)
        best_s = min(self._stint_lap_times)
        best_idx = self._stint_lap_times.index(best_s)
        opening_cnt = min(2, n)
        opening_avg = sum(self._stint_lap_times[:opening_cnt]) / opening_cnt

        # Look at last 2-3 laps, filtering single-lap spin/traffic spikes (> +4.5s) unless persistent
        tail = self._stint_lap_times[-3:]
        clean_tail = [t for t in tail if t <= best_s + 4.5]
        if not clean_tail:
            clean_tail = tail[-2:]

        recent_avg = sum(clean_tail) / len(clean_tail)
        overall_delta = recent_avg - opening_avg  # negative = getting faster (drying track / track evolution)
        overall_rate = overall_delta / max(1, n - 1)
        laps_since_best = (n - 1) - best_idx

        # Check for genuine post-peak tyre cliff (requires 2 consecutive worsening laps >= +0.85s off best)
        last_two = self._stint_lap_times[-2:]
        worsening_tail = len(last_two) == 2 and last_two[1] >= last_two[0] - 0.15
        persistent_cliff = len(last_two) == 2 and all(t >= best_s + 0.85 for t in last_two) and worsening_tail
        deg_from_best = max(0.0, recent_avg - best_s)

        if laps_since_best >= 2 and deg_from_best >= 1.1 and persistent_cliff:
            deg_rate = deg_from_best / max(1, laps_since_best)
            return (n, round(best_s, 3), round(deg_from_best, 2), round(deg_rate, 2), "cliff")

        # Detect improving / drying track: recent pace is clearly faster than stint opening
        if overall_delta <= -1.2 or overall_rate <= -0.35:
            return (n, round(best_s, 3), round(overall_delta, 2), round(overall_rate, 2), "improving")

        deg_rate = deg_from_best / max(1, laps_since_best) if laps_since_best > 0 else 0.0
        if laps_since_best >= 2 and deg_from_best >= 0.4:
            status: Literal["unknown", "fresh", "improving", "gradual", "cliff"] = "gradual"
        else:
            status = "fresh"

        return (n, round(best_s, 3), round(deg_from_best, 2), round(deg_rate, 2), status)

    def process_live_frame(self, frame: TelemetryFrame) -> Optional[RaceAlert]:
        # Ignore empty GT7 pause/menu frames (fuel=0, max_fuel=0, speed=0) so Pitwall values stay frozen while paused!
        if (
            self._last_frame is not None
            and self._last_valid_fuel_l > 0.05
            and frame.fuel <= 0.05
            and frame.max_fuel <= 1.0
            and frame.speed_kmh < 1.0
            and frame.current_lap == 0
            and frame.game == self._last_frame.game
        ):
            return None

        self._last_frame = frame
        self._last_frame_mono = time.monotonic()
        self._is_demo = False

        # Reset fuel burn & stint history when switching game/track/car OR when restarting the same race!
        sig = (frame.game, frame.track_id or frame.track_name, frame.car_id or frame.car_model)
        if any(sig):
            if any(self._race_session_sig) and sig != self._race_session_sig:
                self._fuel_burns_l.clear()
                self._lap_times_s.clear()
                self._clean_fuel_pace_samples.clear()
                self._historical_fuel_pace_samples.clear()
                self._last_valid_fuel_l = 0.0
                self._last_valid_max_fuel_l = 0.0
                self._est_track_length_m = 0.0
                self._last_lap_fuel_used_l = 0.0
                self._reset_race_lifecycle_state(reset_manual_tyre=True)
            else:
                # Detect same-track/same-car race restart (e.g., GT7 Retry or new race after previous RACE_FINISH!)
                restarted_after_finish = (
                    self._race_finish_announced
                    and not frame.flag_checkered
                    and (
                        frame.current_lap <= 1
                        or frame.completed_laps == 0
                        or (self._last_seen_lap_num >= 2 and frame.current_lap < self._last_seen_lap_num)
                    )
                )
                mid_race_restart = (
                    not frame.flag_checkered
                    and frame.current_lap == 1
                    and frame.completed_laps == 0
                    and self._last_seen_lap_num >= 2
                )
                if restarted_after_finish or mid_race_restart:
                    self._reset_race_lifecycle_state(reset_manual_tyre=False)
            self._race_session_sig = sig

        # Sample AWD-compatible traction slip & TC activity on-track for physics-based rain/grip detection
        # Collect traction-zone slip & TC samples ONLY during corner-exit acceleration
        # (55-165 km/h, throttle >= 50%, gear <= 4). High-speed straights (>165 km/h) never flush
        # the buffer with 0% samples, and gravel/spin spikes (<55 km/h or >25% slip) are ignored!
        in_pit_sample = bool(frame.is_in_pit_lane or frame.is_in_pit)
        gear_num = 0
        if frame.gear:
            g_str = str(frame.gear).strip().upper()
            if g_str.isdigit():
                gear_num = int(g_str)
        if not in_pit_sample and frame.speed_kmh >= 80.0:
            t_vals = [
                t
                for t in (frame.tyre_temp_fl, frame.tyre_temp_fr, frame.tyre_temp_rl, frame.tyre_temp_rr)
                if 15.0 < t < 160.0
            ]
            if t_vals:
                t_mean = sum(t_vals) / len(t_vals)
                self._tyre_temp_samples.append(t_mean)
                # Learn car/track dry slick operating temperature baseline (e.g. ~81 C at Spa)
                # so a sudden -6 C rain-cooling drop is caught immediately instead of waiting for < 68 C!
                cur_cat = self._resolve_active_tyre_category(frame)
                cur_slip = (
                    (sum(self._accel_slip_samples) / len(self._accel_slip_samples))
                    if len(self._accel_slip_samples) >= 8
                    else 0.0
                )
                cur_tc = (
                    (sum(self._tc_samples) / len(self._tc_samples))
                    if len(self._tc_samples) >= 10
                    else 0.0
                )
                if cur_cat in ("slick", "unknown") and t_mean >= 72.0 and cur_slip < 4.5 and cur_tc < 0.25:
                    if self._dry_tyre_temp_c is None:
                        self._dry_tyre_temp_c = t_mean
                    else:
                        self._dry_tyre_temp_c = self._dry_tyre_temp_c * 0.985 + t_mean * 0.015

        in_traction_zone = (
            not in_pit_sample
            and 55.0 <= frame.speed_kmh <= 165.0
            and frame.throttle >= 50.0
            and (gear_num == 0 or 1 <= gear_num <= 4)
        )
        if in_traction_zone:
            slip_val = float(frame.accel_slip_pct) if frame.accel_slip_pct is not None else None
            # Reject extreme gravel/grass/spin spikes (> 25% wheelspin) so off-track never calls Full Wets!
            is_gravel_spike = slip_val is not None and slip_val > 25.0
            if not is_gravel_spike:
                if slip_val is not None:
                    self._accel_slip_samples.append(max(0.0, slip_val))
                self._tc_samples.append(1 if frame.tc_active else 0)
        if not in_pit_sample and frame.speed_kmh >= 80.0:
            self._recent_high_speed_mono = self._last_frame_mono

        if frame.track_length_m > 300.0:
            self._est_track_length_m = frame.track_length_m

        # Track lap transitions for intra-lap progress & fuel-corridor coaching
        if frame.current_lap > 0 and frame.current_lap != self._last_seen_lap_num:
            if self._lap_dist_m > 1200.0 and self._est_track_length_m <= 300.0:
                self._est_track_length_m = self._lap_dist_m
            self._last_seen_lap_num = frame.current_lap
            self._lap_dist_m = 0.0
            self._lap_start_fuel_l = frame.fuel if frame.fuel > 0.05 else self._last_valid_fuel_l
            self._corridor_checks_done.clear()

        in_pit_now = bool(frame.is_in_pit_lane or frame.is_in_pit)
        exited_pit_lane_now = False
        if in_pit_now and not self._was_in_pit_lane:
            if len(self._stint_lap_times) >= 1 or self._stint_dist_m >= 800.0 or frame.completed_laps >= 1:
                self._entered_pit_after_racing = True
        if self._was_in_pit_lane and not in_pit_now:
            self._last_pit_exit_mono = time.monotonic()
            if frame.position > 0:
                self._stable_position = frame.position
                self._pending_position = 0
            if self._entered_pit_after_racing:
                self._register_completed_pit_stop()
                exited_pit_lane_now = True
            elif self._pit_confirmed:
                self.reset_pit_confirm_on_pit_exit()
                exited_pit_lane_now = True
        self._was_in_pit_lane = in_pit_now

        # Pause-resilient live fuel tracking (ignores transient fuel=0 frames from GT7 pause/menu!)
        if frame.max_fuel > 1.0:
            self._last_valid_max_fuel_l = frame.max_fuel
        if frame.fuel > 0.05:
            # Refuel detected -> reset intra-stint burn baseline AND count completed pit stop
            # (crucial for GT7 where IsInPitLane is sometimes unreliable, while tank refill is 100% certain!)
            if self._last_valid_fuel_l > 0.05 and frame.fuel > self._last_valid_fuel_l + 5.0:
                had_driven = (
                    self._entered_pit_after_racing
                    or len(self._stint_lap_times) >= 1
                    or self._stint_dist_m >= 1500.0
                    or frame.completed_laps >= 1
                )
                not_lap1_restart = (frame.current_lap == 0 or frame.current_lap >= 2)
                if had_driven and not_lap1_restart:
                    self._register_completed_pit_stop()
                    self._pending_pit_exit_callout = True
                self._stint_fuel_start_l = frame.fuel
                self._stint_dist_m = 0.0
                self._lap_start_fuel_l = frame.fuel
                self._lap_dist_m = 0.0
                self._corridor_checks_done.clear()
                self._live_fuel_per_lap_l = None
            elif self._stint_fuel_start_l <= 0.05:
                self._stint_fuel_start_l = frame.fuel
            if self._lap_start_fuel_l <= 0.05:
                self._lap_start_fuel_l = frame.fuel
            self._last_valid_fuel_l = frame.fuel

            # Accumulate driven distance while moving on track to estimate high-multiplier fuel burn even in Lap 1
            if not in_pit_now and frame.speed_kmh > 15.0:
                step_m = 0.0
                if frame.pos_x is not None and frame.pos_z is not None:
                    if self._prev_pos_xz is not None:
                        dx = frame.pos_x - self._prev_pos_xz[0]
                        dz = frame.pos_z - self._prev_pos_xz[1]
                        d = math.hypot(dx, dz)
                        if 0.05 < d < 45.0:
                            step_m = d
                    self._prev_pos_xz = (frame.pos_x, frame.pos_z)
                elif self._prev_live_ts_ms > 0 and frame.ts_ms > self._prev_live_ts_ms:
                    dt = min((frame.ts_ms - self._prev_live_ts_ms) / 1000.0, 0.5)
                    step_m = (frame.speed_kmh / 3.6) * dt
                self._prev_live_ts_ms = frame.ts_ms
                self._stint_dist_m += step_m
                self._lap_dist_m += step_m

                burned = self._stint_fuel_start_l - frame.fuel
                if self._stint_dist_m >= 600.0 and burned >= 0.25:
                    est_track_m = self._est_track_length_m if self._est_track_length_m > 300.0 else 5500.0
                    est_per_lap = (burned / self._stint_dist_m) * est_track_m
                    if 0.2 < est_per_lap < 85.0:
                        self._live_fuel_per_lap_l = est_per_lap
            else:
                self._prev_pos_xz = None
                self._prev_live_ts_ms = frame.ts_ms

        if not self.is_race_mode_active():
            return None

        is_de = settings.get_language() == "de"

        # Pit Exit White-Line & Cold-Tyres Reminder (fires once on pit exit or GT7 refuel acceleration)
        if (
            exited_pit_lane_now
            or (self._pending_pit_exit_callout and not in_pit_now and frame.speed_kmh >= 55.0)
        ):
            self._pending_pit_exit_callout = False
            if self._can_fire_alert("PIT_EXIT_REMINDER", 45.0):
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="PIT_EXIT_REMINDER",
                        severity="info",
                        title=(
                            "BOXENAUSFAHRT — Weiße Linie & Kalte Reifen"
                            if is_de
                            else "PIT EXIT — White Line & Cold Tyres"
                        ),
                        radio_script=(
                            "Boxenausfahrt! Weiße Ausfahrtslinie nicht überfahren, "
                            "Pit-Limiter aus – Vorsicht auf Verkehr und kalte Reifen."
                            if is_de
                            else "Pit exit! Do not cross the white exit line, "
                            "pit limiter off — watch for traffic and cold tyres."
                        ),
                        urgent=True,
                    )
                )

        # Intra-lap Pit Entry Final-Third Reminder + Fuel-Save Corridor Coaching
        if not in_pit_now and frame.speed_kmh > 25.0:
            st_live = self.get_state()
            prog = st_live.lap_progress_pct / 100.0
            cur_lap_num = frame.current_lap if frame.current_lap > 0 else self._last_seen_lap_num

            # 1. Final-Third Pit Entry Reminder (66%..92% of lap) — NEVER on final lap!
            if (
                not st_live.is_final_lap
                and (st_live.fuel_status == "box_now" or self._pit_confirmed)
                and 0.66 <= prog <= 0.92
                and self._pit_entry_called_lap != cur_lap_num
            ):
                self._pit_entry_called_lap = cur_lap_num
                if st_live.pit_speed_limit_kmh and st_live.pit_speed_limit_kmh > 10:
                    lim_txt = (
                        f"Pit-Limiter auf {int(round(st_live.pit_speed_limit_kmh))} km/h bereithalten"
                        if is_de
                        else f"prepare pit limiter at {int(round(st_live.pit_speed_limit_kmh))} km/h"
                    )
                else:
                    lim_txt = (
                        "Tempo rechtzeitig runter und Pit-Limiter bereithalten"
                        if is_de
                        else "slow down early and get ready for the pit limiter"
                    )
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="PIT_ENTRY_REMINDER",
                        severity="critical",
                        title=(
                            "BOXENEINFAHRT IN KÜRZE — Pit-Limiter & Linie!"
                            if is_de
                            else "PIT ENTRY AHEAD — Limiter & White Line!"
                        ),
                        radio_script=(
                            f"Boxeneinfahrt in Kürze! Jetzt rein: {lim_txt} "
                            "und die weiße Einfahrtslinie nicht überfahren."
                            if is_de
                            else f"Pit entry coming up! Box now: {lim_txt} "
                            "and do not cross the white entry line."
                        ),
                        urgent=True,
                    )
                )

            # 2. Calm Mid-Lap Fuel-Save Corridor Alert (SINGLE stable check at 55%..72% where fast/slow sectors balance out!)
            # Only speaks when clearly outside corridor (> +7% / +0.6L OR < -10% / -0.9L), max once every 90s!
            if (
                st_live.fuel_save_possible
                and st_live.fuel_target_per_lap_l
                and st_live.live_lap_fuel_projected_l is not None
                and st_live.fuel_corridor_status in ("over", "under")
                and 0.55 <= prog <= 0.72
                and 1 not in self._corridor_checks_done
                and self._can_fire_alert("FUEL_CORRIDOR", 90.0)
            ):
                self._corridor_checks_done.add(1)
                proj = st_live.live_lap_fuel_projected_l
                tgt = st_live.fuel_target_per_lap_l
                delta = st_live.fuel_corridor_delta_l
                if st_live.fuel_corridor_status == "over":
                    return self._record_alert(
                        RaceAlert(
                            timestamp=_utc_hhmmss(),
                            kind="FUEL_CORRIDOR_OVER",
                            severity="warning",
                            title=(
                                f"SPRIT ÜBER KORRIDOR (+{delta:.1f} L/R)"
                                if is_de
                                else f"FUEL OVER CORRIDOR (+{delta:.1f} L/lap)"
                            ),
                            radio_script=(
                                f"Sprit-Check: Hochgerechnet {proj:.1f} statt {tgt:.1f} Liter – "
                                "mehr Lift and Coast oder Fuel-Map runter!"
                                if is_de
                                else f"Fuel check: projecting {proj:.1f} versus {tgt:.1f} liters — "
                                "more lift and coast or turn the fuel map down!"
                            ),
                            urgent=True,
                        )
                    )
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="FUEL_CORRIDOR_UNDER",
                        severity="info",
                        title=(
                            f"SPRIT UNTER KORRIDOR ({delta:.1f} L/R)"
                            if is_de
                            else f"FUEL UNDER CORRIDOR ({delta:.1f} L/lap)"
                        ),
                        radio_script=(
                            f"Sprit-Check: Du liegst {abs(delta):.1f} Liter unter Zielverbrauch – "
                            "du kannst wieder etwas mehr Tempo machen!"
                            if is_de
                            else f"Fuel check: you are {abs(delta):.1f} liters under target — "
                            "you have margin to push a bit more!"
                        ),
                        urgent=True,
                    )
                )

        if not self.config.urgent_flag_radio_enabled:
            return None

        # Urgent real-time warnings (immediate pit radio, strict cooldowns so zero spam)
        if frame.flag_fcy and self._can_fire_alert("FLAG_FCY", 35.0):
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FLAG_FCY",
                    severity="critical",
                    title="Full Course Yellow",
                    radio_script=(
                        "Full Course Yellow! Tempo reduzieren, Pit-Limiter bereithalten."
                        if is_de
                        else "Full Course Yellow! Slow down and prepare the pit limiter."
                    ),
                    urgent=True,
                )
            )

        if frame.flag_yellow and self._can_fire_alert("FLAG_YELLOW", 20.0):
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FLAG_YELLOW",
                    severity="warning",
                    title="Gelbe Flagge voraus" if is_de else "Yellow flag ahead",
                    radio_script=(
                        "Achtung, gelbe Flagge voraus. Vorsicht vor stehenden Fahrzeugen."
                        if is_de
                        else "Caution, yellow flag ahead. Watch for stopped cars."
                    ),
                    urgent=True,
                )
            )

        if (frame.flag_blue or frame.faster_car_behind) and self._can_fire_alert("FLAG_BLUE", 20.0):
            cls = f" ({frame.car_behind_class})" if frame.car_behind_class else ""
            if is_de:
                gap = f" auf {frame.gap_behind_s:.1f} Sekunden" if frame.gap_behind_s is not None else ""
                title_b = f"Blaue Flagge / Schnelleres Auto{cls}"
                script_b = f"Blaue Flagge! Schnelleres Auto{cls} ist{gap} hinter dir, sauber vorbeilassen."
            else:
                gap = f" {frame.gap_behind_s:.1f} seconds" if frame.gap_behind_s is not None else ""
                title_b = f"Blue flag / Faster car{cls}"
                script_b = f"Blue flag! Faster car{cls} is{gap} behind you, let them through cleanly."
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FLAG_BLUE",
                    severity="warning",
                    title=title_b,
                    radio_script=script_b,
                    urgent=True,
                )
            )

        if frame.flag_white and not self._white_flag_announced:
            self._white_flag_announced = True
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FLAG_WHITE",
                    severity="info",
                    title="Weiße Flagge — Letzte Runde" if is_de else "White flag — Final lap",
                    radio_script=(
                        "Weiße Flagge, letzte Runde! Sauber ins Ziel bringen."
                        if is_de
                        else "White flag, final lap! Bring it home cleanly."
                    ),
                    urgent=True,
                )
            )

        # Below events are STRICTLY Race Mode only (never trigger in Practice / Qualifying!)
        if not self.is_race_mode_active():
            return None

        now = self._last_frame_mono
        eff_lang = "de" if is_de else "en"

        # 1. Race Finish / Checkered Flag summary (once per race)
        if (
            not self._race_finish_announced
            and (
                frame.flag_checkered
                or (
                    self._race_start_announced
                    and frame.total_laps > 0
                    and frame.completed_laps >= frame.total_laps
                )
            )
        ):
            self._race_finish_announced = True
            self._race_finished_mono = now
            pos_str = format_position_speech(frame.position, eff_lang) if frame.position > 0 else ""
            delta_pos = (
                (self._race_start_position - frame.position)
                if (self._race_start_position > 0 and frame.position > 0)
                else 0
            )
            best_s = min(self._lap_times_s) if self._lap_times_s else (frame.best_lap_time_s if frame.best_lap_time_s > 10.0 else 0.0)
            best_txt = _format_lap_clock(best_s)
            if is_de:
                gain_txt = (
                    f", {delta_pos} Plätze seit dem Start gutgemacht"
                    if delta_pos > 0
                    else (f", solide ins Ziel gebracht" if delta_pos == 0 else "")
                )
                best_part = f" Beste Runde {best_txt}." if best_txt else ""
                script = (
                    f"Zielflagge! {pos_str or 'Im Ziel'}{gain_txt}.{best_part} Starkes Rennen, sauber nach Hause gefahren!"
                )
                title = f"Zieldurchfahrt — {pos_str}" if pos_str else "Zieldurchfahrt — Rennen beendet"
            else:
                gain_txt = (
                    f", up {delta_pos} places from the start"
                    if delta_pos > 0
                    else (", solid drive to the flag" if delta_pos == 0 else "")
                )
                best_part = f" Best lap {best_txt}." if best_txt else ""
                script = (
                    f"Checkered flag! {pos_str or 'Finished'}{gain_txt}.{best_part} Great race, well brought home!"
                )
                title = f"Checkered Flag — {pos_str}" if pos_str else "Checkered Flag — Race Complete"
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="RACE_FINISH",
                    severity="info",
                    title=title,
                    radio_script=script,
                    urgent=False,
                )
            )

        # Once checkered flag / race finish has been announced, stay silent (no post-finish chatter)
        if self._race_finish_announced:
            return None

        # 2. Race Start motivation (Lap 1 rolling/standing start, once per race)
        # Guard against GT7 sending a transient position=1 on the very first rolling-start frames
        # before the real grid position settles (wait 2.0s when position==1 at lap start with opponents).
        if (
            not self._race_start_announced
            and frame.current_lap == 1
            and frame.completed_laps == 0
            and not in_pit_now
            and frame.speed_kmh >= 25.0
            and not frame.flag_checkered
        ):
            wait_pos1_settle = False
            if frame.position == 1 and frame.opponents_count >= 2 and frame.current_lap_time_s < 4.0:
                if self._race_start_pos1_since_mono == 0.0:
                    self._race_start_pos1_since_mono = now
                if (now - self._race_start_pos1_since_mono) < 2.0:
                    wait_pos1_settle = True
            else:
                self._race_start_pos1_since_mono = 0.0

            if not wait_pos1_settle:
                self._race_start_announced = True
                self._race_start_mono = now
                self._race_start_position = frame.position
                self._stable_position = frame.position
                pos_str = format_position_speech(frame.position, eff_lang) if frame.position > 0 else ""
                if is_de:
                    pos_prefix = f"Start von {pos_str}. " if pos_str else ""
                    script = f"Grüne Flagge — gutes Rennen! {pos_prefix}Sauber durch Kurve eins und Reifen auf Temperatur bringen."
                    title = f"Rennstart ({pos_str})" if pos_str else "Rennstart — Grüne Flagge"
                else:
                    pos_prefix = f"Starting {pos_str}. " if pos_str else ""
                    script = f"Green flag — have a great race! {pos_prefix}Keep it clean through Turn 1 and bring the tyres in."
                    title = f"Race Start ({pos_str})" if pos_str else "Race Start — Green Flag"
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="RACE_START",
                        severity="info",
                        title=title,
                        radio_script=script,
                        urgent=False,
                    )
                )

        # 3. Weather / Rain Crossover callout (persistence-hysteresis guarded; never on opening 45s or final 2 laps!)
        weather_info = self._compute_weather_and_crossover(frame, is_de=is_de)
        x_status = weather_info["crossover_status"]
        tyre_cat = weather_info["active_tyre_category"]
        w_source = weather_info["wetness_source"]
        near_finish_w = bool(
            frame.flag_white
            or frame.flag_checkered
            or (frame.total_laps > 0 and frame.current_lap >= frame.total_laps - 1)
        )
        past_opening_window = self._is_demo or self._race_start_mono == 0.0 or (now - self._race_start_mono) >= 45.0

        if x_status in ("switch_to_inters", "switch_to_wets", "switch_to_slicks"):
            if x_status != self._pending_crossover_status:
                self._pending_crossover_status = x_status
                self._pending_crossover_since_mono = now
            # Require sustained condition for physics-estimated wetness (12s when actively on slicks
            # as rain arrives so pit entry on long tracks like Spa isn't missed; 20s otherwise; 0s demo/manual/sim)
            if self._is_demo or w_source in ("manual", "sim"):
                req_hold_s = 0.0
            elif x_status == "switch_to_inters" and tyre_cat == "slick":
                req_hold_s = 12.0
            else:
                req_hold_s = 20.0
            held_long_enough = (now - self._pending_crossover_since_mono) >= req_hold_s
            if (
                not near_finish_w
                and past_opening_window
                and held_long_enough
                and x_status != self._last_crossover_announced
                and self._can_fire_alert("WEATHER_CROSSOVER", 150.0)
            ):
                self._last_crossover_announced = x_status
                eff_c_key, _ = self._resolve_effective_compound_key()
                eff_c_name_de = {
                    "hard": "Hards",
                    "medium": "Mediums",
                    "soft": "Softs",
                }.get(eff_c_key, "Slicks")
                eff_c_name_en = {
                    "hard": "Hards",
                    "medium": "Mediums",
                    "soft": "Softs",
                }.get(eff_c_key, "slicks")
                rec_dry = weather_info.get("recommended_dry_compound") or ""
                rec_dry_reason = weather_info.get("recommended_dry_compound_reason") or ""
                rec_dry_de = {"hard": "Hard", "medium": "Medium", "soft": "Soft"}.get(rec_dry, "Slicks")
                rec_dry_en = {"hard": "Hard", "medium": "Medium", "soft": "Soft"}.get(rec_dry, "slicks")
                if tyre_cat == "unknown":
                    if x_status == "switch_to_inters":
                        title_w = "Strecke nass — Intermediates" if is_de else "Wet Track — Intermediates"
                        script_w = (
                            "Die Strecke ist nass — momentan sind Intermediates die richtigen Reifen."
                            if is_de
                            else "Track is wet — Intermediates are currently the right tyre."
                        )
                    elif x_status == "switch_to_wets":
                        title_w = "Starkregen — Full Wets" if is_de else "Heavy Rain — Full Wets"
                        script_w = (
                            "Starke Nässe auf der Strecke — momentan sind Full Wets die richtigen Reifen."
                            if is_de
                            else "Heavy water on track — Full Wets are currently the right tyre."
                        )
                    else:
                        title_w = f"Strecke trocknet ab — {rec_dry_de}" if is_de else f"Track Drying — {rec_dry_en}"
                        reason_tail = f" ({rec_dry_reason})" if rec_dry_reason else ""
                        script_w = (
                            f"Die Strecke trocknet spürbar ab — bald sind {rec_dry_de}-Slicks wieder die schnellsten Reifen{reason_tail}."
                            if is_de
                            else f"Track is drying out noticeably — {rec_dry_en} slicks will soon be fastest{reason_tail}."
                        )
                elif x_status == "switch_to_inters":
                    title_w = "Crossover: Box auf Intermediates" if is_de else "Crossover: Box for Intermediates"
                    script_w = (
                        f"Crossover erreicht — die Strecke wird zu nass für deine {eff_c_name_de}. Diese Runde rein auf Intermediates!"
                        if is_de
                        else f"Crossover reached — track is too wet for your {eff_c_name_en}. Box this lap for Intermediates!"
                    )
                elif x_status == "switch_to_wets":
                    title_w = "Crossover: Full Wets"
                    script_w = (
                        "Starkregen-Crossover erreicht — viel Wasser auf der Strecke, Wechsel auf Full Wets empfohlen!"
                        if is_de
                        else "Heavy-rain crossover reached — standing water on track, recommend Full Wets!"
                    )
                else:
                    title_w = f"Crossover: {rec_dry_de} (Slicks)" if is_de else f"Crossover: {rec_dry_en} (Slicks)"
                    reason_tail = f" {rec_dry_reason}." if rec_dry_reason else ""
                    script_w = (
                        f"Die Strecke trocknet ab — Crossover erreicht! Rein auf {rec_dry_de}.{reason_tail}"
                        if is_de
                        else f"Track is drying — crossover reached! Box for {rec_dry_en} slicks.{reason_tail}"
                    )
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="WEATHER_CROSSOVER",
                        severity="warning",
                        title=title_w,
                        radio_script=script_w,
                        urgent=True,
                    )
                )
        else:
            self._pending_crossover_status = "optimal"
            self._pending_crossover_since_mono = 0.0

        # 4. Incident / Off-Track motivational recovery (strictly on-track, not pit/start/FCY/yellow)
        if (
            not in_pit_now
            and not frame.flag_fcy
            and not frame.flag_yellow
            and not frame.flag_checkered
            and self._recent_high_speed_mono > 0.0
            and (now - self._recent_high_speed_mono) <= 12.0
            and (self._race_start_mono == 0.0 or (now - self._race_start_mono) >= 15.0)
            and frame.speed_kmh < 20.0
            and self._can_fire_alert("INCIDENT_RECOVERY", 120.0)
        ):
            self._recent_high_speed_mono = 0.0
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="INCIDENT_RECOVERY",
                    severity="info",
                    title="Zurück in den Rhythmus" if is_de else "Recover & Rebuild Rhythm",
                    radio_script=(
                        "Alles gut — sicher wieder einreihen, kurz durchatmen und den Rhythmus neu aufbauen."
                        if is_de
                        else "All good — rejoin safely, take a breath, and rebuild your rhythm."
                    ),
                    urgent=False,
                )
            )

        # 5. Stable Overtake / Overtaken motivational calls (ONLY from Lap 2+, >= 5s stability, out of pits & pit cooldown!)
        in_pit_cooldown = (
            (self._last_pit_count_mono > 0.0 and (now - self._last_pit_count_mono) < 45.0)
            or (self._last_pit_exit_mono > 0.0 and (now - self._last_pit_exit_mono) < 45.0)
        )
        if in_pit_now or in_pit_cooldown or self._pit_confirmed:
            if frame.position > 0:
                self._stable_position = frame.position
                self._pending_position = 0
        elif (
            frame.current_lap >= 2
            and frame.position > 0
            and not frame.flag_fcy
            and not frame.flag_checkered
            and frame.speed_kmh >= 95.0
        ):
            if self._stable_position <= 0:
                self._stable_position = frame.position
                self._pending_position = 0
            elif frame.position != self._stable_position:
                if frame.position != self._pending_position:
                    self._pending_position = frame.position
                    self._pending_position_since_mono = now
                elif (now - self._pending_position_since_mono) >= 5.0:
                    prev_pos = self._stable_position
                    new_pos = frame.position
                    self._stable_position = new_pos
                    self._pending_position = 0
                    pos_str = format_position_speech(new_pos, eff_lang)
                    if new_pos < prev_pos and self._can_fire_alert("OVERTAKE_MADE", 75.0):
                        idx = self._overtake_made_count % 3
                        self._overtake_made_count += 1
                        de_lines = [
                            f"Starkes Manöver — du bist jetzt auf {pos_str}! Weiter so!",
                            f"Sauber vorbeigegangen! {pos_str} gehört dir — jetzt Lücke rausfahren.",
                            f"Mega Überholmanöver auf {pos_str}! Konzentration hochhalten.",
                        ]
                        en_lines = [
                            f"Great move — up to {pos_str}! Keep pushing!",
                            f"Clean pass! {pos_str} is yours — now break the tow.",
                            f"Mega overtake for {pos_str}! Stay focused.",
                        ]
                        return self._record_alert(
                            RaceAlert(
                                timestamp=_utc_hhmmss(),
                                kind="OVERTAKE_MADE",
                                severity="info",
                                title=f"Überholung — {pos_str}" if is_de else f"Overtake — {pos_str}",
                                radio_script=de_lines[idx] if is_de else en_lines[idx],
                                urgent=False,
                            )
                        )
                    if new_pos > prev_pos and self._can_fire_alert("OVERTAKE_LOST", 90.0):
                        idx = self._overtake_lost_count % 2
                        self._overtake_lost_count += 1
                        de_lines = [
                            f"Kopf hoch, jetzt auf {pos_str} — bleib im Windschatten und hol ihn dir zurück.",
                            f"Kein Stress auf {pos_str} — ruhig bleiben, Reifen schonen und auf deine Chance warten.",
                        ]
                        en_lines = [
                            f"Head down in {pos_str} — stay in the tow and fight back.",
                            f"No worries in {pos_str} — stay calm, manage tyres, and wait for your chance.",
                        ]
                        return self._record_alert(
                            RaceAlert(
                                timestamp=_utc_hhmmss(),
                                kind="OVERTAKE_LOST",
                                severity="info",
                                title=f"Position verloren — {pos_str}" if is_de else f"Position Lost — {pos_str}",
                                radio_script=de_lines[idx] if is_de else en_lines[idx],
                                urgent=False,
                            )
                        )
            else:
                self._pending_position = 0

        return None

    def on_lap_finished(
        self,
        lap_time_s: float,
        fuel_used_l: float,
        *,
        s1_s: Optional[float] = None,
        s2_s: Optional[float] = None,
        s3_s: Optional[float] = None,
        incident_tag: str = "",
        is_clean: bool = True,
    ) -> Optional[RaceAlert]:
        detected_tag = incident_tag

        # Live single-sector outlier check against stint sector bests (spin/traffic in 1 sector != tyre wear!)
        secs = [s1_s, s2_s, s3_s]
        if (
            not detected_tag
            and all(v is not None and v >= 3.0 for v in secs)
            and all(b is not None for b in self._stint_sector_bests)
        ):
            deltas = [float(secs[i]) - float(self._stint_sector_bests[i]) for i in range(3)]  # type: ignore[arg-type]
            worst_i = max(range(3), key=lambda idx: deltas[idx])
            worst_d = deltas[worst_i]
            others = [deltas[i] for i in range(3) if i != worst_i]
            other_avg = sum(others) / 2.0
            if worst_d >= 2.0 and (worst_d - other_avg) >= 1.7 and other_avg <= 1.2:
                detected_tag = "sector_outlier"

        self._last_lap_incident_tag = detected_tag
        if 0.2 < fuel_used_l < 85.0:
            self._last_lap_fuel_used_l = fuel_used_l
        if self._lap_dist_m > 1200.0 and self._est_track_length_m <= 300.0:
            self._est_track_length_m = self._lap_dist_m
        self._lap_dist_m = 0.0
        self._lap_start_fuel_l = self._last_valid_fuel_l
        self._corridor_checks_done.clear()
        lap_is_clean = bool(is_clean and not detected_tag)

        if lap_is_clean:
            if 20.0 < lap_time_s < 600.0:
                self._lap_times_s.append(lap_time_s)
                self._stint_lap_times.append(lap_time_s)
                if len(self._stint_lap_times) > 40:
                    self._stint_lap_times = self._stint_lap_times[-40:]
                # Track dry-track reference lap time for rain crossover pace-loss math
                cur_wet = self._last_frame.track_wetness_pct if self._last_frame is not None else None
                if (cur_wet is None or cur_wet < 15.0) and self.config.weather_override in ("auto", "dry"):
                    if self._dry_base_lap_s is None or lap_time_s < self._dry_base_lap_s:
                        self._dry_base_lap_s = lap_time_s
            # Update stint best sectors from clean laps only
            for i in range(3):
                sv = secs[i]
                if sv is not None and sv >= 3.0:
                    cur_b = self._stint_sector_bests[i]
                    if cur_b is None or sv < cur_b:
                        self._stint_sector_bests[i] = sv
            # Support normal sims (1-5 L/lap) AND GT7 high fuel-consumption multipliers (up to 10x / ~80 L/lap!)
            if 0.2 < fuel_used_l < 85.0:
                self._fuel_burns_l.append(fuel_used_l)
                if 20.0 < lap_time_s < 600.0:
                    self._clean_fuel_pace_samples.append((fuel_used_l, lap_time_s))
                    if len(self._clean_fuel_pace_samples) > 30:
                        self._clean_fuel_pace_samples = self._clean_fuel_pace_samples[-30:]
        else:
            self._filtered_outliers_count += 1
            # For an isolated sector_outlier (not pit/spin), still allow sane fuel burn if no other data yet
            if detected_tag == "sector_outlier" and not self._fuel_burns_l and 0.2 < fuel_used_l < 85.0:
                self._fuel_burns_l.append(fuel_used_l)

        # Update lap-over-lap closing rates for car ahead & behind
        f = self._last_frame
        if f is not None:
            if f.gap_ahead_s is not None:
                if self._prev_lap_gap_ahead is not None:
                    self._gap_ahead_trend_s = round(f.gap_ahead_s - self._prev_lap_gap_ahead, 2)
                self._prev_lap_gap_ahead = f.gap_ahead_s
            if f.gap_behind_s is not None:
                if self._prev_lap_gap_behind is not None:
                    self._gap_behind_trend_s = round(f.gap_behind_s - self._prev_lap_gap_behind, 2)
                self._prev_lap_gap_behind = f.gap_behind_s

        if not self.is_race_mode_active() or self._race_finish_announced:
            return None

        state = self.get_state()

        # Lap 1 completion summary (replaces noisy lap-1 position chatter!)
        if (
            not self._lap1_summary_done
            and f is not None
            and f.completed_laps == 1
            and state.fuel_status != "box_now"
        ):
            self._lap1_summary_done = True
            if f.position > 0:
                self._stable_position = f.position
            is_de = settings.get_language() == "de"
            eff_lang = "de" if is_de else "en"
            pos_str = format_position_speech(f.position, eff_lang) if f.position > 0 else ""
            delta_pos = (
                (self._race_start_position - f.position)
                if (self._race_start_position > 0 and f.position > 0)
                else 0
            )
            if is_de:
                if delta_pos > 0:
                    chg = f", {delta_pos} {'Platz' if delta_pos == 1 else 'Plätze'} gutgemacht"
                elif delta_pos < 0:
                    lost = abs(delta_pos)
                    chg = f", {lost} {'Platz' if lost == 1 else 'Plätze'} verloren — dranbleiben"
                else:
                    chg = ", Position sauber gehalten"
                pos_clause = f"du liegst auf {pos_str}{chg}" if pos_str else "Startrunde sauber absolviert"
                script1 = f"Runde eins überstanden — {pos_clause}. Jetzt Rhythmus finden!"
                title1 = f"Start-Bilanz (Runde 1 • {pos_str})" if pos_str else "Start-Bilanz (Runde 1)"
            else:
                if delta_pos > 0:
                    chg = f", up {delta_pos} {'place' if delta_pos == 1 else 'places'}"
                elif delta_pos < 0:
                    lost = abs(delta_pos)
                    chg = f", down {lost} {'place' if lost == 1 else 'places'} — stay on it"
                else:
                    chg = ", held position cleanly"
                pos_clause = f"running {pos_str}{chg}" if pos_str else "clean opening lap"
                script1 = f"Lap one complete — {pos_clause}. Settle into your rhythm!"
                title1 = f"Opening Lap Summary ({pos_str})" if pos_str else "Opening Lap Summary"
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="LAP1_SUMMARY",
                    severity="info",
                    title=title1,
                    radio_script=script1,
                    urgent=False,
                )
            )

        return self._build_post_lap_race_alert(state)

    def _build_post_lap_race_alert(
        self, state: RaceStrategyState, lang: Optional[str] = None
    ) -> Optional[RaceAlert]:
        # Suppress redundant BOX_NOW / PIT_SOON nagging once driver already confirmed Pit Stop!
        if self._pit_confirmed:
            return None

        is_de = settings.get_language(lang) == "de"

        # On the FINAL LAP: NEVER call "Box this lap!" — either push to the finish or coast across the line!
        if state.is_final_lap:
            if state.fuel_status == "fuel_save":
                return self._record_alert(
                    RaceAlert(
                        timestamp=_utc_hhmmss(),
                        kind="FINAL_LAP_FUEL",
                        severity="warning",
                        title=(
                            "LETZTE RUNDE — Sprit sparen bis ins Ziel!"
                            if is_de
                            else "FINAL LAP — Save fuel to the flag!"
                        ),
                        radio_script=(
                            "Letzte Runde! Sprit ist extrem knapp – maximal Lift and Coast bis zur Ziellinie, nicht mehr boxen!"
                            if is_de
                            else "Final lap! Fuel is critically low — maximum lift and coast to the line, do not pit!"
                        ),
                        urgent=False,
                    )
                )
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FINAL_LAP_OK",
                    severity="info",
                    title=(
                        "LETZTE RUNDE — Sprit reicht!"
                        if is_de
                        else "FINAL LAP — Fuel is good!"
                    ),
                    radio_script=(
                        "Letzte Runde! Sprit reicht bis ins Ziel, sauber nach Hause fahren."
                        if is_de
                        else "Final lap! Fuel is good to the finish, bring it home cleanly."
                    ),
                    urgent=False,
                )
            )

        # Priority 1: BOX THIS LAP (with clear Pit-Limiter & White-Line hint; repeated again in final third!)
        if state.fuel_status == "box_now":
            if is_de:
                tyre_txt = "Reifen wechseln" if state.change_tyres_recommended else "ohne Reifenwechsel"
                limit_txt = f", Pit-Limit {int(round(state.pit_speed_limit_kmh))} km/h" if state.pit_speed_limit_kmh else ""
                refuel_txt = f"{state.refuel_required_l:.0f} Liter nachtanken" if state.refuel_required_l > 0.5 else "Tank prüfen"
                box_script = f"Box diese Runde! {refuel_txt}, {tyre_txt}{limit_txt} – ich melde mich im letzten Drittel nochmal vor der Einfahrt."
            else:
                tyre_txt = "change tyres" if state.change_tyres_recommended else "no tyre change"
                limit_txt = f", pit limit {int(round(state.pit_speed_limit_kmh))} km/h" if state.pit_speed_limit_kmh else ""
                refuel_txt = f"add {state.refuel_required_l:.0f} liters" if state.refuel_required_l > 0.5 else "check fuel"
                box_script = f"Box this lap! {refuel_txt}, {tyre_txt}{limit_txt} — I will remind you again before pit entry."
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="BOX_NOW",
                    severity="critical",
                    title="BOX THIS LAP",
                    radio_script=box_script,
                    urgent=False,
                )
            )

        # Priority 2: Every-Lap Fuel-Save Corridor Confirmation (on-target confirmation OR over/under adjustment!)
        if state.fuel_save_possible and state.fuel_target_per_lap_l:
            tgt = state.fuel_target_per_lap_l
            last_burn = self._last_lap_fuel_used_l
            tol = max(0.30, tgt * 0.05)
            target_stops = state.fuel_save_target_stops or 0

            if last_burn > 0.2:
                diff = last_burn - tgt
                if abs(diff) <= tol:
                    if is_de:
                        script = f"Sprit-Check: Perfekt im Korridor! {last_burn:.1f} Liter verbraucht, Ziel {tgt:.1f} – genau so weiterfahren."
                        title = f"SPRIT IM KORRIDOR ({last_burn:.1f} / {tgt:.1f} L)"
                    else:
                        script = f"Fuel check: right on target! Used {last_burn:.1f} liters, target {tgt:.1f} — keep doing exactly that."
                        title = f"FUEL ON TARGET ({last_burn:.1f} / {tgt:.1f} L)"
                elif diff > tol:
                    if is_de:
                        script = f"Sprit-Check: {last_burn:.1f} Liter verbraucht, {diff:.1f} über Ziel! Nächste Runde mehr sparen, neues Ziel {tgt:.1f} Liter."
                        title = f"SPRIT ÜBER ZIEL ({last_burn:.1f} vs {tgt:.1f} L)"
                    else:
                        script = f"Fuel check: burned {last_burn:.1f} liters, {diff:.1f} over target! Save more next lap, new target {tgt:.1f} liters."
                        title = f"FUEL OVER TARGET ({last_burn:.1f} vs {tgt:.1f} L)"
                else:
                    if is_de:
                        script = f"Sprit-Check: Stark gespart, nur {last_burn:.1f} Liter – {abs(diff):.1f} unter Ziel! Du hast Luft, neues Ziel {tgt:.1f} Liter."
                        title = f"SPRIT UNTER ZIEL ({last_burn:.1f} vs {tgt:.1f} L)"
                    else:
                        script = f"Fuel check: great saving, only {last_burn:.1f} liters — {abs(diff):.1f} under target! You have margin, new target {tgt:.1f} liters."
                        title = f"FUEL UNDER TARGET ({last_burn:.1f} vs {tgt:.1f} L)"
            elif target_stops == 0:
                if is_de:
                    script = f"Sprit sparen statt Extra-Stopp! Zielverbrauch {tgt:.1f} Liter pro Runde – spart dir netto rund {state.fuel_save_net_gain_s:.0f} Sekunden."
                    title = f"SPRIT SPAREN (Ziel {tgt:.1f} L/R)"
                else:
                    script = f"Save fuel to skip the extra stop! Target {tgt:.1f} liters per lap — gains around {state.fuel_save_net_gain_s:.0f} seconds net."
                    title = f"SAVE FUEL (Target {tgt:.1f} L/lap)"
            else:
                if is_de:
                    script = f"Früh Sprit sparen! Mit {tgt:.1f} Litern pro Runde reichen {target_stops} statt {target_stops + 1} Stopps – rund {state.fuel_save_net_gain_s:.0f} Sekunden schneller."
                    title = f"FRÜH SPRIT SPAREN (Ziel {tgt:.1f} L/R)"
                else:
                    script = f"Start saving fuel early! At {tgt:.1f} liters per lap we do {target_stops} instead of {target_stops + 1} stops — about {state.fuel_save_net_gain_s:.0f} seconds quicker."
                    title = f"EARLY FUEL SAVE (Target {tgt:.1f} L/lap)"

            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FUEL_SAVE",
                    severity="warning" if (last_burn > tgt + tol) else "info",
                    title=title,
                    radio_script=script,
                    urgent=False,
                )
            )

        # Priority 3: Pit window approaching (<= 3.2 laps fuel left)
        if state.fuel_status == "pit_soon" and state.pit_window_laps_left is not None:
            laps_left = max(1, int(round(state.fuel_laps_remaining)))
            if is_de:
                tyre_txt = "Reifenwechsel einplanen" if state.change_tyres_recommended else "Reifen halten noch"
                title_p = f"Boxenstopp in ~{laps_left} Runden"
                script_p = f"Noch etwa {laps_left} Runden Sprit. Stopp vorbereiten: {state.refuel_required_l:.0f} Liter tanken, {tyre_txt}."
            else:
                tyre_txt = "plan a tyre change" if state.change_tyres_recommended else "tyres are still fine"
                title_p = f"Pit stop in ~{laps_left} laps"
                script_p = f"About {laps_left} laps of fuel left. Prepare pit stop: add {state.refuel_required_l:.0f} liters, {tyre_txt}."
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="PIT_SOON",
                    severity="warning",
                    title=title_p,
                    radio_script=script_p,
                    urgent=False,
                )
            )

        # Priority 3: Fuel-saving opportunity to avoid an extra stop
        if state.fuel_save_possible and self._can_fire_alert("FUEL_SAVE", 180.0):
            return self._record_alert(
                RaceAlert(
                    timestamp=_utc_hhmmss(),
                    kind="FUEL_SAVE",
                    severity="info",
                    title="Fuel-Saving spart Boxenstopp" if is_de else "Fuel saving skips pit stop",
                    radio_script=(
                        f"Dir fehlen nur {state.fuel_save_deficit_l:.1f} Liter bis ins Ziel. "
                        "Mit leichtem Lift and Coast sparst du dir den Extra-Boxenstopp."
                        if is_de
                        else f"You are only {state.fuel_save_deficit_l:.1f} liters short of the finish. "
                        "Light lift and coast will save you an entire pit stop."
                    ),
                    urgent=False,
                )
            )

        # Priority 4: Position & Traffic Gaps (ahead/behind + closing trend)
        # Skip empty position-only calls (e.g. GT7 where opponent gaps are unavailable — never spam "Platz 14."!)
        eff_lang = "de" if is_de else "en"
        detail_parts: list[str] = []
        if state.gap_ahead_s is not None and state.gap_ahead_s < 15.0:
            trend = ""
            if state.gap_ahead_trend_s is not None and state.gap_ahead_trend_s <= -0.15:
                trend = (
                    f", du holst {abs(state.gap_ahead_trend_s):.1f} Sekunden auf"
                    if is_de
                    else f", closing by {abs(state.gap_ahead_trend_s):.1f} seconds"
                )
            detail_parts.append(
                f"nach vorn {state.gap_ahead_s:.1f} Sekunden{trend}"
                if is_de
                else f"gap ahead {state.gap_ahead_s:.1f} seconds{trend}"
            )
        if state.gap_behind_s is not None and state.gap_behind_s < 10.0:
            trend = ""
            if state.gap_behind_trend_s is not None and state.gap_behind_trend_s <= -0.15:
                trend = (
                    f", kommt {abs(state.gap_behind_trend_s):.1f} näher"
                    if is_de
                    else f", closing by {abs(state.gap_behind_trend_s):.1f}"
                )
            detail_parts.append(
                f"nach hinten {state.gap_behind_s:.1f} Sekunden{trend}"
                if is_de
                else f"gap behind {state.gap_behind_s:.1f} seconds{trend}"
            )

        hot_wheels = [w.position for w in state.wheels if w.status == "hot"]
        if hot_wheels:
            detail_parts.append(
                f"Achtung: {'/'.join(hot_wheels)} überhitzen"
                if is_de
                else f"Watch out: {'/'.join(hot_wheels)} overheating"
            )

        if not detail_parts:
            return None

        parts: list[str] = []
        if state.position > 0:
            parts.append(format_position_speech(state.position, eff_lang))
        parts.extend(detail_parts)

        script = ". ".join(parts[:2]) + "."
        return self._record_alert(
            RaceAlert(
                timestamp=_utc_hhmmss(),
                kind="GAP_UPDATE",
                severity="info",
                title="Runden-Status & Abstände" if is_de else "Lap Status & Gaps",
                radio_script=script,
                urgent=False,
            )
        )

    def simulate_demo_scenario(self, scenario: str = "pit_window", lang: Optional[str] = None) -> RaceAlert:
        """Populates realistic live GT3 race telemetry so the user can test Race Mode offline."""
        self.config.mode = "race"
        self._is_demo = True
        self._last_frame_mono = time.monotonic()
        self._lap_times_s = deque([138.2, 138.5, 137.9, 138.4], maxlen=6)
        self._fuel_burns_l = deque([3.18, 3.22, 3.15, 3.20], maxlen=6)
        self._gap_ahead_trend_s = -0.34
        self._gap_behind_trend_s = -0.22

        fuel_val = 9.2
        flag_yellow = False
        flag_blue = False
        flag_fcy = False
        faster_behind = False
        gap_behind = 2.1
        car_behind_cls = "GT3"
        track_wetness_val: Optional[float] = 0.0
        rain_intensity_val: Optional[float] = 0.0
        accel_slip_val: Optional[float] = 1.2
        demo_temp_fl = 96.4 if scenario == "box_now" else 89.2
        demo_temp_other = 88.0

        if scenario == "box_now":
            fuel_val = 4.1
        elif scenario == "fuel_save":
            fuel_val = 28.2
        elif scenario == "yellow_flag":
            fuel_val = 22.0
            flag_yellow = True
        elif scenario == "blue_flag":
            fuel_val = 24.0
            flag_blue = True
            faster_behind = True
            gap_behind = 1.3
            car_behind_cls = "Hypercar"
        elif scenario == "rain_crossover":
            fuel_val = 24.5
            track_wetness_val = 46.0
            rain_intensity_val = 62.0
            accel_slip_val = 11.4
            demo_temp_fl = 61.5
            demo_temp_other = 60.2
            self.config.weather_override = "auto"
            self.config.tyre_compound_override = "auto"
            self._last_crossover_announced = "optimal"
            self._crossover_tactic_triggered = "optimal"
            self._accel_slip_samples.clear()
            for _ in range(12):
                self._accel_slip_samples.append(11.4)

        frame = TelemetryFrame(
            ts_ms=int(time.time() * 1000),
            game="AssettoCorsaCompetizione",
            session_type="Race",
            track_id="spa_2024",
            track_name="Circuit de Spa-Francorchamps",
            track_length_m=7004.0,
            car_id="porsche_992_gt3_r",
            car_model="Porsche 992 GT3 R",
            car_class="GT3",
            current_lap=14,
            completed_laps=13,
            current_lap_time_s=64.2,
            last_lap_time_s=138.4,
            session_is_race=True,
            session_limited_by_time=True,
            session_time_left_s=1280.0,  # ~21:20 left (~10 laps)
            position=5,
            class_position=4,
            opponents_count=28,
            pit_speed_limit_kmh=60.0,
            tyre_compound="DHE Dry",
            flag_yellow=flag_yellow,
            flag_blue=flag_blue,
            flag_fcy=flag_fcy,
            flag_green=not (flag_yellow or flag_blue or flag_fcy),
            car_ahead_name="M. Engel",
            car_ahead_class="GT3",
            car_ahead_pos=4,
            gap_ahead_s=1.45,
            car_behind_name="K. Estre" if not faster_behind else "A. Fuoco (499P)",
            car_behind_class=car_behind_cls,
            car_behind_pos=6 if not faster_behind else 1,
            gap_behind_s=gap_behind,
            faster_car_behind=faster_behind,
            speed_kmh=234.0,
            fuel=fuel_val,
            max_fuel=120.0,
            track_wetness_pct=track_wetness_val,
            rain_intensity_pct=rain_intensity_val,
            accel_slip_pct=accel_slip_val,
            tyre_temp_fl=demo_temp_fl,
            tyre_temp_fr=demo_temp_other + 2.0,
            tyre_temp_rl=demo_temp_other - 1.5,
            tyre_temp_rr=demo_temp_other - 2.0,
            tyre_press_fl=27.3,
            tyre_press_fr=26.9,
            tyre_press_rl=26.6,
            tyre_press_rr=26.5,
            tyre_wear_fl=34.0 if scenario == "box_now" else 68.0,
            tyre_wear_fr=44.0 if scenario == "box_now" else 74.0,
            tyre_wear_rl=58.0,
            tyre_wear_rr=61.0,
        )
        self._last_frame = frame

        # Clear cooldowns for demo trigger so user gets instant feedback
        self._alert_cooldowns.clear()
        if flag_yellow or flag_blue or flag_fcy or scenario == "rain_crossover":
            alert = self.process_live_frame(frame)
            self._is_demo = True
            if alert:
                return alert
        state = self.get_state(lang=lang)
        alert = self._build_post_lap_race_alert(state, lang=lang)
        assert alert is not None
        return alert

    def _resolve_effective_compound_key(
        self,
    ) -> tuple[Literal["auto", "hard", "medium", "soft", "slick", "inter", "wet"], bool]:
        """
        Returns (effective_compound_key, assumed_on_pit).
        Manual choice always wins if set after (or without) a pit-stop assumption.
        """
        if self._pit_assumed_tyre_compound and self._pit_assumed_tyre_set_mono > self._manual_tyre_set_mono:
            return (self._pit_assumed_tyre_compound, True)  # type: ignore[return-value]
        return (self.config.tyre_compound_override, False)

    def _resolve_active_tyre_category(self, f: TelemetryFrame) -> Literal["slick", "inter", "wet", "unknown"]:
        eff_key, _ = self._resolve_effective_compound_key()
        if eff_key in ("hard", "medium", "soft", "slick"):
            return "slick"
        if eff_key == "inter":
            return "inter"
        if eff_key == "wet":
            return "wet"
        comp = (f.tyre_compound or "").strip().lower()
        if not comp:
            return "unknown"
        if any(tok in comp for tok in ("wet", "rain", "heavy", "w ")):
            return "wet"
        if any(tok in comp for tok in ("inter", "im", "int")):
            return "inter"
        return "slick"

    def _recommend_dry_compound(
        self,
        f: TelemetryFrame,
        *,
        is_de: bool,
    ) -> tuple[Literal["hard", "medium", "soft"], str]:
        """
        Recommends Soft (RS), Medium (RM), or Hard (RH) when switching from wet tyres to slicks.
        Dynamically combines:
          1. Remaining race distance & fuel-split stint length in km (track_length_m * target_stint_laps),
          2. Real measured tyre wear from an earlier dry stint in the same race (compound, laps, cliff/deg_rate),
          3. Pit stop time loss (pit_stop_loss_s — high loss favors durable tyres to avoid an extra stop),
          4. Car class wear sensitivity (Formula/LMP/Hypercar vs GT3 vs Road).
        """
        now = time.monotonic()
        avg_lap_s = (
            sum(self._lap_times_s) / len(self._lap_times_s)
            if self._lap_times_s
            else (f.last_lap_time_s if f.last_lap_time_s > 20.0 else (f.best_lap_time_s if f.best_lap_time_s > 20.0 else 120.0))
        )

        # Estimate remaining race laps (live game truth wins over stale manual fallback in real races!)
        laps_rem: Optional[float] = None
        if not self._is_demo and f.session_time_left_s > 1.0:
            laps_rem = max(1.0, float(math.ceil(f.session_time_left_s / max(avg_lap_s, 30.0))))
        elif not self._is_demo and f.remaining_laps > 0:
            laps_rem = max(1.0, float(f.remaining_laps))
        elif not self._is_demo and f.total_laps > 0 and f.current_lap > 0:
            laps_rem = max(1.0, float(f.total_laps - f.current_lap + 1))
        elif self.config.distance_override_mode == "time_min" and self.config.distance_override_value > 0:
            rem_s = max(0.0, self.config.distance_override_value * 60.0 - max(0.0, now - self._manual_start_mono))
            laps_rem = max(1.0, float(math.ceil(rem_s / max(avg_lap_s, 30.0))))
        elif self.config.distance_override_mode == "laps" and self.config.distance_override_value > 0:
            done = max(0, f.current_lap - self._manual_start_lap)
            laps_rem = max(1.0, float(self.config.distance_override_value - done))
        elif f.session_time_left_s > 1.0:
            laps_rem = max(1.0, float(math.ceil(f.session_time_left_s / max(avg_lap_s, 30.0))))
        elif f.total_laps > 0 and f.current_lap > 0:
            laps_rem = max(1.0, float(f.total_laps - f.current_lap + 1))

        # Estimate if additional fuel stops will divide the remaining distance into shorter stints
        fuel_per_lap = (
            (sum(self._fuel_burns_l) / len(self._fuel_burns_l))
            if self._fuel_burns_l
            else (self._live_fuel_per_lap_l or 0.0)
        )
        max_fuel = f.max_fuel if f.max_fuel > 1.0 else self._last_valid_max_fuel_l
        full_tank_laps = (max_fuel / fuel_per_lap) if (max_fuel > 1.0 and fuel_per_lap > 0.2) else 0.0

        eff_laps_rem = laps_rem if laps_rem is not None else 8.0
        extra_stops = 0
        if full_tank_laps > 1.5 and eff_laps_rem > full_tank_laps:
            extra_stops = max(0, int(math.ceil(eff_laps_rem / full_tank_laps)) - 1)
        mandatory_rem = max(0, self.config.mandatory_pit_stops - self._pit_stops_completed - 1)
        stops_after_this = max(extra_stops, mandatory_rem)

        target_stint_laps = max(1.0, eff_laps_rem / (stops_after_this + 1))
        track_len_km = (
            self._est_track_length_m
            if self._est_track_length_m > 300.0
            else (f.track_length_m if f.track_length_m > 300.0 else 5000.0)
        ) / 1000.0
        target_stint_km = target_stint_laps * track_len_km
        pit_loss_s = float(self.config.pit_stop_loss_s or 30.0)

        car_txt = f"{f.car_class} {f.car_model}".lower()
        high_wear_car = any(tok in car_txt for tok in ("formula", "f1", "super formula", "lmp", "hypercar", "gr.1", "gr1", "proto"))

        compounds: tuple[Literal["soft", "medium", "hard"], ...] = ("soft", "medium", "hard")

        # Case A: We already measured a real dry stint earlier in THIS race!
        if self._last_dry_stint_compound in ("soft", "medium", "hard") and self._last_dry_stint_laps >= 3:
            prev_idx = compounds.index(self._last_dry_stint_compound)  # type: ignore[arg-type]
            prev_laps = float(self._last_dry_stint_laps)
            had_heavy_wear = self._last_dry_stint_deg_status == "cliff" or self._last_dry_stint_deg_rate >= 0.35

            if had_heavy_wear:
                if target_stint_laps >= prev_laps * 0.85 and (pit_loss_s >= 28.0 or stops_after_this == 0):
                    rec_idx = min(2, prev_idx + 1)
                else:
                    rec_idx = prev_idx
            else:
                if target_stint_laps <= max(4.0, prev_laps * 0.60) and target_stint_km <= 32.0:
                    rec_idx = max(0, prev_idx - 1)
                elif target_stint_laps > prev_laps * 1.65 and target_stint_km >= 65.0 and pit_loss_s >= 32.0:
                    rec_idx = min(2, prev_idx + 1)
                else:
                    rec_idx = prev_idx

            rec = compounds[rec_idx]
            allowed_all = self.config.allowed_tyre_compounds or list(ALL_TYRE_COMPOUNDS)
            allowed_dry = [c for c in ("soft", "medium", "hard") if c in allowed_all]
            adjusted_from: Optional[str] = None
            if allowed_dry and rec not in allowed_dry:
                adjusted_from = rec
                rec = next((c for c in _DRY_FALLBACK_ORDER[rec] if c in allowed_dry), allowed_dry[0])
                rec_idx = compounds.index(rec)
            prev_lbl = {"soft": "Soft", "medium": "Medium", "hard": "Hard"}[self._last_dry_stint_compound]
            if is_de:
                if rec_idx > prev_idx:
                    reason = (
                        f"Vorheriger {prev_lbl}-Stint ({self._last_dry_stint_laps} R) baute ab; "
                        f"~{target_stint_km:.0f} km Rest-Stint bei {pit_loss_s:.0f} s Boxenverlust"
                    )
                elif rec_idx < prev_idx:
                    reason = f"Kurzer Rest-Stint (~{target_stint_laps:.0f} R / {target_stint_km:.0f} km) — genug Grip für weichere Mischung"
                else:
                    reason = f"Bewährt aus erstem {prev_lbl}-Stint ({self._last_dry_stint_laps} R) für ~{target_stint_laps:.0f} R Rest-Stint"
                if adjusted_from:
                    adj_lbl = {"soft": "Soft", "medium": "Medium", "hard": "Hard"}[adjusted_from]
                    reason = f"{reason} ({adj_lbl} gesperrt)"
            else:
                if rec_idx > prev_idx:
                    reason = (
                        f"Earlier {prev_lbl} stint ({self._last_dry_stint_laps} laps) degraded; "
                        f"~{target_stint_km:.0f} km stint with {pit_loss_s:.0f}s pit loss"
                    )
                elif rec_idx < prev_idx:
                    reason = f"Short final stint (~{target_stint_laps:.0f} laps / {target_stint_km:.0f} km) — softer sprint compound fits"
                else:
                    reason = f"Proven in earlier {prev_lbl} stint ({self._last_dry_stint_laps} laps) for ~{target_stint_laps:.0f}-lap stint"
                if adjusted_from:
                    adj_lbl = {"soft": "Soft", "medium": "Medium", "hard": "Hard"}[adjusted_from]
                    reason = f"{reason} ({adj_lbl} locked)"
            return rec, reason

        # Case B: Started in wet (no prior dry stint measured yet) -> distance, pit loss & car class
        durability_factor = 1.0
        if pit_loss_s >= 35.0:
            durability_factor *= 0.88
        if high_wear_car:
            durability_factor *= 0.88
        soft_max_km = 28.0 * durability_factor
        med_max_km = 68.0 * durability_factor

        if target_stint_km <= soft_max_km:
            rec = "soft"
        elif target_stint_km <= med_max_km:
            rec = "medium"
        else:
            rec = "hard"

        allowed_all = self.config.allowed_tyre_compounds or list(ALL_TYRE_COMPOUNDS)
        allowed_dry = [c for c in ("soft", "medium", "hard") if c in allowed_all]
        adjusted_from_b: Optional[str] = None
        if allowed_dry and rec not in allowed_dry:
            adjusted_from_b = rec
            rec = next((c for c in _DRY_FALLBACK_ORDER[rec] if c in allowed_dry), allowed_dry[0])

        if is_de:
            reason = f"~{target_stint_km:.0f} km Ziel-Stint ({target_stint_laps:.0f} R) bei {pit_loss_s:.0f} s Boxenverlust"
            if adjusted_from_b:
                adj_lbl = {"soft": "Soft", "medium": "Medium", "hard": "Hard"}[adjusted_from_b]
                reason = f"{reason} ({adj_lbl} gesperrt)"
        else:
            reason = f"~{target_stint_km:.0f} km target stint ({target_stint_laps:.0f} laps) with {pit_loss_s:.0f}s pit loss"
            if adjusted_from_b:
                adj_lbl = {"soft": "Soft", "medium": "Medium", "hard": "Hard"}[adjusted_from_b]
                reason = f"{reason} ({adj_lbl} locked)"
        return rec, reason

    def _compute_weather_and_crossover(self, f: TelemetryFrame, *, is_de: bool) -> dict:
        """
        Hybrid rain & tyre crossover detector supporting:
          1. Manual Pitwall override (critical for GT7 where UDP carries no rain sensor),
          2. Direct SimHub wetness/rain sensors (ACC, iRacing, LMU),
          3. Physics-based grip/wetness estimation using:
             - Corner-exit traction-zone slip & TC (55-165 km/h, throttle >= 50%, gear <= 4;
               high-speed straights never flush the buffer and gravel spikes > 25% are filtered),
             - Rolling tyre temperature (sustained < 66 C after Lap 1 = water-cooled tyres;
               rising > 76 C = drying track),
             - Uniform lap-time drop vs dry reference lap.
        """
        tyre_cat = self._resolve_active_tyre_category(f)
        slip_avg = (
            round(sum(self._accel_slip_samples) / len(self._accel_slip_samples), 1)
            if len(self._accel_slip_samples) >= 8
            else 0.0
        )
        tc_rate = (
            sum(self._tc_samples) / len(self._tc_samples)
            if len(self._tc_samples) >= 10
            else 0.0
        )

        instant_temps = [t for t in (f.tyre_temp_fl, f.tyre_temp_fr, f.tyre_temp_rl, f.tyre_temp_rr) if 15.0 < t < 160.0]
        instant_temp = (sum(instant_temps) / len(instant_temps)) if instant_temps else 0.0
        avg_temp = (
            (sum(self._tyre_temp_samples) / len(self._tyre_temp_samples))
            if len(self._tyre_temp_samples) >= 10
            else instant_temp
        )

        # Pace loss vs dry reference lap (percentage)
        pace_drop_pct = 0.0
        if self._dry_base_lap_s and self._dry_base_lap_s > 20.0 and self._lap_times_s:
            recent_lap = self._lap_times_s[-1]
            pace_drop_pct = max(0.0, ((recent_lap - self._dry_base_lap_s) / self._dry_base_lap_s) * 100.0)

        wetness_pct = 0.0
        rain_pct = float(f.rain_intensity_pct or 0.0)
        source: Literal["sim", "physics", "manual", "none"] = "none"

        if self.config.weather_override != "auto":
            source = "manual"
            wetness_map = {"dry": 0.0, "damp": 32.0, "wet": 55.0, "heavy_rain": 85.0}
            wetness_pct = wetness_map[self.config.weather_override]
            rain_pct = max(rain_pct, wetness_pct)
        elif f.track_wetness_pct is not None or f.rain_intensity_pct is not None:
            source = "sim"
            wetness_pct = max(float(f.track_wetness_pct or 0.0), float(f.rain_intensity_pct or 0.0) * 0.8)
        else:
            # Physics-based grip/wetness estimation (AWD-safe corner-exit traction + tyre temp + pace)
            # On GT3/TC cars, TC cuts wheelspin so tc_rate rises strongly even when raw slip stays moderate!
            slip_onset = 3.5 if tc_rate >= 0.18 else 4.5
            slip_score = min(38.0, (slip_avg - 2.8) * 4.5) if slip_avg >= slip_onset else 0.0
            tc_score = min(30.0, tc_rate * 48.0) if tc_rate >= 0.18 else 0.0
            pace_score = min(30.0, pace_drop_pct * 2.8) if pace_drop_pct >= 3.5 else 0.0

            # Water-cooled tyre temperature is the strongest continuous wet-track indicator on straights:
            # 1) Absolute cold-water band (<= 68 C after warmup), AND
            # 2) Relative drop >= 4.5 C below this car's own dry operating baseline (e.g. Spa 82 C -> 73 C!).
            temp_score = 0.0
            past_warmup = f.current_lap >= 2 or f.completed_laps >= 1 or len(self._tyre_temp_samples) >= 40
            temp_drop_c = (
                (self._dry_tyre_temp_c - avg_temp)
                if (self._dry_tyre_temp_c is not None and avg_temp > 15.0)
                else 0.0
            )
            if 15.0 < avg_temp <= 68.0:
                if past_warmup and (avg_temp <= 63.0 or slip_avg >= 2.5 or tc_rate >= 0.12 or pace_drop_pct >= 3.0):
                    temp_score = min(32.0, (68.0 - avg_temp) * 3.5)
                elif slip_avg >= 4.5 or tc_rate >= 0.25 or pace_drop_pct >= 3.5:
                    temp_score = min(24.0, (67.0 - avg_temp) * 2.5)
            if temp_drop_c >= 4.5 and (slip_avg >= 2.2 or tc_rate >= 0.14 or temp_drop_c >= 7.0):
                rel_temp_score = min(30.0, (temp_drop_c - 3.5) * 4.5)
                temp_score = max(temp_score, rel_temp_score)

            phys_score = slip_score + tc_score + temp_score + pace_score

            # Warm tyres (>= 76 C) indicate drying / dry asphalt — damp stray slip noise ONLY if tyres are NOT actively cooling in rain
            if avg_temp >= 76.0 and pace_drop_pct < 3.5 and temp_drop_c < 4.5 and tc_rate < 0.35:
                phys_score *= 0.65

            # Never claim Heavy Rain (Full Wets >= 68%) from physics unless multiple severe wet indicators agree!
            has_heavy_rain_proof = (
                slip_avg >= 10.5
                and tc_rate >= 0.45
                and (avg_temp == 0.0 or avg_temp < 62.0)
            ) or (slip_avg >= 9.0 and pace_drop_pct >= 8.0 and (avg_temp == 0.0 or avg_temp < 63.0))
            if not has_heavy_rain_proof:
                phys_score = min(phys_score, 60.0)

            if phys_score >= 18.0:
                source = "physics"
                wetness_pct = min(92.0, round(phys_score, 1))

        if wetness_pct >= 68.0:
            cond: Literal["dry", "damp", "wet", "heavy_rain"] = "heavy_rain"
        elif wetness_pct >= 36.0:
            cond = "wet"
        elif wetness_pct >= 18.0:
            cond = "damp"
        else:
            cond = "dry"

        # Determine tyre crossover recommendation (respecting unknown GT7 compound!)
        x_status: Literal["optimal", "stay_slicks", "switch_to_inters", "switch_to_wets", "switch_to_slicks"] = "optimal"
        if tyre_cat == "unknown":
            if wetness_pct >= 68.0:
                x_status = "switch_to_wets"
            elif wetness_pct >= 28.0:
                x_status = "switch_to_inters"
            elif (
                self._last_crossover_announced in ("switch_to_inters", "switch_to_wets")
                and wetness_pct <= 14.0
                and (avg_temp == 0.0 or avg_temp >= 74.0)
            ):
                x_status = "switch_to_slicks"
            else:
                x_status = "optimal"
        elif tyre_cat == "slick":
            if wetness_pct >= 68.0 or (wetness_pct >= 52.0 and pace_drop_pct >= 10.5):
                x_status = "switch_to_wets"
            elif wetness_pct >= 28.0 or (wetness_pct >= 20.0 and pace_drop_pct >= 4.5):
                x_status = "switch_to_inters"
            elif wetness_pct >= 14.0:
                x_status = "stay_slicks"
            else:
                x_status = "optimal"
        elif tyre_cat == "inter":
            if wetness_pct >= 70.0 or (wetness_pct >= 58.0 and pace_drop_pct >= 9.0):
                x_status = "switch_to_wets"
            elif wetness_pct <= 14.0 and (avg_temp == 0.0 or avg_temp >= 74.0 or source in ("sim", "manual")):
                x_status = "switch_to_slicks"
            elif wetness_pct <= 22.0 and avg_temp >= 90.0:
                x_status = "switch_to_slicks"
            else:
                x_status = "optimal"
        else:  # wet
            if wetness_pct <= 16.0 and (avg_temp == 0.0 or avg_temp >= 74.0 or source in ("sim", "manual")):
                x_status = "switch_to_slicks"
            elif wetness_pct <= 45.0 and (avg_temp >= 82.0 or source in ("sim", "manual")):
                x_status = "switch_to_inters"
            else:
                x_status = "optimal"

        rec_dry_compound: Literal["", "hard", "medium", "soft"] = ""
        rec_dry_reason = ""
        if x_status == "switch_to_slicks":
            rec_dry_compound, rec_dry_reason = self._recommend_dry_compound(f, is_de=is_de)

        rec_dry_lbl = {"hard": "Hard (RH)", "medium": "Medium (RM)", "soft": "Soft (RS)"}.get(rec_dry_compound, "Slicks")
        rec_dry_tail = f" ({rec_dry_reason})" if rec_dry_reason else ""

        if tyre_cat == "unknown":
            if is_de:
                rec_map = {
                    "optimal": "Streckenbedingungen stabil — Reifentyp bei Bedarf unten unter „Montierter Reifentyp“ festlegen.",
                    "stay_slicks": f"Leicht feucht (~{wetness_pct:.0f} %) — Bedingungen beobachten.",
                    "switch_to_inters": f"Strecke nass (~{wetness_pct:.0f} %) — momentan sind Intermediates die richtigen Reifen.",
                    "switch_to_wets": f"Starkregen (~{wetness_pct:.0f} %) — momentan sind Full Wets die richtigen Reifen.",
                    "switch_to_slicks": f"Strecke trocknet ab — Empfehlung: {rec_dry_lbl}{rec_dry_tail}.",
                }
            else:
                rec_map = {
                    "optimal": "Track conditions stable — optionally set your mounted tyre below for exact crossover calls.",
                    "stay_slicks": f"Slightly damp (~{wetness_pct:.0f}%) — monitor conditions.",
                    "switch_to_inters": f"Track is wet (~{wetness_pct:.0f}%) — Intermediates are currently the right tyre.",
                    "switch_to_wets": f"Heavy rain (~{wetness_pct:.0f}%) — Full Wets are currently the right tyre.",
                    "switch_to_slicks": f"Track is drying — recommend {rec_dry_lbl}{rec_dry_tail}.",
                }
        elif is_de:
            rec_map = {
                "optimal": "Reifenwahl passt zu den Streckenbedingungen.",
                "stay_slicks": f"Leicht feucht (~{wetness_pct:.0f} %) — Slicks noch schneller, Crossover beobachten.",
                "switch_to_inters": f"Crossover erreicht (~{wetness_pct:.0f} % Nässe) — diese Runde rein auf Intermediates!",
                "switch_to_wets": f"Starkregen-Crossover (~{wetness_pct:.0f} % Nässe) — Full Wets empfohlen!",
                "switch_to_slicks": f"Crossover auf Trockenreifen — Empfehlung: {rec_dry_lbl}{rec_dry_tail}!",
            }
        else:
            rec_map = {
                "optimal": "Tyre choice matches current track conditions.",
                "stay_slicks": f"Slightly damp (~{wetness_pct:.0f}%) — slicks still faster, monitor crossover.",
                "switch_to_inters": f"Crossover reached (~{wetness_pct:.0f}% wetness) — box this lap for Intermediates!",
                "switch_to_wets": f"Heavy-rain crossover (~{wetness_pct:.0f}% wetness) — switch to Full Wets!",
                "switch_to_slicks": f"Crossover to slicks — recommend {rec_dry_lbl}{rec_dry_tail}!",
            }

        return {
            "weather_condition": cond,
            "track_wetness_pct": round(wetness_pct, 1),
            "rain_intensity_pct": round(rain_pct, 1),
            "wetness_source": source,
            "accel_slip_avg_pct": slip_avg,
            "active_tyre_category": tyre_cat,
            "crossover_status": x_status,
            "crossover_recommendation": rec_map[x_status],
            "recommended_dry_compound": rec_dry_compound,
            "recommended_dry_compound_reason": rec_dry_reason,
        }

    def get_state(self, lang: Optional[str] = None) -> RaceStrategyState:
        is_de = settings.get_language(lang) == "de"
        now = time.monotonic()
        connected = self._is_demo or (self._last_frame_mono > 0 and (now - self._last_frame_mono) < 4.0)
        # Keep displaying the last known live race state for up to 15 minutes during Pause/Menu
        # so the driver can calmly inspect fuel, tyres, gaps & Plan A/B/C while paused!
        has_recent_frame = self._is_demo or (
            self._last_frame is not None and self._last_frame_mono > 0 and (now - self._last_frame_mono) < 900.0
        )
        f = self._last_frame if has_recent_frame else None
        active_mode: Literal["practice", "race"] = "race" if self.is_race_mode_active() else "practice"

        race_finished_ago_s = (
            round(max(0.0, now - self._race_finished_mono), 1)
            if (self._race_finish_announced and self._race_finished_mono > 0.0)
            else None
        )

        if f is None:
            eff_compound_key, assumed_on_pit = self._resolve_effective_compound_key()
            standby_tyre_cat: Literal["slick", "inter", "wet", "unknown"] = (
                "slick"
                if eff_compound_key in ("hard", "medium", "soft", "slick")
                else ("inter" if eff_compound_key == "inter" else ("wet" if eff_compound_key == "wet" else "unknown"))
            )
            standby_laps_rem: Optional[float] = None
            standby_dist_source = "auto"
            if self.config.distance_override_mode == "laps" and self.config.distance_override_value > 0:
                standby_laps_rem = float(self.config.distance_override_value)
                standby_dist_source = "manual_laps"
            elif self.config.distance_override_mode == "time_min" and self.config.distance_override_value > 0:
                est_lap_s = (
                    max(60.0, min(195.0, (self.config.preflight_track_length_m / 2900.0) * 60.0))
                    if self.config.preflight_track_length_m > 300.0
                    else 120.0
                )
                standby_laps_rem = float(math.ceil((self.config.distance_override_value * 60.0) / est_lap_s))
                standby_dist_source = "manual_time"
            standby_mandatory_rem = max(0, self.config.mandatory_pit_stops - self._pit_stops_completed)
            return RaceStrategyState(
                active_mode=active_mode,
                config=self.config,
                simhub_connected=False,
                is_simulated_demo=False,
                game=self.config.preflight_game or "",
                track_name=self.config.preflight_track_name or "",
                laps_remaining_in_race=standby_laps_rem,
                distance_source=standby_dist_source,
                mandatory_stops_remaining=standby_mandatory_rem,
                tyre_compound=_TYRE_COMPOUND_LABELS.get(eff_compound_key, ""),
                active_tyre_category=standby_tyre_cat,
                effective_tyre_compound=eff_compound_key,
                tyre_compound_assumed_on_pit=assumed_on_pit,
                tyre_set_by_ai_sanity=self._tyre_set_by_ai_sanity,
                pit_recommendation="Warte auf Telemetriedaten..." if is_de else "Waiting for telemetry data...",
                tyre_recommendation="Reifendaten werden gesammelt..." if is_de else "Collecting tyre data...",
                race_finished=self._race_finish_announced,
                race_finished_ago_s=race_finished_ago_s,
                recent_alerts=list(self._recent_alerts),
                pit_confirmed=self._pit_confirmed,
                pit_confirm_checklist=self._pit_confirm_checklist,
                latest_tactical_plan=self._latest_tactical_plan,
                last_tactical_trigger=self._last_tactical_trigger,
                last_tactical_updated_at=self._last_tactical_updated_at,
                selected_plan_code=self._selected_plan_code,
                selected_plan_title=self._selected_plan_title,
                tactical_sanity_checking=self._tactical_sanity_checking,
            )

        # Effective fuel level (resilient against transient fuel=0 during GT7 pause!)
        effective_fuel = f.fuel if f.fuel > 0.05 else self._last_valid_fuel_l
        effective_max_fuel = f.max_fuel if f.max_fuel > 1.0 else self._last_valid_max_fuel_l

        # Average lap time & fuel burn per lap (never fabricate a 3.0 L/lap guess!)
        avg_lap_s = (
            sum(self._lap_times_s) / len(self._lap_times_s)
            if self._lap_times_s
            else (f.last_lap_time_s if f.last_lap_time_s > 20.0 else (f.best_lap_time_s if f.best_lap_time_s > 20.0 else 120.0))
        )
        fuel_burn_source = "measuring"
        if self._fuel_burns_l:
            fuel_per_lap = sum(self._fuel_burns_l) / len(self._fuel_burns_l)
            fuel_burn_source = "laps"
        elif self._live_fuel_per_lap_l is not None and self._live_fuel_per_lap_l > 0.2:
            fuel_per_lap = self._live_fuel_per_lap_l
            fuel_burn_source = "live_est"
        elif f.sim_est_fuel_laps and f.sim_est_fuel_laps > 0.1 and effective_fuel > 0.05:
            fuel_per_lap = effective_fuel / f.sim_est_fuel_laps
            fuel_burn_source = "sim"
        else:
            fuel_per_lap = 0.0

        fuel_laps_rem = (effective_fuel / fuel_per_lap) if (fuel_per_lap > 0.05 and effective_fuel > 0.05) else 0.0

        # Determine remaining race laps: in real races, live game truth (simhub_time / simhub_laps)
        # ALWAYS takes precedence so a forgotten Preflight override never corrupts a lap race;
        # manual time/laps cleanly act as fallback when the game omits race length (e.g. GT7 timed races).
        laps_rem_race: Optional[float] = None
        dist_source = "unknown"
        if not self._is_demo and f.session_time_left_s > 1.0:
            laps_rem_race = math.ceil(f.session_time_left_s / max(avg_lap_s, 30.0))
            dist_source = "simhub_time"
        elif not self._is_demo and f.remaining_laps > 0:
            laps_rem_race = float(f.remaining_laps)
            dist_source = "simhub_laps"
        elif self.config.distance_override_mode == "time_min" and self.config.distance_override_value > 0:
            elapsed = max(0.0, now - self._manual_start_mono)
            rem_s = max(0.0, self.config.distance_override_value * 60.0 - elapsed)
            laps_rem_race = math.ceil(rem_s / max(avg_lap_s, 30.0))
            dist_source = "manual_time"
        elif self.config.distance_override_mode == "laps" and self.config.distance_override_value > 0:
            done = max(0, f.current_lap - self._manual_start_lap)
            laps_rem_race = max(0.0, self.config.distance_override_value - done)
            dist_source = "manual_laps"
        elif f.session_time_left_s > 1.0:
            laps_rem_race = math.ceil(f.session_time_left_s / max(avg_lap_s, 30.0))
            dist_source = "simhub_time"
        elif f.remaining_laps > 0:
            laps_rem_race = float(f.remaining_laps)
            dist_source = "simhub_laps"

        # Compute live intra-lap progress (0..1) even on GT7 without TrackPositionPercent
        if 0.005 < f.track_pos_pct < 0.999:
            lap_progress = float(f.track_pos_pct)
        elif self._est_track_length_m > 300.0 and self._lap_dist_m > 0.0:
            lap_progress = min(0.99, self._lap_dist_m / self._est_track_length_m)
        else:
            lap_progress = 0.0

        is_final_lap = bool(f.flag_white or (laps_rem_race is not None and laps_rem_race <= 1.05))

        # Taper safety reserve on final 1-2 laps so we NEVER demand a bogus +1.0 full extra lap on the last lap!
        safety = self.config.safety_margin_laps
        if laps_rem_race is not None:
            if laps_rem_race <= 1.05:
                eff_safety = min(safety, 0.08)
            elif laps_rem_race <= 2.05:
                eff_safety = min(safety, 0.35)
            else:
                eff_safety = safety
        else:
            eff_safety = safety

        refuel_req = 0.0
        fuel_pit_stops = 0
        mandatory_stops_rem = max(0, self.config.mandatory_pit_stops - self._pit_stops_completed)
        pit_stops = mandatory_stops_rem
        pit_window_left: Optional[float] = None
        fuel_save_possible = False
        fuel_save_deficit = 0.0
        fuel_target_per_lap: Optional[float] = None
        fuel_save_per_lap = 0.0
        fuel_save_pct = 0.0
        fuel_save_target_stops: Optional[int] = None
        fuel_save_net_gain_s = 0.0
        _, fuel_save_model_source, fuel_save_sec_per_pct, fuel_save_samples_count = self._estimate_fuel_save_cost_per_lap(5.0)
        fuel_status: Literal["ok", "fuel_save", "pit_soon", "box_now", "unknown"] = "unknown"
        pit_rec = "Spritdaten werden erfasst..." if is_de else "Measuring fuel consumption..."

        if effective_fuel > 0.05 and fuel_per_lap > 0.05:
            if is_final_lap:
                # FINAL LAP RULE: Never call "BOX DIESE RUNDE!" — either finish clean or coast to the line!
                pit_stops = 0
                pit_window_left = None
                refuel_req = 0.0
                rem_lap_fraction = max(0.05, 1.0 - lap_progress)
                if fuel_laps_rem >= rem_lap_fraction + 0.05:
                    fuel_status = "ok"
                    pit_rec = (
                        f"LETZTE RUNDE — Sprit reicht bis ins Ziel ({fuel_laps_rem:.1f} R im Tank). Kein Boxenstopp!"
                        if is_de
                        else f"FINAL LAP — Fuel good to the flag ({fuel_laps_rem:.1f} laps on board). No pit stop!"
                    )
                else:
                    fuel_status = "fuel_save"
                    fuel_save_possible = True
                    fuel_target_per_lap = round(max(0.5, effective_fuel / max(rem_lap_fraction, 0.15)), 2)
                    pit_rec = (
                        f"LETZTE RUNDE — Sprit extrem knapp ({fuel_laps_rem:.2f} R)! Maximal Lift & Coast bis zur Ziellinie — NICHT mehr boxen!"
                        if is_de
                        else f"FINAL LAP — Fuel critically low ({fuel_laps_rem:.2f} laps)! Max lift & coast to the line — DO NOT pit!"
                    )
            elif laps_rem_race is not None:
                # Account for intra-lap progress so mid-lap fuel targets stay physically constant across the lap!
                rem_laps_exact = max(0.2, laps_rem_race - lap_progress)
                needed_l = (rem_laps_exact + eff_safety) * fuel_per_lap
                deficit_raw = max(0.0, needed_l - effective_fuel)
                refuel_req = round(deficit_raw, 1)
                if refuel_req <= 0.2:
                    fuel_pit_stops = 0
                    pit_stops = mandatory_stops_rem
                    if mandatory_stops_rem > 0:
                        pit_window_left = round(max(0.0, laps_rem_race - 1.0), 1)
                        if laps_rem_race <= 2.1:
                            fuel_status = "box_now"
                            pit_rec = (
                                f"VORLETZTE RUNDE — PFLICHTSTOPP ({mandatory_stops_rem}×) JETZT ERLEDIGEN!"
                                if is_de
                                else f"PENULTIMATE LAP — SERVE MANDATORY STOP ({mandatory_stops_rem}×) NOW!"
                            )
                        elif laps_rem_race <= 4.0:
                            fuel_status = "pit_soon"
                            pit_rec = (
                                f"Sprit reicht, aber noch {mandatory_stops_rem} Pflichtstopp offen (~{laps_rem_race:.0f} R Rest — vor letzter Runde stoppen)!"
                                if is_de
                                else f"Fuel good, but {mandatory_stops_rem} mandatory stop left (~{laps_rem_race:.0f} laps left — box before final lap)!"
                            )
                        else:
                            fuel_status = "ok"
                            pit_rec = (
                                f"Sprit reicht bis Ziel, aber noch {mandatory_stops_rem} Pflichtstopp offen (Stopp flexibel planbar)."
                                if is_de
                                else f"Fuel good to finish, but {mandatory_stops_rem} mandatory stop still required (flexible window)."
                            )
                    else:
                        fuel_status = "ok"
                        pit_rec = (
                            f"Sprit reicht bis ins Ziel ({fuel_laps_rem:.1f} Runden im Tank, ~{laps_rem_race:.0f} Runden Rest)."
                            if is_de
                            else f"Fuel good to the finish ({fuel_laps_rem:.1f} laps on board, ~{laps_rem_race:.0f} laps left)."
                        )
                else:
                    tank_cap = effective_max_fuel if effective_max_fuel > 10.0 else 100.0
                    usable_tank = max(tank_cap * 0.96, 20.0)
                    fuel_pit_stops = max(1, math.ceil(refuel_req / usable_tank))
                    full_push_stops = max(fuel_pit_stops, mandatory_stops_rem)

                    # Full-Race N -> N-1 Stop Optimization (works as early as Lap 2, even with 1 or 2 stops ahead!):
                    # Weighs total Lift&Coast / Fuel-Map pace loss over remaining laps against pit_stop_loss_s.
                    target_stops = full_push_stops - 1
                    pit_loss_s = max(10.0, self.config.pit_stop_loss_s)
                    if target_stops >= mandatory_stops_rem and laps_rem_race >= 1.05:
                        max_fuel_for_target_stops = effective_fuel + target_stops * usable_tank
                        tight_laps = max(0.5, rem_laps_exact + 0.12)
                        target_burn = max_fuel_for_target_stops / tight_laps
                        save_per_lap = max(0.0, fuel_per_lap - target_burn)
                        save_pct = (save_per_lap / fuel_per_lap) * 100.0
                        cost_per_lap_s, fuel_save_model_source, fuel_save_sec_per_pct, fuel_save_samples_count = (
                            self._estimate_fuel_save_cost_per_lap(save_pct)
                        )
                        total_save_cost_s = cost_per_lap_s * rem_laps_exact
                        net_gain_s = pit_loss_s - total_save_cost_s

                        feasible_now = (target_stops > 0) or (fuel_laps_rem > 1.1)
                        if feasible_now and 0.1 < save_pct <= 18.0 and net_gain_s >= 3.0:
                            fuel_save_possible = True
                            fuel_save_deficit = round(max(0.0, tight_laps * fuel_per_lap - max_fuel_for_target_stops), 1)
                            fuel_target_per_lap = round(target_burn, 2)
                            fuel_save_per_lap = round(save_per_lap, 2)
                            fuel_save_pct = round(save_pct, 1)
                            fuel_save_target_stops = target_stops
                            fuel_save_net_gain_s = round(net_gain_s, 1)

                    if fuel_save_possible and fuel_save_target_stops == 0:
                        pit_stops = 0
                        pit_window_left = None
                        fuel_status = "fuel_save"
                        pit_rec = (
                            f"SPRIT SPAREN statt Extra-Stopp (+{fuel_save_net_gain_s:.0f}s netto)! Ziel: {fuel_target_per_lap:.1f} L/R (−{fuel_save_per_lap:.1f} L / −{fuel_save_pct:.0f}%)."
                            if is_de
                            else f"SAVE FUEL to skip extra stop (+{fuel_save_net_gain_s:.0f}s net)! Target: {fuel_target_per_lap:.1f} L/lap (−{fuel_save_per_lap:.1f} L / −{fuel_save_pct:.0f}%)."
                        )
                    else:
                        pit_stops = fuel_save_target_stops if (fuel_save_possible and fuel_save_target_stops is not None) else full_push_stops
                        pit_window_left = round(max(0.0, fuel_laps_rem - eff_safety), 1)
                        mand_note = (
                            (f" (deckt {mandatory_stops_rem} Pflichtstopp)" if is_de else f" (covers {mandatory_stops_rem} mandatory stop)")
                            if mandatory_stops_rem > 0
                            else ""
                        )

                        if fuel_laps_rem <= eff_safety + 0.4:
                            fuel_status = "box_now"
                            pit_rec = (
                                f"BOX DIESE RUNDE! +{refuel_req:.1f} L nachtanken{mand_note}."
                                if is_de
                                else f"BOX THIS LAP! Add +{refuel_req:.1f} L{mand_note}."
                            )
                        elif fuel_save_possible and fuel_save_target_stops is not None:
                            fuel_status = "fuel_save"
                            pit_rec = (
                                f"FRÜH SPRIT SPAREN: Mit {fuel_target_per_lap:.1f} L/R (−{fuel_save_pct:.0f}%) reichen {fuel_save_target_stops} statt {full_push_stops} Stopps (+{fuel_save_net_gain_s:.0f}s netto vs. {pit_loss_s:.0f}s Stopp)!"
                                if is_de
                                else f"EARLY FUEL SAVE: At {fuel_target_per_lap:.1f} L/lap (−{fuel_save_pct:.0f}%) you do {fuel_save_target_stops} vs {full_push_stops} stops (+{fuel_save_net_gain_s:.0f}s net vs {pit_loss_s:.0f}s stop)!"
                            )
                        elif fuel_laps_rem <= eff_safety + 3.2:
                            fuel_status = "pit_soon"
                            pit_rec = (
                                f"Boxenstopp in ~{max(1, int(round(pit_window_left)))} Runden einplanen (+{refuel_req:.1f} L{mand_note})."
                                if is_de
                                else f"Plan pit stop in ~{max(1, int(round(pit_window_left)))} laps (+{refuel_req:.1f} L{mand_note})."
                            )
                        else:
                            fuel_status = "ok"
                            pit_rec = (
                                f"{pit_stops} Stopp(s) nötig (+{refuel_req:.1f} L{mand_note}), Tank reicht noch ~{fuel_laps_rem:.1f} Runden."
                                if is_de
                                else f"{pit_stops} stop(s) required (+{refuel_req:.1f} L{mand_note}), ~{fuel_laps_rem:.1f} laps of fuel left."
                            )
            else:
                # Race length unknown (e.g. practice/open GT7): warn purely by tank range + mandatory stops
                pit_window_left = round(max(0.0, fuel_laps_rem - eff_safety), 1)
                mand_suffix = (
                    (f" • {mandatory_stops_rem} Pflichtstopp offen" if is_de else f" • {mandatory_stops_rem} mandatory stop left")
                    if mandatory_stops_rem > 0
                    else ""
                )
                if fuel_laps_rem <= eff_safety + 0.4:
                    fuel_status = "box_now"
                    pit_rec = (
                        f"Tank fast leer ({fuel_laps_rem:.1f} Runden) — BOX DIESE RUNDE!"
                        if is_de
                        else f"Tank nearly empty ({fuel_laps_rem:.1f} laps) — BOX THIS LAP!"
                    )
                elif fuel_laps_rem <= eff_safety + 3.0:
                    fuel_status = "pit_soon"
                    pit_rec = (
                        f"Noch ~{fuel_laps_rem:.1f} Runden Sprit im Tank{mand_suffix}."
                        if is_de
                        else f"~{fuel_laps_rem:.1f} laps of fuel remaining{mand_suffix}."
                    )
                else:
                    fuel_status = "ok"
                    pit_rec = (
                        f"Aktuelle Reichweite: ~{fuel_laps_rem:.1f} Runden ({fuel_per_lap:.2f} L/Runde){mand_suffix}."
                        if is_de
                        else f"Current range: ~{fuel_laps_rem:.1f} laps ({fuel_per_lap:.2f} L/lap){mand_suffix}."
                    )
        elif effective_fuel > 0.05:
            mand_suffix = (
                (f" ({mandatory_stops_rem} Pflichtstopp offen)" if is_de else f" ({mandatory_stops_rem} mandatory stop left)")
                if mandatory_stops_rem > 0
                else ""
            )
            pit_rec = (
                f"Tank: {effective_fuel:.1f} L — ermittle Spritverbrauch (ca. 1 km oder 1 Runde fahren)...{mand_suffix}"
                if is_de
                else f"Fuel: {effective_fuel:.1f} L — measuring burn rate (drive ~1 km or 1 lap)...{mand_suffix}"
            )

        # Live Intra-Lap Fuel-Save Corridor Projection (wait until >= 48% of lap so fast/slow sectors balance out!)
        live_proj_burn: Optional[float] = None
        corridor_status: Literal["inactive", "on_target", "over", "under"] = "inactive"
        corridor_delta_l = 0.0
        if (
            fuel_save_possible
            and fuel_target_per_lap
            and fuel_target_per_lap > 0.1
            and lap_progress >= 0.48
            and self._lap_start_fuel_l > effective_fuel + 0.05
        ):
            proj = (self._lap_start_fuel_l - effective_fuel) / lap_progress
            if 0.2 < proj < 85.0:
                live_proj_burn = round(proj, 2)
                corridor_delta_l = round(proj - fuel_target_per_lap, 2)
                over_tol = max(0.60, fuel_target_per_lap * 0.07)
                under_tol = max(0.90, fuel_target_per_lap * 0.10)
                if corridor_delta_l > over_tol:
                    corridor_status = "over"
                elif corridor_delta_l < -under_tol:
                    corridor_status = "under"
                else:
                    corridor_status = "on_target"

        # Active flags
        active_flags: list[str] = []
        if f.flag_fcy:
            active_flags.append("FCY")
        if f.flag_yellow:
            active_flags.append("YELLOW")
        if f.flag_blue or f.faster_car_behind:
            active_flags.append("BLUE")
        if f.flag_white:
            active_flags.append("WHITE")
        if f.flag_black:
            active_flags.append("BLACK")
        if f.flag_checkered:
            active_flags.append("CHECKERED")
        if not active_flags and f.flag_green:
            active_flags.append("GREEN")

        # 4-wheel Tyre & Pressure Strategy
        target_psi = self.config.target_tyre_psi
        wear_thresh = self.config.tyre_change_wear_threshold_pct
        wheel_defs = [
            ("FL", f.tyre_temp_fl, f.tyre_press_fl, f.tyre_wear_fl),
            ("FR", f.tyre_temp_fr, f.tyre_press_fr, f.tyre_wear_fr),
            ("RL", f.tyre_temp_rl, f.tyre_press_rl, f.tyre_wear_rl),
            ("RR", f.tyre_temp_rr, f.tyre_press_rr, f.tyre_wear_rr),
        ]
        tyre_wear_available = any(wear > 0.1 for _, _, _, wear in wheel_defs)
        tyre_pressure_available = any(psi > 5.0 for _, _, psi, _ in wheel_defs)
        wheels: list[WheelStrategy] = []
        press_adj: list[str] = []
        need_tyre_change = False
        tyre_reasons: list[str] = []

        for pos, temp, psi, wear in wheel_defs:
            p_delta = round(psi - target_psi, 2) if psi > 5.0 else 0.0
            status: Literal["ok", "warm", "hot", "cold", "worn"] = "ok"
            if tyre_wear_available and 0.1 < wear <= wear_thresh:
                status = "worn"
                need_tyre_change = True
                tyre_reasons.append(f"{pos} {'Verschleiß' if is_de else 'wear'} ({wear:.0f}%)")
            elif temp >= 98.0:
                status = "hot"
                need_tyre_change = True
                tyre_reasons.append(f"{pos} {'überhitzt' if is_de else 'overheating'} ({temp:.0f}°C)")
            elif temp >= 92.0:
                status = "warm"
            elif 1.0 < temp < 65.0:
                status = "cold"

            if psi > 5.0 and abs(p_delta) >= 0.35:
                corr = -p_delta
                press_adj.append(f"{pos}: {corr:+.1f} PSI")

            wheels.append(
                WheelStrategy(
                    position=pos,
                    temp_c=round(temp, 1),
                    pressure_psi=round(psi, 2),
                    pressure_delta_psi=p_delta,
                    wear_pct=round(wear, 1),
                    status=status,
                )
            )

        weather_info = self._compute_weather_and_crossover(f, is_de=is_de)
        eff_compound_key, assumed_on_pit = self._resolve_effective_compound_key()
        display_tyre_compound = f.tyre_compound or _TYRE_COMPOUND_LABELS.get(eff_compound_key, "")
        is_wet_conditions = weather_info["weather_condition"] != "dry"

        stint_laps, stint_base_lap_s, tyre_deg_delta_s, tyre_deg_rate, tyre_deg_status = (
            self._compute_pace_degradation()
        )
        if self.config.mandatory_tyre_change and mandatory_stops_rem > 0:
            need_tyre_change = True
            tyre_reasons.insert(0, "Pflicht-Reifenwechsel" if is_de else "Mandatory tyre change")
        if tyre_deg_status == "cliff":
            need_tyre_change = True
            tyre_reasons.append(
                f"Pace-Einbruch +{tyre_deg_delta_s:.1f}s/R"
                if is_de
                else f"Pace cliff +{tyre_deg_delta_s:.1f}s/lap"
            )

        if not tyre_wear_available:
            if need_tyre_change:
                tyre_rec = (
                    f"Reifenwechsel EMPFOHLEN ({', '.join(tyre_reasons[:2])} — Verschleiß via Rundenzeiten geschätzt)."
                    if is_de
                    else f"Tyre change RECOMMENDED ({', '.join(tyre_reasons[:2])} — wear estimated via lap times)."
                )
            elif tyre_deg_status == "improving":
                if is_wet_conditions:
                    tyre_rec = (
                        f"Strecke trocknet ab / Grip steigt ({tyre_deg_rate:.2f}s/R schneller) — Verschleiß via Rundenzeit pausiert."
                        if is_de
                        else f"Track drying / grip improving ({tyre_deg_rate:.2f}s/lap quicker) — lap-time wear estimate paused."
                    )
                else:
                    tyre_rec = (
                        f"Pace wird schneller ({tyre_deg_rate:.2f}s/R Trend) — Reifen aktuell ohne erkennbaren Abbau."
                        if is_de
                        else f"Pace improving ({tyre_deg_rate:.2f}s/lap trend) — no tyre degradation visible yet."
                    )
            elif tyre_deg_status == "gradual":
                tyre_rec = (
                    f"Reifen bauen spürbar ab (+{tyre_deg_delta_s:.2f}s/R seit Stint-Basis • ~{tyre_deg_rate:.2f}s/R Verlust)."
                    if is_de
                    else f"Tyres degrading noticeably (+{tyre_deg_delta_s:.2f}s/lap vs stint baseline • ~{tyre_deg_rate:.2f}s/lap drop)."
                )
            elif stint_laps >= 3:
                tyre_rec = (
                    f"Pace stabil (Stint-Runde {stint_laps}, +{tyre_deg_delta_s:.2f}s zur Basis) — Verschleiß via Rundenzeiten geschätzt."
                    if is_de
                    else f"Pace stable (stint lap {stint_laps}, +{tyre_deg_delta_s:.2f}s vs baseline) — wear estimated via lap times."
                )
            else:
                tyre_rec = (
                    "Kein Verschleiß-Signal (GT7) — Pace-Degradation startet ab Runde 3 des Stints."
                    if is_de
                    else "No tyre-wear sensor (GT7) — pace degradation tracking starts on stint lap 3."
                )
        elif need_tyre_change:
            tyre_rec = (
                "Reifenwechsel beim Stopp EMPFOHLEN (" + ", ".join(tyre_reasons[:2]) + ")."
                if is_de
                else "Tyre change RECOMMENDED at pit stop (" + ", ".join(tyre_reasons[:2]) + ")."
            )
        else:
            tyre_rec = (
                "Reifen im grünen Fenster — beim Stopp reicht reines Nachtanken (Splash & Dash)."
                if is_de
                else "Tyres in optimal window — fuel-only Splash & Dash is sufficient."
            )

        return RaceStrategyState(
            active_mode=active_mode,
            config=self.config,
            simhub_connected=connected,
            is_simulated_demo=self._is_demo,
            game=f.game,
            track_name=f.track_name or f.track_id,
            car_model=f.car_model or f.car_id,
            session_type=f.session_type,
            position=f.position,
            class_position=f.class_position,
            opponents_count=f.opponents_count,
            current_lap=f.current_lap,
            session_time_left_s=round(f.session_time_left_s, 1),
            laps_remaining_in_race=laps_rem_race,
            distance_source=dist_source,
            pit_speed_limit_kmh=f.pit_speed_limit_kmh,
            tyre_compound=display_tyre_compound,
            active_flags=active_flags,
            faster_car_behind=f.faster_car_behind,
            fuel_l=round(effective_fuel, 2),
            max_fuel_l=round(effective_max_fuel, 1),
            fuel_per_lap_l=round(fuel_per_lap, 2),
            fuel_burn_source=fuel_burn_source,
            fuel_laps_remaining=round(fuel_laps_rem, 1),
            refuel_required_l=refuel_req,
            pit_stops_remaining=pit_stops,
            pit_stops_completed=self._pit_stops_completed,
            mandatory_stops_remaining=mandatory_stops_rem,
            pit_window_laps_left=pit_window_left,
            fuel_save_possible=fuel_save_possible,
            fuel_save_deficit_l=fuel_save_deficit,
            fuel_target_per_lap_l=fuel_target_per_lap,
            fuel_save_per_lap_l=fuel_save_per_lap,
            fuel_save_pct=fuel_save_pct,
            fuel_save_target_stops=fuel_save_target_stops,
            fuel_save_net_gain_s=fuel_save_net_gain_s,
            fuel_save_model_source=fuel_save_model_source,
            fuel_save_sec_per_pct=fuel_save_sec_per_pct,
            fuel_save_samples_count=fuel_save_samples_count,
            live_lap_fuel_projected_l=live_proj_burn,
            fuel_corridor_status=corridor_status,
            fuel_corridor_delta_l=corridor_delta_l,
            lap_progress_pct=round(lap_progress * 100.0, 1),
            is_final_lap=is_final_lap,
            fuel_status=fuel_status,
            pit_recommendation=pit_rec,
            car_ahead_name=f.car_ahead_name,
            car_ahead_class=f.car_ahead_class,
            car_ahead_pos=f.car_ahead_pos,
            gap_ahead_s=round(f.gap_ahead_s, 2) if f.gap_ahead_s is not None else None,
            gap_ahead_trend_s=self._gap_ahead_trend_s,
            car_behind_name=f.car_behind_name,
            car_behind_class=f.car_behind_class,
            car_behind_pos=f.car_behind_pos,
            gap_behind_s=round(f.gap_behind_s, 2) if f.gap_behind_s is not None else None,
            gap_behind_trend_s=self._gap_behind_trend_s,
            wheels=wheels,
            tyre_wear_available=tyre_wear_available,
            tyre_pressure_available=tyre_pressure_available,
            stint_laps=stint_laps,
            stint_base_lap_s=stint_base_lap_s,
            tyre_deg_delta_s=tyre_deg_delta_s,
            tyre_deg_rate_s_per_lap=tyre_deg_rate,
            tyre_deg_status=tyre_deg_status,
            filtered_outliers_count=self._filtered_outliers_count,
            last_lap_incident_tag=self._last_lap_incident_tag,
            change_tyres_recommended=need_tyre_change
            or (
                weather_info["active_tyre_category"] != "unknown"
                and weather_info["crossover_status"] in ("switch_to_inters", "switch_to_wets", "switch_to_slicks")
            ),
            tyre_recommendation=tyre_rec,
            pressure_adjustments=press_adj,
            weather_condition=weather_info["weather_condition"],
            track_wetness_pct=weather_info["track_wetness_pct"],
            rain_intensity_pct=weather_info["rain_intensity_pct"],
            wetness_source=weather_info["wetness_source"],
            accel_slip_avg_pct=weather_info["accel_slip_avg_pct"],
            active_tyre_category=weather_info["active_tyre_category"],
            effective_tyre_compound=eff_compound_key,
            tyre_compound_assumed_on_pit=assumed_on_pit,
            tyre_set_by_ai_sanity=self._tyre_set_by_ai_sanity,
            crossover_status=weather_info["crossover_status"],
            crossover_recommendation=weather_info["crossover_recommendation"],
            recommended_dry_compound=weather_info["recommended_dry_compound"],
            recommended_dry_compound_reason=weather_info["recommended_dry_compound_reason"],
            race_finished=self._race_finish_announced,
            race_finished_ago_s=race_finished_ago_s,
            recent_alerts=list(self._recent_alerts),
            pit_confirmed=self._pit_confirmed,
            pit_confirm_checklist=self._pit_confirm_checklist,
            latest_tactical_plan=self._latest_tactical_plan,
            last_tactical_trigger=self._last_tactical_trigger,
            last_tactical_updated_at=self._last_tactical_updated_at,
            selected_plan_code=self._selected_plan_code,
            selected_plan_title=self._selected_plan_title,
            tactical_sanity_checking=self._tactical_sanity_checking,
        )
