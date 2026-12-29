from __future__ import annotations

import json
import logging
import time
from typing import Optional

import httpx

from app.config import AISettingsState, settings
from app.models import CornerAnalysis, LapComparisonResponse

logger = logging.getLogger(__name__)


def _format_lap_time(seconds: float) -> str:
    mins = int(seconds // 60)
    rem = seconds - mins * 60
    return f"{mins}:{rem:06.3f}"


def _build_compact_briefing(comp: LapComparisonResponse) -> dict:
    def serialize_corner(c: CornerAnalysis) -> dict:
        return {
            "name": c.name,
            "time_loss_s": c.time_loss_s,
            "brake_point_delta_m": c.brake_point_delta_m,
            "peak_brake_pct": c.peak_brake_pct,
            "ref_peak_brake_pct": c.ref_peak_brake_pct,
            "coasting_s": c.coasting_s,
            "ref_coasting_s": c.ref_coasting_s,
            "trail_brake_score": c.trail_brake_score,
            "ref_trail_brake_score": c.ref_trail_brake_score,
            "apex_speed_kmh": c.apex_speed_kmh,
            "ref_apex_speed_kmh": c.ref_apex_speed_kmh,
            "apex_gear": c.apex_gear,
            "ref_apex_gear": c.ref_apex_gear,
            "exit_speed_kmh": c.exit_speed_kmh,
            "ref_exit_speed_kmh": c.ref_exit_speed_kmh,
            "throttle_point_delta_m": c.throttle_point_delta_m,
            "abs_time_s": c.abs_time_s,
            "tc_time_s": c.tc_time_s,
            "issues": [f"{i.label}: {i.detail}" for i in c.issues],
        }

    sector_block = None
    if comp.sector_summary:
        sector_block = {
            "source": comp.sector_summary.sectors_source,
            "theoretical_best_s": comp.sector_summary.theoretical_best_s,
            "theoretical_gain_s": comp.sector_summary.theoretical_gain_s,
            "splits": [
                {
                    "sector": f"S{s.sector}",
                    "lap_s": s.lap_s,
                    "ref_s": s.ref_s,
                    "delta_s": s.delta_to_ref_s,
                    "status": s.status,
                }
                for s in comp.sector_summary.sectors
            ],
        }

    return {
        "simulator": comp.session.game,
        "track": comp.session.track_name,
        "car": comp.session.car_model,
        "is_self_analysis_of_pb": comp.lap.id == comp.reference_lap.id,
        "lap_number": comp.lap.lap_number,
        "lap_time": _format_lap_time(comp.lap.lap_time_s),
        "reference_lap_number": comp.reference_lap.lap_number,
        "reference_lap_time": _format_lap_time(comp.reference_lap.lap_time_s),
        "total_delta_s": comp.total_delta_s,
        "incident": (
            {"tag": comp.lap.incident_tag, "detail": comp.lap.incident_detail}
            if comp.lap.incident_tag
            else None
        ),
        "sectors": sector_block,
        "top_focus_corners": [serialize_corner(c) for c in comp.top_focus_corners],
        "notable_straights": [
            {
                "name": st.name,
                "length_m": st.length_m,
                "time_loss_s": st.time_loss_s,
                "top_speed_kmh": st.top_speed_kmh,
                "ref_top_speed_kmh": st.ref_top_speed_kmh,
                "avg_upshift_rpm": st.avg_upshift_rpm,
                "ref_avg_upshift_rpm": st.ref_avg_upshift_rpm,
                "cause": st.cause_label,
                "detail": st.cause_detail,
            }
            for st in comp.straights
            if st.cause_code != "clean" or abs(st.time_loss_s) >= 0.08
        ][:4],
        "other_corners_summary": [
            {"name": c.name, "time_loss_s": c.time_loss_s}
            for c in comp.corners
            if c.corner_index not in {fc.corner_index for fc in comp.top_focus_corners}
        ],
        "tyres": comp.tyre_summary.model_dump(),
    }


def _deterministic_fallback(comp: LapComparisonResponse) -> dict:
    st = settings.get_ai_settings()
    focus = comp.top_focus_corners[: st.pit_radio_max_focus_corners]
    delta_str = f"{comp.total_delta_s:+.2f}s"

    if comp.total_delta_s <= -0.05:
        headline = f"Starke Runde! {delta_str} schneller als Referenzrunde #{comp.reference_lap.lap_number}."
        radio = f"Runde {comp.lap.lap_number}: super Pace, {abs(comp.total_delta_s):.2f} Sekunden schneller als Referenz. Rhythmus halten!"
        md = (
            f"### Runden-Zusammenfassung\n"
            f"- **Runde {comp.lap.lap_number}:** `{_format_lap_time(comp.lap.lap_time_s)}` (**{delta_str}** vs. Runde {comp.reference_lap.lap_number})\n"
            f"- Du hast diese Runde sauber verbessert. Halte den Bremspunkt und den Exit-Rhythmus konstant.\n\n"
            f"### Reifen-Check\n- {comp.tyre_summary.trend_note}"
        )
        return {
            "headline": headline,
            "radio_script": radio,
            "detailed_markdown": md,
            "focus_corners": [c.name for c in focus],
            "model_used": "deterministic-fallback",
        }

    if not focus:
        headline = f"Runde {comp.lap.lap_number}: {delta_str} zur Referenzrunde."
        radio = f"Runde {comp.lap.lap_number} war {delta_str} zur Bestrunde. Sehr sauber und konstant."
        return {
            "headline": headline,
            "radio_script": radio,
            "detailed_markdown": f"### Analyse\nSehr ausgeglichene Runde ({delta_str}). Keine großen Ausreißer in einzelnen Kurven.",
            "focus_corners": [],
            "model_used": "deterministic-fallback",
        }

    focus_names = [c.name for c in focus]
    headline = f"{delta_str} vs. Ref – Größter Hebel: {' & '.join(focus_names)}"

    radio_parts: list[str] = []
    md_sections: list[str] = [
        f"### Runden-Überblick\n"
        f"- **Runde {comp.lap.lap_number}:** `{_format_lap_time(comp.lap.lap_time_s)}` (**{delta_str}** vs. Runde {comp.reference_lap.lap_number})\n"
        f"- **Fokus für die nächste Runde (Top {len(focus)} Hebel):** {', '.join(focus_names)}\n"
    ]

    for c in focus:
        top_issue = c.issues[0].detail if c.issues else f"{c.time_loss_s:+.2f}s Zeitverlust"
        radio_parts.append(f"in {c.name} ({c.time_loss_s:+.2f}s): {top_issue}")
        bullets = "\n".join(f"  - **{iss.label}:** {iss.detail}" for iss in c.issues[:3])
        if not bullets:
            bullets = f"  - **Apex-Speed:** {c.apex_speed_kmh} km/h vs. {c.ref_apex_speed_kmh} km/h Referenz"
        md_sections.append(
            f"#### {c.name} (`{c.time_loss_s:+.3f}s`)\n"
            f"{bullets}\n"
            f"  - **Exit-Speed:** {c.exit_speed_kmh} km/h (Ref: {c.ref_exit_speed_kmh} km/h)"
        )

    md_sections.append(f"### Reifen & Stint\n- {comp.tyre_summary.trend_note}")

    radio_script = f"Runde {comp.lap.lap_number}, {delta_str}. Fokus: " + "; ".join(radio_parts) + "."
    return {
        "headline": headline,
        "radio_script": radio_script,
        "detailed_markdown": "\n\n".join(md_sections),
        "focus_corners": focus_names,
        "model_used": "deterministic-fallback",
    }


def _strip_json_fences(raw: str) -> str:
    txt = raw.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


class GeminiCoachService:
    def _build_gemini_client(self, st: AISettingsState):
        api_key = st.ai_api_key.strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            return None
        try:
            from google import genai

            http_opts: dict[str, str] = {"api_version": st.ai_api_version or "v1beta"}
            if st.ai_base_url.strip():
                http_opts["base_url"] = st.ai_base_url.strip().rstrip("/")
            return genai.Client(api_key=api_key, http_options=http_opts)
        except Exception as exc:
            logger.warning("Could not initialize google-genai client: %s", exc)
            return None

    def _call_openai_compatible(
        self,
        st: AISettingsState,
        system_prompt: str,
        user_content: str,
        json_mode: bool = False,
    ) -> tuple[str, str]:
        base = (st.ai_base_url.strip() or "https://api.openai.com/v1").rstrip("/")
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if st.ai_api_key.strip():
            headers["Authorization"] = f"Bearer {st.ai_api_key.strip()}"

        payload: dict = {
            "model": st.ai_model,
            "temperature": 0.35,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return text.strip(), st.ai_model

    def _generate_text(
        self,
        system_prompt: str,
        user_content: str,
        json_mode: bool = False,
    ) -> Optional[tuple[str, str]]:
        st = settings.get_ai_settings()
        if not settings.has_valid_ai_key():
            return None

        if st.ai_provider == "openai_compatible":
            return self._call_openai_compatible(st, system_prompt, user_content, json_mode=json_mode)

        client = self._build_gemini_client(st)
        if client is None:
            return None

        from google.genai import types

        candidates = [
            st.ai_model,
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash-lite",
        ]
        seen: set[str] = set()
        models_to_try = [m for m in candidates if m and not (m in seen or seen.add(m))]

        last_err: Exception | None = None
        for model_name in models_to_try:
            try:
                cfg_kwargs: dict = {
                    "system_instruction": system_prompt,
                    "temperature": 0.35,
                }
                if json_mode:
                    cfg_kwargs["response_mime_type"] = "application/json"

                resp = client.models.generate_content(
                    model=model_name,
                    contents=user_content,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                return (resp.text or "").strip(), model_name
            except Exception as exc:
                last_err = exc
                logger.warning("Gemini request failed with model %s: %s", model_name, exc)

        if last_err:
            raise last_err
        return None

    def test_connection(self) -> dict:
        st = settings.get_ai_settings()
        t0 = time.perf_counter()
        try:
            res = self._generate_text(
                system_prompt="Antworte nur mit exakt: OK - Funk steht.",
                user_content="Funkcheck",
                json_mode=False,
            )
            ms = round((time.perf_counter() - t0) * 1000)
            if res is None:
                return {
                    "ok": False,
                    "provider": st.ai_provider,
                    "model": st.ai_model,
                    "latency_ms": ms,
                    "message": "Kein API-Key/Token konfiguriert.",
                }
            text, used_model = res
            return {
                "ok": True,
                "provider": st.ai_provider,
                "model": used_model,
                "latency_ms": ms,
                "message": f"Verbindung erfolgreich ({used_model}, {ms} ms): {text[:80]}",
            }
        except Exception as exc:
            ms = round((time.perf_counter() - t0) * 1000)
            return {
                "ok": False,
                "provider": st.ai_provider,
                "model": st.ai_model,
                "latency_ms": ms,
                "message": f"Verbindungsfehler: {exc}",
            }

    def generate_lap_debrief(self, comp: LapComparisonResponse) -> dict:
        briefing = _build_compact_briefing(comp)
        system_prompt = (
            "Du bist ein erfahrener GT3-/Motorsport-Renningenieur für einen Sim-Racer. "
            "Du analysierst ausschließlich die gelieferten, mathematisch exakten Telemetrie-Befunde – "
            "erfinde NIEMALS Zahlen, Kurven oder Kurvennamen, die nicht exakt in den Daten stehen.\n"
            "Strenge Regeln:\n"
            "1. Konzentriere dich ausschließlich auf die 1 bis 2 Problemstellen mit dem größten Zeit-Hebel.\n"
            "2. Verwende für Strecke und Kurven AUSSCHLIESSLICH die exakt im JSON genannten Bezeichnungen (z. B. `T4`, `T3 Remus`). "
            "Dichte niemals eigene, geratene oder fremde Namen (wie Nürburgring-/Spitznamen) hinzu.\n"
            "3. Falls `is_self_analysis_of_pb` true ist, analysiert der Fahrer seine eigene Bestrunde ohne schnellere Referenz: "
            "bewerte dann gezielt die absoluten Fahrtechnik-Potenziale (Coasting, Trail-Braking-Score, ABS/TC-Eingriffe), "
            "um die eigene PB weiter zu knacken, und weise ggf. darauf hin, dass man auch eine schnellere Referenzrunde importieren kann.\n"
            "4. Das Feld `radio_script` ist für den Boxenfunk direkt nach Zieldurchfahrt: "
            "MAXIMAL 2 kurze, knackige Sätze (unter 40 Wörter), direkt umsetzbar, kein Smalltalk, keine Floskeln.\n"
            "5. Das Feld `detailed_markdown` ist für das Analyse-Dashboard nach dem Stint: "
            "strukturiert, prägnant, mit konkreten Metern/km/h/Sekunden aus den Daten und einer klaren Übungsanweisung für die nächste Runde.\n"
            "6. Antworte auf Deutsch als valides JSON mit den Feldern: "
            "`headline` (string), `radio_script` (string), `detailed_markdown` (string), `focus_corners` (array of strings)."
        )

        try:
            res = self._generate_text(
                system_prompt=system_prompt,
                user_content=json.dumps(briefing, ensure_ascii=False),
                json_mode=True,
            )
            if res is None:
                return _deterministic_fallback(comp)

            raw_text, model_used = res
            parsed = json.loads(_strip_json_fences(raw_text))
            return {
                "headline": str(parsed.get("headline", "")).strip() or f"Runde {comp.lap.lap_number} Analyse",
                "radio_script": str(parsed.get("radio_script", "")).strip(),
                "detailed_markdown": str(parsed.get("detailed_markdown", "")).strip(),
                "focus_corners": list(parsed.get("focus_corners", [c.name for c in comp.top_focus_corners])),
                "model_used": model_used,
            }
        except Exception as exc:
            logger.warning("AI debrief failed, using deterministic fallback: %s", exc)
            return _deterministic_fallback(comp)

    def answer_question(
        self,
        comp: LapComparisonResponse,
        question: str,
        history: list[dict[str, str]],
    ) -> tuple[str, str]:
        if not settings.has_valid_ai_key():
            fallback = _deterministic_fallback(comp)
            return (
                "KI-API ist noch nicht konfiguriert (oben rechts über „KI & Funk Einstellungen“ einrichten). "
                f"Basierend auf der lokalen Telemetrie-Analyse gilt für diese Runde:\n\n{fallback['detailed_markdown']}",
                "deterministic-fallback",
            )

        briefing = _build_compact_briefing(comp)
        system_prompt = (
            "Du bist ein präziser Motorsport-Renningenieur im Post-Stint-Debriefing. "
            "Beantworte die Frage des Fahrers kurz, konkret und ausschließlich auf Basis der folgenden Telemetriedaten. "
            "Verwende ausschließlich die exakt angegebenen Strecken- und Kurvennamen – erfinde niemals fremde Namen. "
            "Nenne konkrete Werte (Meter, km/h, Sekunden) und gib klare Fahrtechnik-Tipps auf Deutsch.\n\n"
            f"TELEMETRIE-KONTEXT:\n{json.dumps(briefing, ensure_ascii=False)}"
        )

        convo_lines = []
        for turn in history[-6:]:
            role = "Fahrer" if turn.get("role") == "user" else "Renningenieur"
            convo_lines.append(f"{role}: {turn.get('content', '')}")
        convo_lines.append(f"Fahrer: {question}")

        try:
            res = self._generate_text(
                system_prompt=system_prompt,
                user_content="\n".join(convo_lines),
                json_mode=False,
            )
            if res is None:
                return "Keine KI-Verbindung konfiguriert.", "deterministic-fallback"
            return res
        except Exception as exc:
            logger.warning("AI chat failed: %s", exc)
            return f"Fehler bei der KI-Anfrage: {exc}", "error"
