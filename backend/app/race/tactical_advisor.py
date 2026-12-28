from __future__ import annotations

import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.coach.gemini_coach import GeminiCoachService, _strip_json_fences
from app.race.strategy_engine import RaceStrategyState

logger = logging.getLogger(__name__)


class StrategyVariant(BaseModel):
    plan_code: str  # "Plan A" | "Plan B" | "Plan C"
    title: str
    recommended: bool = False
    risk_level: Literal["Niedrig", "Mittel", "Hoch"] = "Mittel"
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


def _build_deterministic_variants(state: RaceStrategyState, focus_note: str) -> TacticalPlanResponse:
    cur_lap = max(1, state.current_lap)
    fuel_laps = state.fuel_laps_remaining
    refuel = round(state.refuel_required_l, 1)
    safe_stop_lap = cur_lap + max(0, int(fuel_laps - state.config.safety_margin_laps))
    early_stop_lap = max(cur_lap + 1, safe_stop_lap - 2)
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
    press_note = f" ({', '.join(state.pressure_adjustments[:2])})" if state.pressure_adjustments else ""

    if (
        state.pit_stops_remaining == 0
        and state.mandatory_stops_remaining == 0
        and not state.fuel_save_possible
        and state.fuel_l > 0
    ):
        variants = [
            StrategyVariant(
                plan_code="Plan A",
                title="Durchfahren bis ins Ziel",
                recommended=True,
                risk_level="Niedrig",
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
                risk_level="Niedrig",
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
                risk_level="Hoch",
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

    # If realistic Fuel-Save eliminates an entire pit stop (0 instead of 1, OR 1 instead of 2!), make it Plan A!
    if state.fuel_save_possible and state.fuel_target_per_lap_l:
        target_l = state.fuel_target_per_lap_l
        save_l = state.fuel_save_per_lap_l
        save_pct = state.fuel_save_pct
        target_stops = state.fuel_save_target_stops or 0
        net_gain = state.fuel_save_net_gain_s
        pit_loss = state.config.pit_stop_loss_s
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
                risk_level="Niedrig" if save_pct <= 10.0 else "Mittel",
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
                risk_level="Mittel",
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
                risk_level="Niedrig",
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

    # Pit stop required
    undercut_good = state.gap_ahead_s is not None and state.gap_ahead_s <= 2.2
    plan_a_title = (
        f"Undercut gegen P{state.car_ahead_pos}" if undercut_good and state.car_ahead_pos > 0 else "Optimaler 1-Stopp im Fenster"
    )
    plan_a_window = f"Runde {early_stop_lap}–{safe_stop_lap}" if safe_stop_lap > cur_lap else "BOX DIESE RUNDE"

    variants = [
        StrategyVariant(
            plan_code="Plan A",
            title=plan_a_title,
            recommended=not state.fuel_save_possible,
            risk_level="Niedrig" if not undercut_good else "Mittel",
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
            risk_level="Mittel",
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
            risk_level="Hoch",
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
    ) -> TacticalPlanResponse:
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
            "driver_or_engineer_question": focus_note.strip() or "Erstelle die optimale Strategie sowie 2 sinnvolle Alternativen (Plan A, B, C).",
        }

        system_prompt = (
            "Du bist Chef-Rennstratege an der Boxenmauer (GT3 / WEC / Endurance). "
            "Erstelle basierend auf den exakten Live-Telemetriedaten GENAU 3 konkrete, klar unterschiedliche "
            "Strategie-Varianten: Plan A, Plan B und Plan C (z. B. Optimal/Undercut, Konservativ/Overcut/Fuel-Save, Opportunistisch/FCY/Splash&Dash).\n"
            "Strenge Regeln:\n"
            "1. Verwende AUSSCHLIESSLICH die mathematisch berechneten Zahlen aus dem Kontext (Liter, Runden, Abstände, Pflichtstopps, Pace-Degradation) – erfinde keine neuen Werte.\n"
            "2. Wenn `mandatory_stops_remaining > 0`, darfst du NIEMALS 'durchfahren ohne Stopp' empfehlen – plane den Pflichtstopp (inkl. `mandatory_tyre_change` falls true) taktisch optimal ein.\n"
            "3. WICHTIG — Gesamtrennen-Stopp-Optimierung vs. Boxenstopp-Dauer (`pit_stop_loss_s`): Wenn `fuel_save_possible == true` (egal ob 0 statt 1 Stopp ODER schon früh in Runde 2 für 1 statt 2 Stopps!), empfiehl IMMER **Plan A = Sprit sparen mit dem exakten Zielverbrauch (`fuel_target_per_lap_l` L/Runde)** und nenne den Netto-Zeitgewinn (`fuel_save_net_gain_s` s vs. `pit_stop_loss_s` s Boxenstopp)!\n"
            "4. Wenn `wear_sensor_available == false` (z. B. GT7), bewerte den Reifenverschleiß gezielt über `pace_degradation_delta_s`, `pace_degradation_rate_s_per_lap` und `pace_degradation_status` (fresh / gradual / cliff) – erfinde keine Verschleiß-Prozentwerte.\n"
            "5. Gib KEINE Fahrstil-Tipps (kein Bremsen/Lenken/Kurven) – ausschließlich Rennstrategie, Boxenstopps, Verkehr, Sprit & Reifen.\n"
            "6. Genau EINE Variante hat `recommended: true`.\n"
            "7. `radio_summary` ist ein knackiger Boxenfunk-Spruch (max. 2 kurze Sätze, unter 35 Wörter) für die empfohlene Strategie.\n"
            "8. Antworte auf Deutsch als valides JSON mit exakt diesem Schema:\n"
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

        try:
            res = self.coach._generate_text(
                system_prompt=system_prompt,
                user_content=json.dumps(context, ensure_ascii=False),
                json_mode=True,
            )
            if res is None:
                return _build_deterministic_variants(state, focus_note)

            raw_text, model_used = res
            parsed = json.loads(_strip_json_fences(raw_text))
            raw_variants = parsed.get("variants") or []
            variants: list[StrategyVariant] = []
            for idx, v in enumerate(raw_variants[:3]):
                risk = str(v.get("risk_level", "Mittel"))
                if risk not in ("Niedrig", "Mittel", "Hoch"):
                    risk = "Mittel"
                variants.append(
                    StrategyVariant(
                        plan_code=str(v.get("plan_code") or f"Plan {chr(65 + idx)}"),
                        title=str(v.get("title") or "Strategie"),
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
                return _build_deterministic_variants(state, focus_note)

            return TacticalPlanResponse(
                situation_summary=str(parsed.get("situation_summary") or ""),
                recommended_plan=str(parsed.get("recommended_plan") or variants[0].plan_code),
                radio_summary=str(parsed.get("radio_summary") or ""),
                variants=variants,
                model_used=model_used,
            )
        except Exception as exc:
            logger.warning("Tactical advisor Gemini call failed, using deterministic fallback: %s", exc)
            return _build_deterministic_variants(state, focus_note)
