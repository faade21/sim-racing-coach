from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field, field_validator


class TelemetryFrame(BaseModel):
    @field_validator(
        "game",
        "session_type",
        "track_id",
        "track_name",
        "car_id",
        "car_model",
        "car_class",
        "gear",
        "tyre_compound",
        "car_ahead_name",
        "car_ahead_class",
        "car_behind_name",
        "car_behind_class",
        mode="before",
    )
    @classmethod
    def _none_to_empty_str(cls, v):
        return "" if v is None else str(v)

    ts_ms: int = 0
    game: str = "Unknown"
    session_type: str = ""
    track_id: str = ""
    track_name: str = ""
    track_length_m: float = 0.0
    car_id: str = ""
    car_model: str = ""
    car_class: str = ""

    current_lap: int = 0
    completed_laps: int = 0
    current_lap_time_s: float = 0.0
    last_lap_time_s: float = 0.0
    best_lap_time_s: float = 0.0
    sector_index: int = 0
    s1_last_s: Optional[float] = None
    s2_last_s: Optional[float] = None
    s3_last_s: Optional[float] = None
    is_lap_valid: bool = True
    lap_invalidated: bool = False
    is_in_pit: bool = False
    is_in_pit_lane: bool = False
    is_replay: bool = False

    session_is_race: bool = False
    session_limited_by_time: bool = False
    session_limited_by_laps: bool = False
    session_time_left_s: float = 0.0
    remaining_laps: int = 0
    total_laps: int = 0
    position: int = 0
    class_position: int = 0
    opponents_count: int = 0
    pit_speed_limit_kmh: Optional[float] = None
    pit_limiter_on: bool = False
    tyre_compound: str = ""
    sim_est_fuel_laps: Optional[float] = None

    flag_yellow: bool = False
    flag_blue: bool = False
    flag_green: bool = False
    flag_white: bool = False
    flag_checkered: bool = False
    flag_black: bool = False
    flag_fcy: bool = False

    car_ahead_name: str = ""
    car_ahead_class: str = ""
    car_ahead_pos: int = 0
    gap_ahead_s: Optional[float] = None
    dist_ahead_m: Optional[float] = None
    car_behind_name: str = ""
    car_behind_class: str = ""
    car_behind_pos: int = 0
    gap_behind_s: Optional[float] = None
    dist_behind_m: Optional[float] = None
    faster_car_behind: bool = False

    track_pos_pct: float = 0.0
    track_pos_m: float = 0.0
    pos_x: Optional[float] = None
    pos_y: Optional[float] = None
    pos_z: Optional[float] = None

    speed_kmh: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    clutch: float = 0.0
    gear: str = "N"
    rpms: float = 0.0
    max_rpm: float = 0.0
    steer_input: Optional[float] = None
    steer_angle_deg: Optional[float] = None
    accel_surge_g: Optional[float] = None
    accel_sway_g: Optional[float] = None
    accel_heave_g: Optional[float] = None
    yaw_vel: Optional[float] = None

    abs_active: int = 0
    tc_active: int = 0
    abs_level: int = 0
    tc_level: int = 0
    brake_bias: float = 0.0
    fuel: float = 0.0
    max_fuel: float = 0.0
    air_temp_c: float = 0.0
    road_temp_c: float = 0.0
    track_wetness_pct: Optional[float] = None
    rain_intensity_pct: Optional[float] = None
    accel_slip_pct: Optional[float] = None

    tyre_temp_fl: float = 0.0
    tyre_temp_fr: float = 0.0
    tyre_temp_rl: float = 0.0
    tyre_temp_rr: float = 0.0
    tyre_press_fl: float = 0.0
    tyre_press_fr: float = 0.0
    tyre_press_rl: float = 0.0
    tyre_press_rr: float = 0.0
    brake_temp_fl: float = 0.0
    brake_temp_fr: float = 0.0
    brake_temp_rl: float = 0.0
    brake_temp_rr: float = 0.0
    tyre_wear_fl: float = 0.0
    tyre_wear_fr: float = 0.0
    tyre_wear_rl: float = 0.0
    tyre_wear_rr: float = 0.0

    radio_muted: bool = False
    strategy_request_seq: int = 0


class SessionSummary(BaseModel):
    id: int
    game: str
    track_id: str
    track_name: str
    track_length_m: float
    car_id: str
    car_model: str
    car_class: str
    session_type: str
    started_at: str
    updated_at: str
    is_demo: bool = False
    is_imported: bool = False
    driver_label: str = ""
    reference_notes: str = ""
    lap_count: int = 0
    best_lap_time_s: Optional[float] = None


class LapSummary(BaseModel):
    id: int
    session_id: int
    lap_number: int
    lap_time_s: float
    s1_s: Optional[float] = None
    s2_s: Optional[float] = None
    s3_s: Optional[float] = None
    sectors_source: str = ""  # "sim" | "trace" | ""
    is_valid: bool = True
    is_outlap: bool = False
    is_inlap: bool = False
    incident_tag: str = ""  # "" | "pit_in" | "pit_out" | "spin" | "off_track" | "sector_outlier"
    incident_detail: str = ""
    max_speed_kmh: float = 0.0
    avg_tyre_temp_c: float = 0.0
    max_tyre_temp_c: float = 0.0
    fuel_used: float = 0.0
    delta_to_best_s: Optional[float] = None
    created_at: str


class SectorSplit(BaseModel):
    sector: int
    lap_s: Optional[float] = None
    ref_s: Optional[float] = None
    best_s: Optional[float] = None
    delta_to_ref_s: Optional[float] = None
    delta_to_best_s: Optional[float] = None
    status: str = "neutral"  # "purple" | "green" | "yellow" | "neutral"


