from __future__ import annotations

import json
import logging
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.coach.gemini_coach import GeminiCoachService, _strip_json_fences
from app.config import settings
from app.race.strategy_engine import RaceStrategyState, format_position_speech

logger = logging.getLogger(__name__)

_DE_POS_RE = re.compile(r"\bP(\d+)\b")


def _sanitize_radio_position_de(text: str, is_de: bool) -> str:
    if not is_de or not text:
        return text
    return _DE_POS_RE.sub(r"Platz \1", text)


class StrategyVariant(BaseModel):
    plan_code: str  # "Plan A" | "Plan B" | "Plan C"
    title: str
    recommended: bool = False
    risk_level: Literal["Niedrig", "Mittel", "Hoch", "Low", "Medium", "High"] = "Medium"
    pit_window: str
    refuel_l: float
    tyre_action: str
    rationale: str
    trigger_condition: str


class TacticalPlanResponse(BaseModel):
    situation_summary: str
    recommended_plan: str
    radio_summary: str
    variants: list[StrategyVariant] = Field(default_factory=list)
    model_used: str
    audio_url: Optional[str] = None


def _build_deterministic_variants(
    state: RaceStrategyState, focus_note: str, lang: str = "en"
) -> TacticalPlanResponse:
    is_de = lang == "de"
    risk_low: Literal["Niedrig", "Low"] = "Niedrig" if is_de else "Low"
    risk_med: Literal["Mittel", "Medium"] = "Mittel" if is_de else "Medium"
    risk_high: Literal["Hoch", "High"] = "Hoch" if is_de else "High"

    cur_lap = max(1, state.current_lap)
    fuel_laps = state.fuel_laps_remaining
    refuel = round(state.refuel_required_l, 1)
    safe_stop_lap = cur_lap + max(0, int(fuel_laps - state.config.safety_margin_laps))
    early_stop_lap = max(cur_lap + 1, safe_stop_lap - 2)
    if is_de:
        tyre_txt = (
            "4 frische Reifen (Pflichtwechsel)"
            if state.config.mandatory_tyre_change and state.mandatory_stops_remaining > 0
            else (
                f"4 frische Reifen (Pace-Einbruch +{state.tyre_deg_delta_s:.1f}s/R)"
                if state.tyre_deg_status == "cliff"
                else (
                    "Reifen nach Pace/Spiel-HUD prüfen (kein Verschleiß-Signal)"
                    if not state.tyre_wear_available
                    else ("4 frische Reifen" if state.change_tyres_recommended else "Ohne Reifenwechsel (Splash & Dash)")
                )
            )
        )
    else:
        tyre_txt = (
            "4 fresh tyres (mandatory change)"
            if state.config.mandatory_tyre_change and state.mandatory_stops_remaining > 0
            else (
                f"4 fresh tyres (pace cliff +{state.tyre_deg_delta_s:.1f}s/lap)"
                if state.tyre_deg_status == "cliff"
                else (
                    "Check tyres via pace / in-game HUD (no wear sensor)"
                    if not state.tyre_wear_available
                    else ("4 fresh tyres" if state.change_tyres_recommended else "No tyre change (Splash & Dash)")
                )
            )
        )
    press_note = f" ({', '.join(state.pressure_adjustments[:2])})" if state.pressure_adjustments else ""

    near_finish = state.is_final_lap or (
        state.laps_remaining_in_race is not None and state.laps_remaining_in_race <= 2.2
    )
    if (
        not near_finish
        and state.active_tyre_category != "unknown"
        and state.crossover_status in ("switch_to_inters", "switch_to_wets", "switch_to_slicks")
        and state.fuel_l > 0
    ):
        target_tyre_de = (
            "Intermediates"
            if state.crossover_status == "switch_to_inters"
            else ("Full Wets" if state.crossover_status == "switch_to_wets" else "Trockenreifen (Slicks)")
        )
        target_tyre_en = (
            "Intermediates"
            if state.crossover_status == "switch_to_inters"
            else ("Full Wets" if state.crossover_status == "switch_to_wets" else "Dry Slicks")
        )
        pos_lbl = format_position_speech(state.position, lang) if state.position > 0 else ("—" if is_de else "—")
        if is_de:
            variants = [
                StrategyVariant(
                    plan_code="Plan A",
                    title=f"Sofortiger Crossover-Stopp auf {target_tyre_de}",
                    recommended=True,
                    risk_level=risk_low,
                    pit_window=f"Diese Runde (Runde {cur_lap})",
                    refuel_l=refuel,
                    tyre_action=f"4× {target_tyre_de}",
                    rationale=f"{state.crossover_recommendation} Direkt reagieren minimiert den Zeitverlust pro Runde.",
                    trigger_condition="Jetzt — Crossover-Schwelle ist überschritten.",
                ),
                StrategyVariant(
                    plan_code="Plan B",
                    title="1–2 Runden abwarten & Wetter-Trend prüfen",
                    recommended=False,
                    risk_level=risk_med,
                    pit_window=f"Runde {cur_lap + 1}–{cur_lap + 2}",
                    refuel_l=refuel,
                    tyre_action=f"4× {target_tyre_de} nach Bestätigung",
                    rationale="Vermeidet einen verfrühten Doppelstopp, falls der Schauer nur kurz anhält.",
                    trigger_condition="Falls Rundenzeiten noch unter +3 % Verlust bleiben.",
                ),
                StrategyVariant(
                    plan_code="Plan C",
                    title="Draußen bleiben & auf Wetterumschwung setzen",
                    recommended=False,
                    risk_level=risk_high,
                    pit_window="Kein Wetterstopp",
                    refuel_l=0.0,
                    tyre_action="Aktuellen Reifensatz durchfahren",
                    rationale="Hohes Risiko, lohnt sich nur bei sehr wenigen verbleibenden Runden.",
                    trigger_condition="Nur bei ≤ 3 Restrunden oder sofort abtrocknender Strecke.",
                ),
            ]
            return TacticalPlanResponse(
                situation_summary=f"{pos_lbl} • Wetter-Crossover ({state.track_wetness_pct:.0f}% Nässe) → {target_tyre_de}.",
                recommended_plan="Plan A",
                radio_summary=f"Plan A: Crossover erreicht — komm diese Runde rein für {target_tyre_de}!",
                variants=variants,
                model_used="deterministic-fallback",
            )
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title=f"Immediate Crossover Stop for {target_tyre_en}",
                recommended=True,
                risk_level=risk_low,
                pit_window=f"This lap (Lap {cur_lap})",
                refuel_l=refuel,
                tyre_action=f"4× {target_tyre_en}",
                rationale=f"{state.crossover_recommendation} Reacting immediately minimizes lap-time bleed.",
                trigger_condition="Now — crossover threshold has been crossed.",
            ),
            StrategyVariant(
                plan_code="Plan B",
                title="Wait 1–2 laps to confirm weather trend",
                recommended=False,
                risk_level=risk_med,
                pit_window=f"Lap {cur_lap + 1}–{cur_lap + 2}",
                refuel_l=refuel,
                tyre_action=f"4× {target_tyre_en} once confirmed",
                rationale="Avoids an unnecessary double stop if the shower passes quickly.",
                trigger_condition="If lap-time loss stays below +3%.",
            ),
            StrategyVariant(
                plan_code="Plan C",
                title="Stay out & gamble on conditions",
                recommended=False,
                risk_level=risk_high,
                pit_window="No weather stop",
                refuel_l=0.0,
                tyre_action="Keep current set",
                rationale="High risk — only viable with very few laps remaining.",
                trigger_condition="Only with ≤ 3 laps left or rapidly clearing weather.",
            ),
        ]
        return TacticalPlanResponse(
            situation_summary=f"{pos_lbl} • Weather crossover ({state.track_wetness_pct:.0f}% wetness) → {target_tyre_en}.",
            recommended_plan="Plan A",
            radio_summary=f"Plan A: Crossover reached — box this lap for {target_tyre_en}!",
            variants=variants,
            model_used="deterministic-fallback",
        )

    if (
        state.pit_stops_remaining == 0
        and state.mandatory_stops_remaining == 0
        and not state.fuel_save_possible
        and state.fuel_l > 0
    ):
        if is_de:
            variants = [
                StrategyVariant(
                    plan_code="Plan A",
                    title="Durchfahren bis ins Ziel",
                    recommended=True,
                    risk_level=risk_low,
                    pit_window="Kein Stopp nötig",
                    refuel_l=0.0,
                    tyre_action="Auf aktuellen Reifen bleiben",
                    rationale=(
                        f"Aktuell {state.fuel_l:.1f} L im Tank ({fuel_laps:.1f} Runden Reichweite) – "
                        "reicht sauber bis zur Zielflagge. Track-Position halten."
                    ),
                    trigger_condition="Standard bei normalem Rennverlauf ohne Schaden.",
                ),
                StrategyVariant(
                    plan_code="Plan B",
                    title="Reifen-Management / Tempo kontrollieren",
                    recommended=False,
                    risk_level=risk_low,
                    pit_window="Kein Stopp",
                    refuel_l=0.0,
                    tyre_action="Vorderreifen schonen",
                    rationale="Falls Hintermann stabil bleibt, leicht am Kurveneingang schonen für maximale Traktion in den Schlussrunden.",
                    trigger_condition="Wenn Abstand nach hinten > 2,0 s beträgt.",
                ),
                StrategyVariant(
                    plan_code="Plan C",
                    title="Opportunistischer FCY-/Reifenstopp",
                    recommended=False,
                    risk_level=risk_high,
                    pit_window="Nur bei FCY / Safety Car",
                    refuel_l=0.0,
                    tyre_action=f"Frische Reifen{press_note}",
                    rationale="Nur sinnvoll bei Full Course Yellow, falls deine Reifen massiv abbauen und du keine Positionen verlierst.",
                    trigger_condition="Bei FCY oder kritischem Reifeneinbruch.",
                ),
            ]
            return TacticalPlanResponse(
                situation_summary=f"P{state.position or '-'} • Sprit reicht bis Ziel ({fuel_laps:.1f} R Reichweite).",
                recommended_plan="Plan A",
                radio_summary="Plan A: Wir fahren ohne Stopp durch bis ins Ziel. Track-Position halten und Reifen sauber managen.",
                variants=variants,
                model_used="deterministic-fallback",
            )
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title="Run to the checkered flag",
                recommended=True,
                risk_level=risk_low,
                pit_window="No stop required",
                refuel_l=0.0,
                tyre_action="Stay on current tyres",
                rationale=(
                    f"Currently {state.fuel_l:.1f} L on board ({fuel_laps:.1f} laps range) — "
                    "comfortably enough to finish. Hold track position."
                ),
                trigger_condition="Default under normal green-flag running with no damage.",
            ),
            StrategyVariant(
                plan_code="Plan B",
                title="Manage tyres & control pace",
                recommended=False,
                risk_level=risk_low,
                pit_window="No stop",
                refuel_l=0.0,
                tyre_action="Protect front tyres",
                rationale="If the gap behind stays stable, ease entry load slightly to preserve rear traction for the final laps.",
                trigger_condition="When the gap behind exceeds 2.0 s.",
            ),
            StrategyVariant(
                plan_code="Plan C",
                title="Opportunistic FCY / tyre stop",
                recommended=False,
                risk_level=risk_high,
                pit_window="Only under FCY / Safety Car",
                refuel_l=0.0,
                tyre_action=f"Fresh tyres{press_note}",
                rationale="Only worthwhile under Full Course Yellow if tyre degradation spikes and you keep track position.",
                trigger_condition="If FCY is deployed or tyres hit the cliff.",
            ),
        ]
        return TacticalPlanResponse(
            situation_summary=f"P{state.position or '-'} • Fuel good to the flag ({fuel_laps:.1f} laps range).",
            recommended_plan="Plan A",
            radio_summary="Plan A: We run straight to the flag without stopping. Hold track position and look after the tyres.",
            variants=variants,
            model_used="deterministic-fallback",
        )

    # If realistic Fuel-Save eliminates an entire pit stop (0 instead of 1, OR 1 instead of 2!), make it Plan A!
    if state.fuel_save_possible and state.fuel_target_per_lap_l:
        target_l = state.fuel_target_per_lap_l
        save_l = state.fuel_save_per_lap_l
        save_pct = state.fuel_save_pct
        target_stops = state.fuel_save_target_stops or 0
        net_gain = state.fuel_save_net_gain_s
        pit_loss = state.config.pit_stop_loss_s
        if is_de:
            stops_label = (
                "Kein Extra-Stopp!"
                if target_stops == 0
                else f"{target_stops} Stopp(s) statt {target_stops + 1} (Fenster R{early_stop_lap}–{safe_stop_lap})"
            )
            variants = [
                StrategyVariant(
                    plan_code="Plan A",
                    title=(
                        f"Sprit sparen (Ziel {target_l:.1f} L/Runde)"
                        if target_stops == 0
                        else f"Früh sparen: {target_stops}-Stopp statt {target_stops + 1} (Ziel {target_l:.1f} L/R)"
                    ),
                    recommended=True,
                    risk_level=risk_low if save_pct <= 10.0 else risk_med,
                    pit_window=stops_label,
                    refuel_l=0.0 if target_stops == 0 else refuel,
                    tyre_action="Auf aktuellen Reifen durchfahren" if target_stops == 0 else f"{tyre_txt}{press_note}",
                    rationale=(
                        f"Mit −{save_l:.1f} L/Runde (−{save_pct:.0f}% via Fuel Map / Lift & Coast) sparst du dir einen kompletten {pit_loss:.0f}s-Stopp → "
                        f"geschätzter Netto-Zeitgewinn: +{net_gain:.0f} s!"
                    ),
                    trigger_condition=f"Standard: Zielverbrauch ≤ {target_l:.1f} L/Runde einhalten.",
                ),
                StrategyVariant(
                    plan_code="Plan B",
                    title=f"Vollgas ({target_stops + 1}-Stopp-Strategie)",
                    recommended=False,
                    risk_level=risk_med,
                    pit_window=f"Spätestens Runde {safe_stop_lap}",
                    refuel_l=refuel,
                    tyre_action=f"{tyre_txt}{press_note}" if target_stops > 0 else "Ohne Reifenwechsel (nur kurz nachtanken)",
                    rationale=(
                        f"Volle Leistung ohne Spritsparen – kostet aber ~{pit_loss:.0f} s für den zusätzlichen Stopp (netto ~{net_gain:.0f} s langsamer als Plan A)."
                    ),
                    trigger_condition="Nur falls Zweikampf volle Leistung erzwingt oder Zielverbrauch nicht haltbar ist.",
                ),
                StrategyVariant(
                    plan_code="Plan C",
                    title="FCY / Safety-Car Sofort-Stopp",
                    recommended=False,
                    risk_level=risk_low,
                    pit_window="Nur bei FCY / Gelb",
                    refuel_l=round(refuel + state.fuel_per_lap_l * 0.5, 1),
                    tyre_action="Splash & Dash + ggf. frische Reifen",
                    rationale="Bei Full Course Yellow sofort stoppen: halbiert den Stopp-Verlust und erlaubt danach Vollgas bis ins Ziel.",
                    trigger_condition="Sobald FCY oder Safety Car ausgerufen wird.",
                ),
            ]
            radio_txt = (
                f"Plan A: Sprit sparen statt Extra-Stopp! Ziel {target_l:.1f} Liter pro Runde – spart dir netto {net_gain:.0f} Sekunden."
                if target_stops == 0
                else f"Plan A: Ab jetzt leicht Sprit sparen auf {target_l:.1f} Liter pro Runde – so schaffen wir {target_stops} statt {target_stops + 1} Stopps und gewinnen rund {net_gain:.0f} Sekunden."
            )
            return TacticalPlanResponse(
                situation_summary=(
                    f"P{state.position or '-'} • Stopp-Optimierung ({target_stops} statt {target_stops + 1} Stopps) • "
                    f"Fuel-Save Ziel {target_l:.1f} L/R (−{save_pct:.0f}%) gewinnt netto +{net_gain:.0f} s."
                ),
                recommended_plan="Plan A",
                radio_summary=radio_txt,
                variants=variants,
                model_used="deterministic-fallback",
            )
        stops_label = (
            "No extra stop!"
            if target_stops == 0
            else f"{target_stops} stop(s) instead of {target_stops + 1} (Window L{early_stop_lap}–{safe_stop_lap})"
        )
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title=(
                    f"Fuel Save (Target {target_l:.1f} L/lap)"
                    if target_stops == 0
                    else f"Early Save: {target_stops}-stop instead of {target_stops + 1} ({target_l:.1f} L/lap)"
                ),
                recommended=True,
                risk_level=risk_low if save_pct <= 10.0 else risk_med,
                pit_window=stops_label,
                refuel_l=0.0 if target_stops == 0 else refuel,
                tyre_action="Finish on current tyres" if target_stops == 0 else f"{tyre_txt}{press_note}",
                rationale=(
                    f"Saving −{save_l:.1f} L/lap (−{save_pct:.0f}% via fuel map / lift & coast) avoids a full {pit_loss:.0f}s pit stop → "
                    f"estimated net gain: +{net_gain:.0f} s!"
                ),
                trigger_condition=f"Default: keep burn at or below {target_l:.1f} L/lap.",
            ),
            StrategyVariant(
                plan_code="Plan B",
                title=f"Full Push ({target_stops + 1}-stop strategy)",
                recommended=False,
                risk_level=risk_med,
                pit_window=f"Latest Lap {safe_stop_lap}",
                refuel_l=refuel,
                tyre_action=f"{tyre_txt}{press_note}" if target_stops > 0 else "Splash & Dash (fuel only)",
                rationale=(
                    f"Full pace without saving — but costs ~{pit_loss:.0f} s for the extra stop (net ~{net_gain:.0f} s slower than Plan A)."
                ),
                trigger_condition="Only if wheel-to-wheel fighting demands full pace or target burn cannot be met.",
            ),
            StrategyVariant(
                plan_code="Plan C",
                title="FCY / Safety Car Immediate Stop",
                recommended=False,
                risk_level=risk_low,
                pit_window="Only under FCY / Yellow",
                refuel_l=round(refuel + state.fuel_per_lap_l * 0.5, 1),
                tyre_action="Splash & Dash + optional fresh tyres",
                rationale="Box immediately under Full Course Yellow: cuts pit time loss in half and lets you push to the finish.",
                trigger_condition="As soon as FCY or Safety Car is deployed.",
            ),
        ]
        radio_txt = (
            f"Plan A: Save fuel to skip the extra stop! Target {target_l:.1f} liters per lap — net gain around {net_gain:.0f} seconds."
            if target_stops == 0
            else f"Plan A: Start saving now to {target_l:.1f} liters per lap — makes it {target_stops} instead of {target_stops + 1} stops, gaining about {net_gain:.0f} seconds."
        )
        return TacticalPlanResponse(
            situation_summary=(
                f"P{state.position or '-'} • Stop optimization ({target_stops} vs {target_stops + 1} stops) • "
                f"Fuel target {target_l:.1f} L/lap (−{save_pct:.0f}%) gains net +{net_gain:.0f} s."
            ),
            recommended_plan="Plan A",
            radio_summary=radio_txt,
            variants=variants,
            model_used="deterministic-fallback",
        )

    # Pit stop required
    undercut_good = state.gap_ahead_s is not None and state.gap_ahead_s <= 2.2
    if is_de:
        plan_a_title = (
            f"Undercut gegen P{state.car_ahead_pos}" if undercut_good and state.car_ahead_pos > 0 else "Optimaler 1-Stopp im Fenster"
        )
        plan_a_window = f"Runde {early_stop_lap}–{safe_stop_lap}" if safe_stop_lap > cur_lap else "BOX DIESE RUNDE"
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title=plan_a_title,
                recommended=not state.fuel_save_possible,
                risk_level=risk_low if not undercut_good else risk_med,
                pit_window=plan_a_window,
                refuel_l=refuel,
                tyre_action=f"{tyre_txt}{press_note}",
                rationale=(
                    f"Exakte Nachtankmenge +{refuel:.1f} L (inkl. +{state.config.safety_margin_laps:.1f} R Reserve). "
                    + (
                        f"Vordermann ist nur {state.gap_ahead_s:.1f} s voraus – früher Stopp in Runde {early_stop_lap} nutzt freie Luft."
                        if undercut_good and state.gap_ahead_s is not None
                        else "Sauberer Stopp am Ende des Stints ohne Zeitverlust im Verkehr."
                    )
                ),
                trigger_condition="Standard-Rennverlauf unter Grün.",
            ),
            StrategyVariant(
                plan_code="Plan B",
                title="Lift & Coast (Stopp sparen)" if state.fuel_save_possible else f"Overcut / Später Stopp (Runde {safe_stop_lap})",
                recommended=state.fuel_save_possible,
                risk_level=risk_med,
                pit_window="Kein Stopp (Fuel-Save)" if state.fuel_save_possible else f"Spätestens Runde {safe_stop_lap}",
                refuel_l=0.0 if state.fuel_save_possible else refuel,
                tyre_action="Aktuelle Reifen durchziehen" if state.fuel_save_possible else f"{tyre_txt}{press_note}",
                rationale=(
                    f"Es fehlen nur {state.fuel_save_deficit_l:.1f} L bis ins Ziel – frühes Lupfen spart dir den kompletten Boxenstopp (~35 s)!"
                    if state.fuel_save_possible
                    else "Länger draußen bleiben, falls der Vordermann zuerst stoppt oder du im Verkehr rauskommen würdest."
                ),
                trigger_condition=(
                    "Wenn du ~0,15 L/Runde einsparen kannst ohne Position zu verlieren."
                    if state.fuel_save_possible
                    else "Wenn Vordermann früh stoppt oder hinter dir dichter Verkehr ist."
                ),
            ),
            StrategyVariant(
                plan_code="Plan C",
                title="FCY / Safety-Car Sofort-Stopp",
                recommended=False,
                risk_level=risk_high,
                pit_window="Sofort bei FCY / Gelb",
                refuel_l=round(refuel + state.fuel_per_lap_l * 1.5, 1),
                tyre_action="Splash & Dash (ohne Reifenwechsel) für max. Zeitgewinn",
                rationale="Bei Full Course Yellow sofort abbiegen: spart bis zu 15–20 Sekunden gegenüber einem Stopp unter Grün.",
                trigger_condition="Sobald FCY oder Safety Car ausgerufen wird.",
            ),
        ]
        rec = "Plan B" if state.fuel_save_possible else "Plan A"
        note_prefix = f"Fokus ({focus_note}): " if focus_note.strip() else ""
        radio_sum = (
            f"Strategie-Update: Wir gehen auf Plan B, leichtes Lift and Coast spart uns den Boxenstopp – es fehlen nur {state.fuel_save_deficit_l:.1f} Liter."
            if state.fuel_save_possible
            else f"Strategie-Update: {rec}, {plan_a_title}. Boxenfenster {plan_a_window}, {refuel:.0f} Liter tanken, {tyre_txt}."
        )
        return TacticalPlanResponse(
            situation_summary=(
                f"{note_prefix}P{state.position or '-'} • Tank {state.fuel_l:.1f} L ({fuel_laps:.1f} R) • "
                f"Nachtankbedarf +{refuel:.1f} L."
            ),
            recommended_plan=rec,
            radio_summary=radio_sum,
            variants=variants,
            model_used="deterministic-fallback",
        )

    plan_a_title = (
        f"Undercut on P{state.car_ahead_pos}" if undercut_good and state.car_ahead_pos > 0 else "Optimal 1-Stop in Window"
    )
    plan_a_window = f"Lap {early_stop_lap}–{safe_stop_lap}" if safe_stop_lap > cur_lap else "BOX THIS LAP"
    variants = [
        StrategyVariant(
            plan_code="Plan A",
            title=plan_a_title,
            recommended=not state.fuel_save_possible,
            risk_level=risk_low if not undercut_good else risk_med,
            pit_window=plan_a_window,
            refuel_l=refuel,
            tyre_action=f"{tyre_txt}{press_note}",
            rationale=(
                f"Exact refuel +{refuel:.1f} L (incl. +{state.config.safety_margin_laps:.1f} lap safety margin). "
                + (
                    f"Car ahead is only {state.gap_ahead_s:.1f} s up the road — boxing early on Lap {early_stop_lap} gets clean air."
                    if undercut_good and state.gap_ahead_s is not None
                    else "Clean stop at the end of the stint without losing time in traffic."
                )
            ),
            trigger_condition="Standard green-flag race flow.",
        ),
        StrategyVariant(
            plan_code="Plan B",
            title="Lift & Coast (Skip Stop)" if state.fuel_save_possible else f"Overcut / Late Stop (Lap {safe_stop_lap})",
            recommended=state.fuel_save_possible,
            risk_level=risk_med,
            pit_window="No stop (Fuel Save)" if state.fuel_save_possible else f"Latest Lap {safe_stop_lap}",
            refuel_l=0.0 if state.fuel_save_possible else refuel,
            tyre_action="Finish on current tyres" if state.fuel_save_possible else f"{tyre_txt}{press_note}",
            rationale=(
                f"Only {state.fuel_save_deficit_l:.1f} L short of the flag — early lifting saves an entire pit stop (~35 s)!"
                if state.fuel_save_possible
                else "Stay out longer if the car ahead pits first or if boxing now drops you into traffic."
            ),
            trigger_condition=(
                "If you can save ~0.15 L/lap without losing track position."
                if state.fuel_save_possible
                else "If the car ahead boxes early or dense traffic sits behind you."
            ),
        ),
        StrategyVariant(
            plan_code="Plan C",
            title="FCY / Safety Car Immediate Stop",
            recommended=False,
            risk_level=risk_high,
            pit_window="Immediately on FCY / Yellow",
            refuel_l=round(refuel + state.fuel_per_lap_l * 1.5, 1),
            tyre_action="Splash & Dash (no tyre change) for maximum gain",
            rationale="Dive into the pits immediately on Full Course Yellow: saves 15–20 seconds versus a green-flag stop.",
            trigger_condition="As soon as FCY or Safety Car is deployed.",
        ),
    ]
    rec = "Plan B" if state.fuel_save_possible else "Plan A"
    note_prefix = f"Focus ({focus_note}): " if focus_note.strip() else ""
    radio_sum = (
        f"Strategy update: Switching to Plan B, light lift and coast skips the stop — only {state.fuel_save_deficit_l:.1f} liters short."
        if state.fuel_save_possible
        else f"Strategy update: {rec}, {plan_a_title}. Pit window {plan_a_window}, add {refuel:.0f} liters, {tyre_txt}."
    )
    return TacticalPlanResponse(
        situation_summary=(
            f"{note_prefix}P{state.position or '-'} • Tank {state.fuel_l:.1f} L ({fuel_laps:.1f} laps) • "
            f"Refuel needed +{refuel:.1f} L."
        ),
        recommended_plan=rec,
        radio_summary=radio_sum,
        variants=variants,
        model_used="deterministic-fallback",
    )


