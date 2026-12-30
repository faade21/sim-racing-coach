from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from app.analysis.corner_detector import CornerSegment, detect_corners
from app.analysis.lovely_track_data import LovelyTrackData, lookup_lovely_track_data
from app.analysis.sector_incident_analyzer import build_sector_summary
from app.analysis.trace_alignment import align_lap_spatially_to_reference
from app.config import settings
from app.models import (
    CornerAnalysis,
    CornerIssue,
    LapComparisonResponse,
    LapSummary,
    SessionSummary,
    StraightAnalysis,
    TraceSeries,
    TyreStintSummary,
)


def _first_threshold_dist(dist: np.ndarray, values: np.ndarray, threshold: float) -> Optional[float]:
    hits = np.where(values >= threshold)[0]
    if len(hits) == 0:
        return None
    return float(dist[int(hits[0])])


def _compute_coasting_s(time_arr: np.ndarray, brake: np.ndarray, throttle: np.ndarray) -> float:
    if len(time_arr) < 2:
        return 0.0
    dt = np.diff(time_arr)
    coasting_mask = (brake[:-1] < 5.0) & (throttle[:-1] < 8.0)
    return float(np.sum(np.clip(dt[coasting_mask], 0.0, 1.0)))


def _compute_flag_time_s(time_arr: np.ndarray, flags: np.ndarray) -> float:
    if len(time_arr) < 2:
        return 0.0
    dt = np.diff(time_arr)
    mask = flags[:-1] > 0
    return float(np.sum(np.clip(dt[mask], 0.0, 1.0)))


def _compute_trail_brake_score(brake: np.ndarray, apex_rel_idx: int) -> float:
    """
    Scores trail-braking smoothness (0..100) from peak brake point toward the apex.
    Higher score = gradual progressive pressure release into the apex.
    Lower score = abrupt step drop off the brake well before the apex.
    """
    pre = brake[: max(apex_rel_idx + 1, 1)]
    if len(pre) < 6:
        return 100.0
    peak_val = float(np.max(pre))
    if peak_val < 25.0:
        return 100.0

    peak_idx = int(np.argmax(pre))
    tail = pre[peak_idx:]
    if len(tail) < 4:
        return 60.0

    # Measure fraction of the peak->apex distance that carries meaningful progressive brake pressure (5%..85% of peak)
    modulating = np.sum((tail >= 5.0) & (tail <= peak_val * 0.85))
    mod_ratio = modulating / max(len(tail), 1)

    # Penalize sharp single-step drops (>35% drop in one 2m step)
    drops = -np.diff(tail)
    max_drop = float(np.max(drops)) if len(drops) else 0.0
    sharp_penalty = max(0.0, (max_drop - 22.0) * 1.4)

    # Ideal trail-braking modulation covers ~35%-65% of the peak-to-apex span
    coverage_score = min(100.0, (mod_ratio / 0.45) * 100.0)
    return round(float(np.clip(coverage_score - sharp_penalty, 0.0, 100.0)), 1)