class SectorSummary(BaseModel):
    sectors: list[SectorSplit] = Field(default_factory=list)
    theoretical_best_s: Optional[float] = None
    session_best_s: Optional[float] = None
    theoretical_gain_s: Optional[float] = None
    sectors_source: str = ""


class CornerIssue(BaseModel):
    code: str
    label: str
    severity: str  # "high" | "medium" | "low"
    detail: str
    metric_value: float
    unit: str


class CornerAnalysis(BaseModel):
    corner_index: int
    name: str
    start_m: float
    apex_m: float
    end_m: float
    time_loss_s: float
    entry_speed_kmh: float
    ref_entry_speed_kmh: float
    apex_speed_kmh: float
    ref_apex_speed_kmh: float
    exit_speed_kmh: float
    ref_exit_speed_kmh: float
    brake_point_m: Optional[float] = None
    ref_brake_point_m: Optional[float] = None
    brake_point_delta_m: Optional[float] = None  # negative = braked earlier than ref
    peak_brake_pct: float = 0.0
    ref_peak_brake_pct: float = 0.0
    coasting_s: float = 0.0
    ref_coasting_s: float = 0.0
    trail_brake_score: float = 0.0  # 0..100
    ref_trail_brake_score: float = 0.0
    throttle_point_delta_m: Optional[float] = None  # positive = got on throttle later
    abs_time_s: float = 0.0
    tc_time_s: float = 0.0
    apex_gear: int = 0
    ref_apex_gear: int = 0
    min_rpm: float = 0.0
    ref_min_rpm: float = 0.0
    issues: list[CornerIssue] = Field(default_factory=list)


class StraightAnalysis(BaseModel):
    straight_index: int
    name: str
    start_m: float
    end_m: float
    length_m: float
    time_loss_s: float
    entry_speed_kmh: float
    ref_entry_speed_kmh: float
    top_speed_kmh: float
    ref_top_speed_kmh: float
    top_speed_delta_kmh: float
    full_throttle_pct: float
    ref_full_throttle_pct: float
    avg_upshift_rpm: Optional[float] = None
    ref_avg_upshift_rpm: Optional[float] = None
    upshift_rpm_delta: Optional[float] = None
    cause_code: str = "clean"  # "clean" | "exit_carry" | "throttle_lift" | "shift_rpm" | "top_speed_drag"
    cause_label: str = "Sauber"
    cause_detail: str = ""


class TraceSeries(BaseModel):
    dist_m: list[float]
    delta_s: list[float]
    lap_speed: list[float]
    ref_speed: list[float]
    lap_throttle: list[float]
    ref_throttle: list[float]
    lap_brake: list[float]
    ref_brake: list[float]
    lap_gear: list[int]
    ref_gear: list[int]
    lap_rpm: list[float] = Field(default_factory=list)
    ref_rpm: list[float] = Field(default_factory=list)
    lap_steer: list[float]
    ref_steer: list[float]
    lap_abs: list[int]
    lap_tc: list[int]
    track_x: list[float]
    track_y: list[float]
    has_steering: bool = True
    has_rpm: bool = False


class TyreStintSummary(BaseModel):
    fl_avg_c: float
    fr_avg_c: float
    rl_avg_c: float
    rr_avg_c: float
    hottest_tyre: str
    trend_note: str


class LapComparisonResponse(BaseModel):
    session: SessionSummary
    lap: LapSummary
    reference_lap: LapSummary
    total_delta_s: float
    sector_summary: Optional[SectorSummary] = None
    corners: list[CornerAnalysis]
    top_focus_corners: list[CornerAnalysis]
    straights: list[StraightAnalysis] = Field(default_factory=list)
    tyre_summary: TyreStintSummary
    traces: TraceSeries


class CoachDebriefResponse(BaseModel):
    lap_id: int
    reference_lap_id: int
    headline: str
    radio_script: str
    detailed_markdown: str
    focus_corners: list[str]
    model_used: str
    audio_url: Optional[str] = None
    generated_at: str


class ChatRequest(BaseModel):
    lap_id: int
    reference_lap_id: Optional[int] = None
    question: str
    history: list[dict[str, str]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    model_used: str


class RadioBroadcastItem(BaseModel):
    seq: int
    priority: int = 3
    kind: str = ""
    script: str = ""
    audio_url: str


class LiveStatus(BaseModel):
    simhub_connected: bool
    simhub_running: bool = False
    simhub_active_game: str = ""
    gt7_native_enabled: bool = False
    gt7_native_connected: bool = False
    gt7_relay_active: bool = False
    packets_per_sec: float
    total_packets_received: int = 0
    plugin_installed: bool = False
    game: str = ""
    track_name: str = ""
    car_model: str = ""
    current_lap: int = 0
    speed_kmh: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    track_pos_pct: float = 0.0
    radio_enabled: bool = True
    radio_muted_by_wheel: bool = False
    gemini_configured: bool = False
    active_model: str = ""
    active_voice: str = ""
    last_radio_script: str = ""
    last_radio_audio_url: Optional[str] = None
    last_radio_seq: int = 0
    recent_radio_broadcasts: list[RadioBroadcastItem] = Field(default_factory=list)
    wheel_event_id: int = 0
    wheel_event_kind: str = ""
    wheel_event_message: str = ""
    active_rig_driver: str = ""
    latest_session_id: Optional[int] = None
    latest_lap_id: Optional[int] = None
    latest_lap_number: int = 0
    latest_debrief_lap_id: Optional[int] = None