def _build_pre_race_briefing(state: RaceStrategyState, lang: str = "de") -> TacticalPlanResponse:
    """
    Generates an instant Pre-Race Plan A / B / C briefing (including Stint-1 starting tyre recommendation)
    directly from the Preflight settings before Lap 1 telemetry arrives.
    """
    is_de = lang == "de"
    cfg = state.config
    dist_mode = cfg.distance_override_mode
    dist_val = float(cfg.distance_override_value or 0.0)
    mandatory = int(cfg.mandatory_pit_stops or 0)
    pit_loss = float(cfg.pit_stop_loss_s or 30.0)

    # Estimate race duration in minutes (rough guide for Stint-1 tyre recommendation)
    if dist_mode == "time_min" and dist_val > 0:
        est_min = dist_val
        dist_lbl = f"{int(round(dist_val))} min"
    elif dist_mode == "laps" and dist_val > 0:
        est_min = dist_val * 2.0
        dist_lbl = f"{int(round(dist_val))} {'Runden' if is_de else 'laps'}"
    else:
        est_min = 30.0
        dist_lbl = "Auto (Sim)"

    min_fuel_stops = 2 if est_min >= 110.0 else (1 if est_min >= 55.0 else 0)
    stops_est = max(mandatory, min_fuel_stops)
    stint_min = est_min / (stops_est + 1)

    if stint_min <= 22.0 and pit_loss < 40.0:
        rec_tyre_de, rec_tyre_en = "Soft (RS)", "Soft (RS)"
        b_tyre_de, b_tyre_en = "Medium (RM)", "Medium (RM)"
        c_tyre_de, c_tyre_en = "Hard (RH)", "Hard (RH)"
    elif stint_min > 36.0 or (stint_min > 30.0 and pit_loss >= 38.0):
        rec_tyre_de, rec_tyre_en = "Hard (RH)", "Hard (RH)"
        b_tyre_de, b_tyre_en = "Medium (RM)", "Medium (RM)"
        c_tyre_de, c_tyre_en = "Soft (RS)", "Soft (RS)"
    else:
        rec_tyre_de, rec_tyre_en = "Medium (RM)", "Medium (RM)"
        b_tyre_de, b_tyre_en = "Soft (RS)", "Soft (RS)"
        c_tyre_de, c_tyre_en = "Hard (RH)", "Hard (RH)"

    pit_win_a = (
        ("Rennmitte" if is_de else "Mid-race")
        if stops_est >= 1
        else ("Kein Stopp geplant" if is_de else "No stop planned")
    )
    pit_win_b = (
        ("Frühes Fenster (Undercut)" if is_de else "Early window (Undercut)")
        if stops_est >= 1
        else ("Optionaler Spät-Stopp" if is_de else "Optional late stop")
    )
    pit_win_c = (
        ("Spätes Fenster (Overcut / Wetter)" if is_de else "Late window (Overcut / Weather)")
        if stops_est >= 1
        else ("Durchfahren / FCY nutzen" if is_de else "Run long / use FCY")
    )

    if is_de:
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title=f"Ausgewogene Basis-Strategie ({rec_tyre_de})",
                recommended=True,
                risk_level="Niedrig",
                pit_window=pit_win_a,
                refuel_l=0.0,
                tyre_action=f"Stint 1: {rec_tyre_de} (empfohlen für {dist_lbl})",
                rationale=(
                    f"Optimale Balance aus Pace und Haltbarkeit für {dist_lbl} bei {pit_loss:.0f} s Boxenverlust. "
                    "Ab Runde 2 werden Spritverbrauch und exaktes Boxenfenster live nachgerechnet."
                ),
                trigger_condition="Standard-Startplan bei stabilen Bedingungen.",
            ),
            StrategyVariant(
                plan_code="Plan B",
                title=f"Offensiver Start & Undercut ({b_tyre_de})",
                recommended=False,
                risk_level="Mittel",
                pit_window=pit_win_b,
                refuel_l=0.0,
                tyre_action=f"Stint 1: {b_tyre_de} für maximale Start-Pace",
                rationale=(
                    "Aggressiver Einstieg, um früh Plätze gutzumachen oder im Verkehr per Undercut freie Fahrt zu gewinnen."
                ),
                trigger_condition="Wenn du von hinten startest oder früh Track-Position brauchst.",
            ),
            StrategyVariant(
                plan_code="Plan C",
                title=f"Langer Stint & Wetter-/FCY-Option ({c_tyre_de})",
                recommended=False,
                risk_level="Niedrig",
                pit_window=pit_win_c,
                refuel_l=0.0,
                tyre_action=f"Stint 1: {c_tyre_de} für maximale Stint-Flexibilität",
                rationale=(
                    "Hält den ersten Stint lange offen, um bei Regen-Crossover oder Safety Car / FCY taktisch flexibel zu reagieren."
                ),
                trigger_condition="Bei unsicherem Wetter oder hohem Boxenverlust.",
            ),
        ]
        return TacticalPlanResponse(
            situation_summary=f"Pre-Race Briefing ({dist_lbl} • Boxenverlust {pit_loss:.0f} s • Pflichtstopps: {mandatory}).",
            recommended_plan="Plan A",
            radio_summary=f"Pre-Race bereit: Für {dist_lbl} empfehle ich Start auf {rec_tyre_de} (Plan A). Exakte Sprit- & Stopp-Zahlen folgen ab Runde 2.",
            variants=variants,
            model_used="pre-race-briefing",
        )

    variants = [
        StrategyVariant(
            plan_code="Plan A",
            title=f"Balanced Baseline Strategy ({rec_tyre_en})",
            recommended=True,
            risk_level="Low",
            pit_window=pit_win_a,
            refuel_l=0.0,
            tyre_action=f"Stint 1: {rec_tyre_en} (recommended for {dist_lbl})",
            rationale=(
                f"Best balance of pace and durability for {dist_lbl} with {pit_loss:.0f}s pit loss. "
                "Exact fuel burn and pit windows will refine automatically from Lap 2."
            ),
            trigger_condition="Default baseline plan in stable conditions.",
        ),
        StrategyVariant(
            plan_code="Plan B",
            title=f"Aggressive Start & Undercut ({b_tyre_en})",
            recommended=False,
            risk_level="Medium",
            pit_window=pit_win_b,
            refuel_l=0.0,
            tyre_action=f"Stint 1: {b_tyre_en} for maximum opening pace",
            rationale="Push hard from the start to gain early track position or undercut traffic.",
            trigger_condition="Starting mid-pack or needing clean air early.",
        ),
        StrategyVariant(
            plan_code="Plan C",
            title=f"Long Stint & Weather/FCY Flex ({c_tyre_en})",
            recommended=False,
            risk_level="Low",
            pit_window=pit_win_c,
            refuel_l=0.0,
            tyre_action=f"Stint 1: {c_tyre_en} for maximum stint flexibility",
            rationale="Extends the opening stint to react cleanly to rain crossovers or FCY/Safety Cars.",
            trigger_condition="Uncertain weather or high pit stop loss.",
        ),
    ]
    return TacticalPlanResponse(
        situation_summary=f"Pre-Race Briefing ({dist_lbl} • Pit loss {pit_loss:.0f}s • Mandatory stops: {mandatory}).",
        recommended_plan="Plan A",
        radio_summary=f"Pre-race ready: for {dist_lbl} I recommend starting on {rec_tyre_en} (Plan A). Exact fuel and pit windows update from Lap 2.",
        variants=variants,
        model_used="pre-race-briefing",
    )