def _diagnose_corner_issues(
    *,
    is_self_analysis: bool,
    time_loss_s: float,
    brake_delta_m: Optional[float],
    coasting_s: float,
    ref_coasting_s: float,
    trail_score: float,
    ref_trail_score: float,
    peak_brake: float,
    apex_speed: float,
    ref_apex_speed: float,
    throttle_delta_m: Optional[float],
    abs_time_s: float,
    tc_time_s: float,
    apex_gear: int = 0,
    ref_apex_gear: int = 0,
    exit_speed: float = 0.0,
    ref_exit_speed: float = 0.0,
    lang: str = "en",
) -> list[CornerIssue]:
    is_de = lang == "de"
    issues: list[CornerIssue] = []

    if not is_self_analysis:
        if brake_delta_m is not None and brake_delta_m <= -6.0:
            sev = "high" if brake_delta_m <= -10.0 else "medium"
            issues.append(
                CornerIssue(
                    code="EARLY_BRAKE",
                    label="Zu früh gebremst" if is_de else "Braked too early",
                    severity=sev,
                    detail=(
                        f"Bremspunkt {abs(brake_delta_m):.0f} m früher als in der Referenzrunde"
                        if is_de
                        else f"Braking point {abs(brake_delta_m):.0f} m earlier than reference lap"
                    ),
                    metric_value=round(brake_delta_m, 1),
                    unit="m",
                )
            )
        elif brake_delta_m is not None and brake_delta_m >= 6.0 and apex_speed < ref_apex_speed - 2.5:
            issues.append(
                CornerIssue(
                    code="LATE_BRAKE_OVERSHOOT",
                    label="Überbremst / zu spät gebremst" if is_de else "Late braking / overshoot",
                    severity="high",
                    detail=(
                        f"{brake_delta_m:.0f} m später gebremst, dadurch {ref_apex_speed - apex_speed:.1f} km/h langsamer am Apex"
                        if is_de
                        else f"Braked {brake_delta_m:.0f} m later, losing {ref_apex_speed - apex_speed:.1f} km/h at the apex"
                    ),
                    metric_value=round(brake_delta_m, 1),
                    unit="m",
                )
            )

    # Coasting: flag relative increase OR absolute bad habit (>0.32s) even on own PB!
    if (coasting_s >= 0.25 and (coasting_s - ref_coasting_s) >= 0.12) or (is_self_analysis and coasting_s >= 0.30):
        sev = "high" if coasting_s >= 0.45 else "medium"
        if is_de:
            detail = (
                f"{coasting_s:.2f} s absolutes Rollen (weder Gas noch Bremse) – direkter Zeitgewinn durch flüssigeren Übergang"
                if is_self_analysis
                else f"{coasting_s:.2f} s weder Gas noch Bremse (Ref: {ref_coasting_s:.2f} s)"
            )
        else:
            detail = (
                f"{coasting_s:.2f} s off both pedals (coasting) — immediate gain from a smoother transition"
                if is_self_analysis
                else f"{coasting_s:.2f} s off throttle & brake (Ref: {ref_coasting_s:.2f} s)"
            )
        issues.append(
            CornerIssue(
                code="EXCESS_COASTING",
                label="Zu langes Rollen (Coasting)" if is_de else "Excessive coasting",
                severity=sev,
                detail=detail,
                metric_value=round(coasting_s, 2),
                unit="s",
            )
        )

    # Trail-braking: relative drop OR absolute abrupt release (<52/100) in heavy braking zone
    if peak_brake >= 40.0 and (
        (not is_self_analysis and (ref_trail_score - trail_score) >= 15.0)
        or (is_self_analysis and peak_brake >= 55.0 and trail_score < 52.0)
    ):
        if is_de:
            tb_detail = (
                f"Trail-Braking-Score {trail_score:.0f}/100 – Bremse sanfter in den Scheitel hineinlösen"
                if is_self_analysis
                else f"Trail-Braking-Score {trail_score:.0f}/100 (Ref: {ref_trail_score:.0f}/100) – sanfter in den Scheitel hineinlösen"
            )
        else:
            tb_detail = (
                f"Trail-braking score {trail_score:.0f}/100 — bleed brake pressure more smoothly to the apex"
                if is_self_analysis
                else f"Trail-braking score {trail_score:.0f}/100 (Ref: {ref_trail_score:.0f}/100) — release brake more progressively into apex"
            )
        issues.append(
            CornerIssue(
                code="POOR_TRAIL_BRAKE",
                label="Bremse zu abrupt gelöst" if is_de else "Abrupt brake release",
                severity="medium",
                detail=tb_detail,
                metric_value=round(trail_score, 1),
                unit="pts",
            )
        )

    if not is_self_analysis and (ref_apex_speed - apex_speed) >= 3.0:
        sev = "high" if (ref_apex_speed - apex_speed) >= 5.0 else "medium"
        issues.append(
            CornerIssue(
                code="LOW_APEX_SPEED",
                label="Niedrige Apex-Geschwindigkeit" if is_de else "Low apex speed",
                severity=sev,
                detail=(
                    f"{ref_apex_speed - apex_speed:.1f} km/h weniger Minimum-Speed am Scheitelpunkt"
                    if is_de
                    else f"{ref_apex_speed - apex_speed:.1f} km/h lower minimum speed at the apex"
                ),
                metric_value=round(apex_speed - ref_apex_speed, 1),
                unit="km/h",
            )
        )

    if not is_self_analysis and throttle_delta_m is not None and throttle_delta_m >= 7.0:
        sev = "high" if throttle_delta_m >= 12.0 else "medium"
        issues.append(
            CornerIssue(
                code="LATE_THROTTLE",
                label="Späte Gasannahme am Exit" if is_de else "Late throttle application",
                severity=sev,
                detail=(
                    f"Gasannahme {throttle_delta_m:.0f} m später als in der Referenzrunde"
                    if is_de
                    else f"Throttle applied {throttle_delta_m:.0f} m later than reference lap"
                ),
                metric_value=round(throttle_delta_m, 1),
                unit="m",
            )
        )

    if abs_time_s >= 0.25:
        issues.append(
            CornerIssue(
                code="ABS_INTERVENTION",
                label="Langer ABS-Eingriff" if is_de else "Extended ABS intervention",
                severity="medium",
                detail=(
                    f"ABS {abs_time_s:.2f} s aktiv – Bremsdruck etwas feiner dosieren"
                    if is_de
                    else f"ABS active for {abs_time_s:.2f} s — modulate peak brake pressure slightly"
                ),
                metric_value=round(abs_time_s, 2),
                unit="s",
            )
        )

    if tc_time_s >= 0.20:
        issues.append(
            CornerIssue(
                code="TC_INTERVENTION",
                label="Traktionskontrolle bremst Exit" if is_de else "TC cutting exit drive",
                severity="medium",
                detail=(
                    f"TC {tc_time_s:.2f} s aktiv – Auto gerader stellen vor Vollgas"
                    if is_de
                    else f"TC active for {tc_time_s:.2f} s — unwind steering earlier before full throttle"
                ),
                metric_value=round(tc_time_s, 2),
                unit="s",
            )
        )

    if (
        not is_self_analysis
        and apex_gear > 0
        and ref_apex_gear > 0
        and apex_gear != ref_apex_gear
        and (time_loss_s >= 0.07 or (ref_exit_speed - exit_speed) >= 2.5)
    ):
        if apex_gear > ref_apex_gear:
            issues.append(
                CornerIssue(
                    code="GEAR_TOO_HIGH",
                    label=(
                        f"Zu hoher Gang ({apex_gear}. statt {ref_apex_gear}.)"
                        if is_de
                        else f"Gear too high (G{apex_gear} vs G{ref_apex_gear})"
                    ),
                    severity="medium",
                    detail=(
                        f"Apex im {apex_gear}. statt {ref_apex_gear}. Gang – Exit {exit_speed:.0f} vs. {ref_exit_speed:.0f} km/h (fehlendes Drehmoment)"
                        if is_de
                        else f"Apex in gear {apex_gear} instead of {ref_apex_gear} — exit {exit_speed:.0f} vs {ref_exit_speed:.0f} km/h (lacking drive)"
                    ),
                    metric_value=float(apex_gear - ref_apex_gear),
                    unit="G",
                )
            )
        else:
            issues.append(
                CornerIssue(
                    code="GEAR_TOO_LOW",
                    label=(
                        f"Zu tief geschaltet ({apex_gear}. statt {ref_apex_gear}.)"
                        if is_de
                        else f"Gear too low (G{apex_gear} vs G{ref_apex_gear})"
                    ),
                    severity="low",
                    detail=(
                        f"Apex im {apex_gear}. statt {ref_apex_gear}. Gang – prüfe unruhiges Heck/Zusatzschaltvorgang"
                        if is_de
                        else f"Apex in gear {apex_gear} instead of {ref_apex_gear} — check rear stability / extra shift"
                    ),
                    metric_value=float(apex_gear - ref_apex_gear),
                    unit="G",
                )
            )

    # Sort highest severity first
    sev_order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda x: sev_order.get(x.severity, 3))
    return issues


def _avg_upshift_rpm(gear: np.ndarray, rpm: np.ndarray, throttle: np.ndarray) -> Optional[float]:
    if len(gear) < 5 or len(rpm) != len(gear):
        return None
    if float(np.max(rpm)) < 500.0:
        return None
    shift_rpms: list[float] = []
    for i in range(1, len(gear)):
        if gear[i] > gear[i - 1] and gear[i - 1] >= 1 and throttle[i - 1] >= 65.0 and rpm[i - 1] >= 1500.0:
            # Peak RPM just before the upshift (look back up to 3 samples = 6m)
            lo = max(0, i - 3)
            peak = float(np.max(rpm[lo:i]))
            if peak >= 2000.0:
                shift_rpms.append(peak)
    if not shift_rpms:
        return None
    return round(float(np.mean(shift_rpms)), 0)


def _analyze_straights(
    *,
    dist: np.ndarray,
    delta_s: np.ndarray,
    lap_df: pd.DataFrame,
    ref_df: pd.DataFrame,
    corners_seg: list[CornerSegment],
    is_self_analysis: bool,
    official_track: Optional[LovelyTrackData] = None,
    lang: str = "en",
) -> list[StraightAnalysis]:
    """
    Analyzes long full-throttle straights (>= 260m) between corners to distinguish:
    - Exit carry-over loss (entered straight slower)
    - Throttle lift on straight
    - Shift RPM difference (early/late upshifts)
    - Pure top-speed / aero drag / slipstream loss
    """
    if len(dist) < 50:
        return []

    is_de = lang == "de"
    l_speed = lap_df["speed_kmh"].to_numpy(dtype=np.float64)
    r_speed = ref_df["speed_kmh"].to_numpy(dtype=np.float64)
    l_throt = lap_df["throttle"].to_numpy(dtype=np.float64)
    r_throt = ref_df["throttle"].to_numpy(dtype=np.float64)
    l_gear = lap_df["gear_num"].to_numpy(dtype=int)
    r_gear = ref_df["gear_num"].to_numpy(dtype=int)
    l_rpm = lap_df["rpms"].to_numpy(dtype=np.float64) if "rpms" in lap_df.columns else np.zeros(len(dist))
    r_rpm = ref_df["rpms"].to_numpy(dtype=np.float64) if "rpms" in ref_df.columns else np.zeros(len(dist))

    candidates: list[tuple[int, int, str]] = []
    if corners_seg:
        # Start/Finish straight leading into Corner 1
        if corners_seg[0].start_idx > 20 and (dist[corners_seg[0].start_idx] - dist[0]) >= 260.0:
            sf_lbl = "Start/Ziel" if is_de else "Start/Finish"
            candidates.append((0, corners_seg[0].start_idx, f"{sf_lbl} → {corners_seg[0].name}"))
        # Inter-corner straights
        for i in range(len(corners_seg) - 1):
            s_idx = corners_seg[i].end_idx
            e_idx = corners_seg[i + 1].start_idx
            if e_idx > s_idx + 20 and (dist[e_idx] - dist[s_idx]) >= 260.0:
                candidates.append((s_idx, e_idx, f"{corners_seg[i].name} → {corners_seg[i + 1].name}"))
        # Final straight after last corner to Start/Finish
        last_e = corners_seg[-1].end_idx
        if len(dist) - 1 > last_e + 20 and (dist[-1] - dist[last_e]) >= 260.0:
            fin_lbl = "Ziel" if is_de else "Finish"
            candidates.append((last_e, len(dist) - 1, f"{corners_seg[-1].name} → {fin_lbl}"))

    results: list[StraightAnalysis] = []
    total_dist = max(float(dist[-1]), 1.0)
    for idx_1, (s, e, name) in enumerate(candidates, start=1):
        sl = slice(s, e + 1)
        length_m = float(dist[e] - dist[s])
        # Use official named straight (e.g. "Kemmel Straight") when it overlaps this segment
        if official_track and official_track.straights:
            mid_pct = (0.5 * (float(dist[s]) + float(dist[e]))) / total_dist
            for st in official_track.straights:
                if st.start_pct <= st.end_pct:
                    if st.start_pct - 0.03 <= mid_pct <= st.end_pct + 0.03:
                        name = st.name
                        break
                else:
                    if mid_pct >= st.start_pct - 0.03 or mid_pct <= st.end_pct + 0.03:
                        name = st.name
                        break
        # Only count genuine acceleration/straight segments (at least 60% full throttle on ref)
        r_full_pct = float(np.mean(r_throt[sl] >= 92.0) * 100.0)
        if r_full_pct < 55.0:
            continue
        l_full_pct = float(np.mean(l_throt[sl] >= 92.0) * 100.0)
        t_loss = float(delta_s[e] - delta_s[s])

        l_entry_v = float(l_speed[s])
        r_entry_v = float(r_speed[s])
        l_top_v = float(np.max(l_speed[sl]))
        r_top_v = float(np.max(r_speed[sl]))
        top_delta = l_top_v - r_top_v
        entry_delta = l_entry_v - r_entry_v

        l_shift = _avg_upshift_rpm(l_gear[sl], l_rpm[sl], l_throt[sl])
        r_shift = _avg_upshift_rpm(r_gear[sl], r_rpm[sl], r_throt[sl])
        shift_delta = round(l_shift - r_shift, 0) if (l_shift is not None and r_shift is not None) else None

        cause_code = "clean"
        cause_label = "Sauber" if is_de else "Clean"
        cause_detail = (
            f"Topspeed {l_top_v:.0f} km/h (Ref: {r_top_v:.0f} km/h)"
            if is_de
            else f"Top speed {l_top_v:.0f} km/h (Ref: {r_top_v:.0f} km/h)"
        )

        if not is_self_analysis:
            if (r_full_pct - l_full_pct) >= 5.0 and t_loss >= 0.04:
                cause_code = "throttle_lift"
                cause_label = "Gas gelupft" if is_de else "Throttle lift"
                cause_detail = (
                    f"Nur {l_full_pct:.0f}% Vollgas auf der Geraden (Ref: {r_full_pct:.0f}%) → {t_loss:+.2f}s"
                    if is_de
                    else f"Only {l_full_pct:.0f}% full throttle on straight (Ref: {r_full_pct:.0f}%) → {t_loss:+.2f}s"
                )
            elif entry_delta <= -3.0 and t_loss >= 0.05:
                cause_code = "exit_carry"
                cause_label = "Exit-Mitnahme" if is_de else "Exit carry-over"
                cause_detail = (
                    f"Schon {abs(entry_delta):.1f} km/h langsamer am Kurvenausgang → zieht sich über {length_m:.0f} m ({t_loss:+.2f}s)"
                    if is_de
                    else f"Entered straight {abs(entry_delta):.1f} km/h slower from corner exit → compounds over {length_m:.0f} m ({t_loss:+.2f}s)"
                )
            elif shift_delta is not None and abs(shift_delta) >= 250.0 and t_loss >= 0.05:
                cause_code = "shift_rpm"
                if is_de:
                    direction = "früher" if shift_delta < 0 else "später"
                    cause_label = f"Schalt-RPM ({shift_delta:+.0f})"
                    cause_detail = f"Ø {abs(shift_delta):.0f} RPM {direction} hochgeschaltet ({l_shift:.0f} vs. {r_shift:.0f} RPM) → {t_loss:+.2f}s"
                else:
                    direction = "earlier" if shift_delta < 0 else "later"
                    cause_label = f"Shift RPM ({shift_delta:+.0f})"
                    cause_detail = f"Upshifted Ø {abs(shift_delta):.0f} RPM {direction} ({l_shift:.0f} vs {r_shift:.0f} RPM) → {t_loss:+.2f}s"
            elif top_delta <= -2.5 and t_loss >= 0.05:
                cause_code = "top_speed_drag"
                cause_label = "Topspeed / Aero" if is_de else "Top speed / Aero"
                cause_detail = (
                    f"Trotz gutem Exit {abs(top_delta):.1f} km/h weniger Vmax ({l_top_v:.0f} vs. {r_top_v:.0f} km/h) – Flügel, Fuel-Map oder Windschatten prüfen"
                    if is_de
                    else f"Despite good exit, {abs(top_delta):.1f} km/h lower Vmax ({l_top_v:.0f} vs {r_top_v:.0f} km/h) — check wing, fuel map, or draft"
                )
        elif l_full_pct < 85.0:
            cause_code = "throttle_lift"
            cause_label = "Unruhiges Vollgas" if is_de else "Inconsistent full throttle"
            cause_detail = (
                f"Nur {l_full_pct:.0f}% Vollgas auf {length_m:.0f} m Gerade"
                if is_de
                else f"Only {l_full_pct:.0f}% full throttle over {length_m:.0f} m straight"
            )

        results.append(
            StraightAnalysis(
                straight_index=idx_1,
                name=name,
                start_m=round(float(dist[s]), 1),
                end_m=round(float(dist[e]), 1),
                length_m=round(length_m, 0),
                time_loss_s=round(t_loss, 3),
                entry_speed_kmh=round(l_entry_v, 1),
                ref_entry_speed_kmh=round(r_entry_v, 1),
                top_speed_kmh=round(l_top_v, 1),
                ref_top_speed_kmh=round(r_top_v, 1),
                top_speed_delta_kmh=round(top_delta, 1),
                full_throttle_pct=round(l_full_pct, 1),
                ref_full_throttle_pct=round(r_full_pct, 1),
                avg_upshift_rpm=l_shift,
                ref_avg_upshift_rpm=r_shift,
                upshift_rpm_delta=shift_delta,
                cause_code=cause_code,
                cause_label=cause_label,
                cause_detail=cause_detail,
            )
        )

    return results