class TacticalAdvisorService:
    """
    Chief Race Strategist powered by Gemini (with deterministic physics ground truth).
    Produces 3 concrete race strategy variants (Plan A, Plan B, Plan C) tailored to the
    exact live fuel, pit window, traffic gaps, flags, and tyre state.
    """

    def __init__(self, coach_service: GeminiCoachService) -> None:
        self.coach = coach_service

    def generate_tactical_plans(
        self,
        state: RaceStrategyState,
        focus_note: str = "",
        lang: Optional[str] = None,
    ) -> TacticalPlanResponse:
        eff_lang = settings.get_language(lang)
        is_de = eff_lang == "de"

        if (
            not state.simhub_connected
            and not state.is_simulated_demo
            and state.fuel_per_lap_l <= 0.05
            and not focus_note.strip()
        ):
            return _build_pre_race_briefing(state, lang=eff_lang)

        default_q = (
            "Erstelle die optimale Strategie sowie 2 sinnvolle Alternativen (Plan A, B, C)."
            if is_de
            else "Build the optimal race strategy plus 2 viable alternatives (Plan A, B, C)."
        )
        context = {
            "track": state.track_name,
            "car": state.car_model,
            "game": state.game,
            "position": state.position,
            "opponents_count": state.opponents_count,
            "current_lap": state.current_lap,
            "session_time_left_s": state.session_time_left_s,
            "laps_remaining_in_race": state.laps_remaining_in_race,
            "active_flags": state.active_flags,
            "fuel_l": state.fuel_l,
            "max_fuel_l": state.max_fuel_l,
            "fuel_per_lap_l": state.fuel_per_lap_l,
            "fuel_laps_remaining": state.fuel_laps_remaining,
            "refuel_required_l": state.refuel_required_l,
            "safety_margin_laps": state.config.safety_margin_laps,
            "pit_stops_remaining": state.pit_stops_remaining,
            "mandatory_pit_stops_total": state.config.mandatory_pit_stops,
            "pit_stops_completed": state.pit_stops_completed,
            "mandatory_stops_remaining": state.mandatory_stops_remaining,
            "mandatory_tyre_change": state.config.mandatory_tyre_change,
            "pit_window_laps_left": state.pit_window_laps_left,
            "fuel_save_possible": state.fuel_save_possible,
            "fuel_save_deficit_l": state.fuel_save_deficit_l,
            "fuel_target_per_lap_l": state.fuel_target_per_lap_l,
            "fuel_save_per_lap_l": state.fuel_save_per_lap_l,
            "fuel_save_pct": state.fuel_save_pct,
            "fuel_save_target_stops": state.fuel_save_target_stops,
            "fuel_save_net_gain_s": state.fuel_save_net_gain_s,
            "fuel_save_model_source": state.fuel_save_model_source,
            "fuel_save_sec_per_pct": state.fuel_save_sec_per_pct,
            "fuel_save_samples_count": state.fuel_save_samples_count,
            "filtered_outliers_count": state.filtered_outliers_count,
            "pit_stop_loss_s": state.config.pit_stop_loss_s,
            "car_ahead": {
                "name": state.car_ahead_name,
                "pos": state.car_ahead_pos,
                "gap_s": state.gap_ahead_s,
                "trend_s_per_lap": state.gap_ahead_trend_s,
            },
            "car_behind": {
                "name": state.car_behind_name,
                "pos": state.car_behind_pos,
                "gap_s": state.gap_behind_s,
                "trend_s_per_lap": state.gap_behind_trend_s,
                "faster_class_or_lapping": state.faster_car_behind,
            },
            "tyres": {
                "compound": state.tyre_compound,
                "target_psi": state.config.target_tyre_psi,
                "wear_sensor_available": state.tyre_wear_available,
                "stint_laps": state.stint_laps,
                "stint_base_lap_s": state.stint_base_lap_s,
                "pace_degradation_delta_s": state.tyre_deg_delta_s,
                "pace_degradation_rate_s_per_lap": state.tyre_deg_rate_s_per_lap,
                "pace_degradation_status": state.tyre_deg_status,
                "change_recommended": state.change_tyres_recommended,
                "recommendation": state.tyre_recommendation,
                "pressure_adjustments": state.pressure_adjustments,
                "wheels": [w.model_dump() for w in state.wheels],
            },
            "weather_and_crossover": {
                "condition": state.weather_condition,
                "track_wetness_pct": state.track_wetness_pct,
                "rain_intensity_pct": state.rain_intensity_pct,
                "wetness_source": state.wetness_source,
                "accel_slip_avg_pct": state.accel_slip_avg_pct,
                "active_tyre_category": state.active_tyre_category,
                "crossover_status": state.crossover_status,
                "crossover_recommendation": state.crossover_recommendation,
                "recommended_dry_compound": state.recommended_dry_compound,
            },
            "driver_selected_plan": {
                "plan_code": state.selected_plan_code,
                "title": state.selected_plan_title,
            },
            "driver_or_engineer_question": focus_note.strip() or default_q,
        }

        if is_de:
            system_prompt = (
                "Du bist Chef-Rennstratege an der Boxenmauer (GT3 / WEC / Endurance). "
                "Erstelle basierend auf den exakten Live-Telemetriedaten GENAU 3 konkrete, klar unterschiedliche "
                "Strategie-Varianten: Plan A, Plan B und Plan C (z. B. Optimal/Undercut, Konservativ/Overcut/Fuel-Save, Opportunistisch/FCY/Wetter-Crossover).\n"
                "Strenge Regeln:\n"
                "1. Verwende AUSSCHLIESSLICH die mathematisch berechneten Zahlen aus dem Kontext (Liter, Runden, Abstände, Pflichtstopps, Pace-Degradation, Nässe/Crossover) – erfinde keine neuen Werte.\n"
                "2. Wenn `mandatory_stops_remaining > 0`, darfst du NIEMALS 'durchfahren ohne Stopp' empfehlen – plane den Pflichtstopp (inkl. `mandatory_tyre_change` falls true) taktisch optimal ein.\n"
                "3. Wenn `weather_and_crossover.crossover_status` gleich `switch_to_inters`, `switch_to_wets` oder `switch_to_slicks` ist (und noch > 2 Runden offen sind): Ist `active_tyre_category` bekannt (`slick`/`inter`/`wet`), mache den Wetter-Reifenwechsel klar zu Plan A. Ist `active_tyre_category == 'unknown'` (z. B. GT7), weißt du NICHT, welche Reifen montiert sind — empfiehl dann neutral den passenden Reifentyp ('Aktuell sind Intermediates richtig — nur stoppen, falls noch auf Slicks') statt blind einen Wechsel zu fordern!\n"
                "4. WICHTIG — Gesamtrennen-Stopp-Optimierung vs. Boxenstopp-Dauer (`pit_stop_loss_s`): Wenn `fuel_save_possible == true` (und kein dringender Regen-Crossover vorliegt), empfiehl IMMER **Plan A = Sprit sparen mit dem exakten Zielverbrauch (`fuel_target_per_lap_l` L/Runde)** und nenne den Netto-Zeitgewinn (`fuel_save_net_gain_s` s vs. `pit_stop_loss_s` s Boxenstopp)!\n"
                "5. Wenn `wear_sensor_available == false` (z. B. GT7), bewerte den Reifenverschleiß gezielt über `pace_degradation_delta_s`, `pace_degradation_rate_s_per_lap` und `pace_degradation_status` (`fresh` / `improving` / `gradual` / `cliff`) – erfinde keine Verschleiß-Prozentwerte. Bei `improving` im Nassen trocknet die Strecke spürbar ab (Grip steigt, Verschleiß via Rundenzeit pausiert)!\n"
                "6. Gib KEINE Fahrstil-Tipps (kein Bremsen/Lenken/Kurven) – ausschließlich Rennstrategie, Boxenstopps, Verkehr, Sprit, Wetter & Reifen.\n"
                "7. Genau EINE Variante hat `recommended: true`.\n"
                "8. Wenn `driver_selected_plan.plan_code` gesetzt ist, hat der Fahrer diesen Plan aktiv gewählt: unterstütze seinen Plan mit konkretem Boxenfenster/Nachtanken und schlage nur bei einer echten Lageänderung (Regen-Crossover, FCY/Safety Car, Reifen-Cliff) aktiv einen Wechsel vor.\n"
                "9. `radio_summary` ist ein knackiger Boxenfunk-Spruch (max. 2 kurze Sätze, unter 35 Wörter). Schreibe auf Deutsch für Platzierungen IMMER 'Platz 10' statt 'P10', damit die Sprachausgabe es sauber deutsch ausspricht!\n"
                "10. Antworte auf Deutsch als valides JSON mit exakt diesem Schema:\n"
                "{\n"
                '  "situation_summary": "1 kurzer Satz zur aktuellen Lage",\n'
                '  "recommended_plan": "Plan A",\n'
                '  "radio_summary": "Kurzer Boxenfunk-Spruch",\n'
                '  "variants": [\n'
                "    {\n"
                '      "plan_code": "Plan A",\n'
                '      "title": "Kurzer prägnanter Titel",\n'
                '      "recommended": true,\n'
                '      "risk_level": "Niedrig" | "Mittel" | "Hoch",\n'
                '      "pit_window": "z.B. Runde 16-17 oder Kein Stopp",\n'
                '      "refuel_l": 35.0,\n'
                '      "tyre_action": "z.B. 4 frische Reifen (FL -0.4 PSI) oder Splash & Dash",\n'
                '      "rationale": "2 kurze Sätze mit konkretem taktischem Grund",\n'
                '      "trigger_condition": "Wann genau diese Variante wählen?"\n'
                "    }\n"
                "  ]\n"
                "}"
            )
        else:
            system_prompt = (
                "You are a Chief Race Strategist on the pitwall (GT3 / WEC / Endurance). "
                "Using the exact live telemetry below, build EXACTLY 3 concrete, clearly distinct strategy variants: "
                "Plan A, Plan B, and Plan C (e.g. Optimal/Undercut, Conservative/Overcut/Fuel-Save, Opportunistic/FCY/Splash&Dash).\n"
                "Strict rules:\n"
                "1. Use ONLY the mathematically computed values from the context (liters, laps, gaps, mandatory stops, pace degradation, wetness/crossover) — never invent numbers.\n"
                "2. If `mandatory_stops_remaining > 0`, NEVER recommend running to the end without stopping — schedule the mandatory stop (including `mandatory_tyre_change` if true) optimally.\n"
                "3. If `weather_and_crossover.crossover_status` is `switch_to_inters`, `switch_to_wets`, or `switch_to_slicks` (with > 2 laps left): when `active_tyre_category` is known (`slick`/`inter`/`wet`), make the weather tyre switch Plan A. When `active_tyre_category == 'unknown'` (e.g. GT7), you do NOT know which tyre is mounted — state neutrally which tyre fits current conditions ('Intermediates are currently right — box only if still on slicks') rather than assuming a switch.\n"
                "4. IMPORTANT — Full-race stop optimization vs. pit loss (`pit_stop_loss_s`): if `fuel_save_possible == true` (and no urgent rain crossover is active), ALWAYS recommend **Plan A = Fuel Save at exact `fuel_target_per_lap_l` L/lap** and cite the net gain (`fuel_save_net_gain_s` s vs `pit_stop_loss_s` s pit stop)!\n"
                "5. If `wear_sensor_available == false` (e.g. GT7), evaluate tyre life via `pace_degradation_delta_s`, `pace_degradation_rate_s_per_lap`, and `pace_degradation_status` (`fresh` / `improving` / `gradual` / `cliff`) — never invent wear percentages. If `improving` on a damp/wet track, the track is drying out (grip improving, lap-time wear estimate paused)!\n"
                "6. Give ZERO driving-technique tips (no braking/steering/corners) — strictly race strategy, pit stops, traffic, fuel, weather & tyres.\n"
                "7. Exactly ONE variant has `recommended: true`.\n"
                "8. If `driver_selected_plan.plan_code` is set, the driver actively chose that plan: support it with exact pit window and refuel targets, and only recommend switching away if conditions genuinely changed (rain crossover, FCY/Safety Car, or tyre cliff).\n"
                "9. `radio_summary` is a crisp pit-radio call (max 2 short sentences, under 35 words) for the recommended plan.\n"
                "10. Reply in English as valid JSON with this exact schema:\n"
                "{\n"
                '  "situation_summary": "1 short sentence summarizing the current situation",\n'
                '  "recommended_plan": "Plan A",\n'
                '  "radio_summary": "Short pit-radio call",\n'
                '  "variants": [\n'
                "    {\n"
                '      "plan_code": "Plan A",\n'
                '      "title": "Short crisp title",\n'
                '      "recommended": true,\n'
                '      "risk_level": "Low" | "Medium" | "High",\n'
                '      "pit_window": "e.g. Lap 16-17 or No stop",\n'
                '      "refuel_l": 35.0,\n'
                '      "tyre_action": "e.g. 4 fresh tyres (FL -0.4 PSI) or Splash & Dash",\n'
                '      "rationale": "2 short sentences with clear tactical rationale",\n'
                '      "trigger_condition": "When exactly should this plan be picked?"\n'
                "    }\n"
                "  ]\n"
                "}"
            )

        try:
            res = self.coach._generate_text(
                system_prompt=system_prompt,
                user_content=json.dumps(context, ensure_ascii=False),
                json_mode=True,
            )
            if res is None:
                return _build_deterministic_variants(state, focus_note, eff_lang)

            raw_text, model_used = res
            parsed = json.loads(_strip_json_fences(raw_text))
            raw_variants = parsed.get("variants") or []
            variants: list[StrategyVariant] = []
            valid_risks = ("Niedrig", "Mittel", "Hoch", "Low", "Medium", "High")
            default_risk = "Mittel" if is_de else "Medium"
            for idx, v in enumerate(raw_variants[:3]):
                risk = str(v.get("risk_level", default_risk))
                if risk not in valid_risks:
                    risk = default_risk
                variants.append(
                    StrategyVariant(
                        plan_code=str(v.get("plan_code") or f"Plan {chr(65 + idx)}"),
                        title=str(v.get("title") or ("Strategie" if is_de else "Strategy")),
                        recommended=bool(v.get("recommended", idx == 0)),
                        risk_level=risk,  # type: ignore[arg-type]
                        pit_window=str(v.get("pit_window") or "—"),
                        refuel_l=round(float(v.get("refuel_l") or 0.0), 1),
                        tyre_action=str(v.get("tyre_action") or "—"),
                        rationale=str(v.get("rationale") or ""),
                        trigger_condition=str(v.get("trigger_condition") or ""),
                    )
                )

            if not variants:
                return _build_deterministic_variants(state, focus_note, eff_lang)

            return TacticalPlanResponse(
                situation_summary=str(parsed.get("situation_summary") or ""),
                recommended_plan=str(parsed.get("recommended_plan") or variants[0].plan_code),
                radio_summary=_sanitize_radio_position_de(str(parsed.get("radio_summary") or ""), is_de),
                variants=variants,
                model_used=model_used,
            )
        except Exception as exc:
            logger.warning("Tactical advisor Gemini call failed, using deterministic fallback: %s", exc)
            return _build_deterministic_variants(state, focus_note, eff_lang)