def _align_to_reference_grid(lap_df: pd.DataFrame, ref_df: pd.DataFrame) -> pd.DataFrame:
    if len(lap_df) == len(ref_df) and np.allclose(lap_df["dist_m"].to_numpy(), ref_df["dist_m"].to_numpy()):
        return lap_df
    ref_dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    lap_dist = lap_df["dist_m"].to_numpy(dtype=np.float64)
    aligned = {"dist_m": ref_dist}
    for col in lap_df.columns:
        if col == "dist_m":
            continue
        vals = lap_df[col].to_numpy(dtype=np.float64)
        interp_vals = np.interp(ref_dist, lap_dist, vals)
        if col in ("gear_num", "abs_active", "tc_active"):
            aligned[col] = np.rint(interp_vals).astype(int)
        else:
            aligned[col] = interp_vals
    return pd.DataFrame(aligned)


def analyze_lap_comparison(
    *,
    session: SessionSummary,
    lap: LapSummary,
    reference_lap: LapSummary,
    lap_df: pd.DataFrame,
    ref_df: pd.DataFrame,
    max_focus_corners: int = 2,
    session_laps: Optional[list[LapSummary]] = None,
    lang: Optional[str] = None,
) -> LapComparisonResponse:
    eff_lang = settings.get_language(lang)
    is_de = eff_lang == "de"
    lap_df, ref_df = align_lap_spatially_to_reference(lap_df, ref_df)

    dist = ref_df["dist_m"].to_numpy(dtype=np.float64)
    lap_t = lap_df["lap_time_s"].to_numpy(dtype=np.float64)
    ref_t = ref_df["lap_time_s"].to_numpy(dtype=np.float64)
    delta_s = lap_t - ref_t

    is_self_analysis = lap.id == reference_lap.id

    corners_seg: list[CornerSegment] = detect_corners(
        ref_df,
        track_id=session.track_id,
        track_name=session.track_name,
        game=session.game,
    )
    official_track = lookup_lovely_track_data(
        game=session.game,
        track_id=session.track_id,
        track_name=session.track_name,
        track_length_m=float(dist[-1]) if len(dist) else 0.0,
        allow_network=False,
    )
    corner_results: list[CornerAnalysis] = []

    for seg in corners_seg:
        s, a, e = seg.start_idx, seg.apex_idx, seg.end_idx
        sl = slice(s, e + 1)

        d_slice = dist[sl]
        l_speed = lap_df["speed_kmh"].to_numpy()[sl]
        r_speed = ref_df["speed_kmh"].to_numpy()[sl]
        l_brake = lap_df["brake"].to_numpy()[sl]
        r_brake = ref_df["brake"].to_numpy()[sl]
        l_throt = lap_df["throttle"].to_numpy()[sl]
        r_throt = ref_df["throttle"].to_numpy()[sl]
        l_time = lap_t[sl]
        r_time = ref_t[sl]
        l_abs = lap_df["abs_active"].to_numpy()[sl]
        l_tc = lap_df["tc_active"].to_numpy()[sl]
        l_gear = lap_df["gear_num"].to_numpy()[sl]
        r_gear = ref_df["gear_num"].to_numpy()[sl]
        l_rpm = lap_df["rpms"].to_numpy()[sl] if "rpms" in lap_df.columns else np.zeros(len(d_slice))
        r_rpm = ref_df["rpms"].to_numpy()[sl] if "rpms" in ref_df.columns else np.zeros(len(d_slice))

        apex_rel = max(0, min(len(d_slice) - 1, a - s))
        time_loss = float(delta_s[e] - delta_s[s])

        l_brake_m = _first_threshold_dist(d_slice[: apex_rel + 1], l_brake[: apex_rel + 1], 8.0)
        r_brake_m = _first_threshold_dist(d_slice[: apex_rel + 1], r_brake[: apex_rel + 1], 8.0)
        brake_delta_m = (l_brake_m - r_brake_m) if (l_brake_m is not None and r_brake_m is not None) else None

        l_throt_m = _first_threshold_dist(d_slice[apex_rel:], l_throt[apex_rel:], 25.0)
        r_throt_m = _first_threshold_dist(d_slice[apex_rel:], r_throt[apex_rel:], 25.0)
        throt_delta_m = (l_throt_m - r_throt_m) if (l_throt_m is not None and r_throt_m is not None) else None

        l_coast = _compute_coasting_s(l_time, l_brake, l_throt)
        r_coast = _compute_coasting_s(r_time, r_brake, r_throt)
        l_trail = _compute_trail_brake_score(l_brake, apex_rel)
        r_trail = _compute_trail_brake_score(r_brake, apex_rel)
        l_abs_s = _compute_flag_time_s(l_time, l_abs)
        l_tc_s = _compute_flag_time_s(l_time, l_tc)

        l_apex_idx = int(np.argmin(l_speed))
        r_apex_idx = int(np.argmin(r_speed))
        l_apex_v = float(l_speed[l_apex_idx])
        r_apex_v = float(r_speed[r_apex_idx])
        l_apex_gear = int(l_gear[l_apex_idx]) if len(l_gear) else 0
        r_apex_gear = int(r_gear[r_apex_idx]) if len(r_gear) else 0
        l_min_rpm = float(l_rpm[l_apex_idx]) if len(l_rpm) else 0.0
        r_min_rpm = float(r_rpm[r_apex_idx]) if len(r_rpm) else 0.0
        l_exit_v = float(l_speed[-1])
        r_exit_v = float(r_speed[-1])
        peak_b = float(np.max(l_brake))
        r_peak_b = float(np.max(r_brake))

        issues = _diagnose_corner_issues(
            is_self_analysis=is_self_analysis,
            time_loss_s=time_loss,
            brake_delta_m=brake_delta_m,
            coasting_s=l_coast,
            ref_coasting_s=r_coast,
            trail_score=l_trail,
            ref_trail_score=r_trail,
            peak_brake=peak_b,
            apex_speed=l_apex_v,
            ref_apex_speed=r_apex_v,
            throttle_delta_m=throt_delta_m,
            abs_time_s=l_abs_s,
            tc_time_s=l_tc_s,
            apex_gear=l_apex_gear,
            ref_apex_gear=r_apex_gear,
            exit_speed=l_exit_v,
            ref_exit_speed=r_exit_v,
            lang=eff_lang,
        )

        corner_results.append(
            CornerAnalysis(
                corner_index=seg.corner_index,
                name=seg.name,
                start_m=seg.start_m,
                apex_m=seg.apex_m,
                end_m=seg.end_m,
                time_loss_s=round(time_loss, 3),
                entry_speed_kmh=round(float(l_speed[0]), 1),
                ref_entry_speed_kmh=round(float(r_speed[0]), 1),
                apex_speed_kmh=round(l_apex_v, 1),
                ref_apex_speed_kmh=round(r_apex_v, 1),
                exit_speed_kmh=round(l_exit_v, 1),
                ref_exit_speed_kmh=round(r_exit_v, 1),
                brake_point_m=round(l_brake_m, 1) if l_brake_m is not None else None,
                ref_brake_point_m=round(r_brake_m, 1) if r_brake_m is not None else None,
                brake_point_delta_m=round(brake_delta_m, 1) if brake_delta_m is not None else None,
                peak_brake_pct=round(peak_b, 1),
                ref_peak_brake_pct=round(r_peak_b, 1),
                coasting_s=round(l_coast, 2),
                ref_coasting_s=round(r_coast, 2),
                trail_brake_score=l_trail,
                ref_trail_brake_score=r_trail,
                throttle_point_delta_m=round(throt_delta_m, 1) if throt_delta_m is not None else None,
                abs_time_s=round(l_abs_s, 2),
                tc_time_s=round(l_tc_s, 2),
                apex_gear=l_apex_gear,
                ref_apex_gear=r_apex_gear,
                min_rpm=round(l_min_rpm, 0),
                ref_min_rpm=round(r_min_rpm, 0),
                issues=issues,
            )
        )

    # Top 1-2 focus corners:
    # - In normal comparison: ranked by biggest time loss leverage
    # - In PB Self-Analysis (lap == ref): ranked by absolute technique defects (coasting, ABS/TC, trail-brake)
    if is_self_analysis:
        def _technique_penalty(c: CornerAnalysis) -> float:
            return (
                c.coasting_s * 3.0
                + c.abs_time_s * 2.0
                + c.tc_time_s * 2.0
                + (max(0.0, 75.0 - c.trail_brake_score) / 100.0 if c.peak_brake_pct >= 50.0 else 0.0)
                + len(c.issues) * 0.5
            )
        ranked = sorted(corner_results, key=_technique_penalty, reverse=True)
        top_focus = [c for c in ranked if _technique_penalty(c) > 0.25][:max_focus_corners]
        if not top_focus and ranked:
            top_focus = ranked[:1]
    else:
        ranked = sorted(corner_results, key=lambda c: c.time_loss_s, reverse=True)
        top_focus = [c for c in ranked if c.time_loss_s >= 0.05][:max_focus_corners]
        if not top_focus and ranked:
            top_focus = ranked[:1]

    # Tyre summary
    fl = float(lap_df["tyre_temp_fl"].mean())
    fr = float(lap_df["tyre_temp_fr"].mean())
    rl = float(lap_df["tyre_temp_rl"].mean())
    rr = float(lap_df["tyre_temp_rr"].mean())
    if is_de:
        tyre_map = {"Vorne Links (FL)": fl, "Vorne Rechts (FR)": fr, "Hinten Links (RL)": rl, "Hinten Rechts (RR)": rr}
    else:
        tyre_map = {"Front Left (FL)": fl, "Front Right (FR)": fr, "Rear Left (RL)": rl, "Rear Right (RR)": rr}
    hottest = max(tyre_map, key=tyre_map.get)
    spread = max(tyre_map.values()) - min(tyre_map.values())
    if max(tyre_map.values()) < 5.0:
        trend_note = (
            "Keine Reifentemperaturdaten für diese Session verfügbar."
            if is_de
            else "No tyre temperature data available for this session."
        )
    elif max(tyre_map.values()) > 98.0:
        trend_note = (
            f"{hottest} läuft heiß ({tyre_map[hottest]:.1f} °C) – auf Überhitzen am Kurveneingang achten."
            if is_de
            else f"{hottest} running hot ({tyre_map[hottest]:.1f} °C) — watch for overheating on entry."
        )
    elif spread > 8.0:
        trend_note = (
            f"{hottest} deutlich wärmer als restliche Reifen (+{spread:.1f} °C Spread)."
            if is_de
            else f"{hottest} significantly hotter than other tyres (+{spread:.1f} °C spread)."
        )
    else:
        trend_note = (
            "Reifentemperaturen gut ausbalanciert im optimalen Arbeitsfenster."
            if is_de
            else "Tyre temperatures well balanced within the optimal operating window."
        )

    tyre_summary = TyreStintSummary(
        fl_avg_c=round(fl, 1),
        fr_avg_c=round(fr, 1),
        rl_avg_c=round(rl, 1),
        rr_avg_c=round(rr, 1),
        hottest_tyre=hottest,
        trend_note=trend_note,
    )

    # Straight-line analysis (top speed, exit carry-over, shift RPM, throttle lift)
    straight_results = _analyze_straights(
        dist=dist,
        delta_s=delta_s,
        lap_df=lap_df,
        ref_df=ref_df,
        corners_seg=corners_seg,
        is_self_analysis=is_self_analysis,
        official_track=official_track,
        lang=eff_lang,
    )

    # Downsample traces slightly for crisp, super-fast frontend charts (~1400-1800 points max)
    stride = max(1, len(dist) // 1600)
    idx = np.arange(0, len(dist), stride)
    steer_arr = lap_df["steer_deg"].to_numpy()
    has_steering = bool(np.std(steer_arr) > 0.5)
    lap_rpm_arr = lap_df["rpms"].to_numpy() if "rpms" in lap_df.columns else np.zeros(len(dist))
    ref_rpm_arr = ref_df["rpms"].to_numpy() if "rpms" in ref_df.columns else np.zeros(len(dist))
    has_rpm = bool(float(np.max(lap_rpm_arr)) > 500.0 or float(np.max(ref_rpm_arr)) > 500.0)

    # Automatically pick the 2 horizontal ground-plane axes with largest span
    # and map to true North-up 2D coordinates so left/right turns are never mirrored:
    # - Right-handed Y-up sims (GT7, ACC, LMU): +X = East, +Z = South -> (pos_x, -pos_z)
    # - Z-up sims (iRacing): +X = East, +Y = North -> (pos_x, pos_y)
    px = ref_df["pos_x"].to_numpy()[idx]
    py = ref_df["pos_y"].to_numpy()[idx]
    pz = ref_df["pos_z"].to_numpy()[idx]
    spans = [float(np.ptp(px)), float(np.ptp(py)), float(np.ptp(pz))]
    smallest_axis = int(np.argmin(spans))
    if smallest_axis == 1:
        map_x, map_y = px, -pz
    elif smallest_axis == 2:
        map_x, map_y = px, py
    else:
        map_x, map_y = py, pz

    traces = TraceSeries(
        dist_m=[round(float(v), 1) for v in dist[idx]],
        delta_s=[round(float(v), 3) for v in delta_s[idx]],
        lap_speed=[round(float(v), 1) for v in lap_df["speed_kmh"].to_numpy()[idx]],
        ref_speed=[round(float(v), 1) for v in ref_df["speed_kmh"].to_numpy()[idx]],
        lap_throttle=[round(float(v), 1) for v in lap_df["throttle"].to_numpy()[idx]],
        ref_throttle=[round(float(v), 1) for v in ref_df["throttle"].to_numpy()[idx]],
        lap_brake=[round(float(v), 1) for v in lap_df["brake"].to_numpy()[idx]],
        ref_brake=[round(float(v), 1) for v in ref_df["brake"].to_numpy()[idx]],
        lap_gear=[int(v) for v in lap_df["gear_num"].to_numpy()[idx]],
        ref_gear=[int(v) for v in ref_df["gear_num"].to_numpy()[idx]],
        lap_rpm=[round(float(v), 0) for v in lap_rpm_arr[idx]],
        ref_rpm=[round(float(v), 0) for v in ref_rpm_arr[idx]],
        lap_steer=[round(float(v), 1) for v in steer_arr[idx]],
        ref_steer=[round(float(v), 1) for v in ref_df["steer_deg"].to_numpy()[idx]],
        lap_abs=[int(v) for v in lap_df["abs_active"].to_numpy()[idx]],
        lap_tc=[int(v) for v in lap_df["tc_active"].to_numpy()[idx]],
        track_x=[round(float(v), 2) for v in map_x],
        track_y=[round(float(v), 2) for v in map_y],
        has_steering=has_steering,
        has_rpm=has_rpm,
    )

    sector_summary = build_sector_summary(
        session_laps if session_laps is not None else [lap, reference_lap],
        lap,
        reference_lap,
    )

    return LapComparisonResponse(
        session=session,
        lap=lap,
        reference_lap=reference_lap,
        total_delta_s=round(float(lap.lap_time_s - reference_lap.lap_time_s), 3),
        sector_summary=sector_summary,
        corners=corner_results,
        top_focus_corners=top_focus,
        straights=straight_results,
        tyre_summary=tyre_summary,
        traces=traces,
    )
