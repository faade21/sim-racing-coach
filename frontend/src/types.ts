export interface SessionSummary {
  id: number
  game: string
  track_id: string
  track_name: string
  track_length_m: number
  car_id: string
  car_model: string
  car_class: string
  session_type: string
  started_at: string
  updated_at: string
  is_demo: boolean
  is_imported: boolean
  driver_label: string
  reference_notes?: string
  lap_count: number
  best_lap_time_s: number | null
}

export interface SessionFilterOptions {
  drivers: string[]
  has_unassigned: boolean
  tracks: Array<{ track_id: string; track_name: string; count: number }>
  cars: Array<{ car_id: string; car_model: string; count: number }>
}

export interface ImportedReferenceLap {
  lap_id: number
  session_id: number
  lap_number: number
  lap_time_s: number
  s1_s?: number | null
  s2_s?: number | null
  s3_s?: number | null
  max_speed_kmh?: number
  game: string
  track_id: string
  track_name: string
  car_id?: string
  car_model: string
  driver_label: string
  reference_notes?: string
  created_at: string
}

export interface LiveTelemetrySnapshot {
  simhub_connected: boolean
  packets_per_sec: number
  total_packets_received: number
  game: string
  track_name: string
  car_model: string
  current_lap: number
  current_lap_time_s: number
  last_lap_time_s: number
  speed_kmh: number
  throttle: number
  brake: number
  gear: string
  rpms: number
  max_rpm: number
  steer_deg: number
  abs_active: boolean
  tc_active: boolean
  track_pos_pct: number
  tyre_temp_fl: number
  tyre_temp_fr: number
  tyre_temp_rl: number
  tyre_temp_rr: number
  last_radio_script: string
  last_radio_audio_url?: string | null
  last_radio_seq?: number
  radio_muted_by_wheel?: boolean
  wheel_event_id?: number
  wheel_event_kind?: string
  wheel_event_message?: string
  active_rig_driver?: string
  latest_session_id?: number | null
  latest_lap_id?: number | null
  latest_lap_number?: number
  latest_debrief_lap_id?: number | null
}

export interface LapSummary {
  id: number
  session_id: number
  lap_number: number
  lap_time_s: number
  s1_s: number | null
  s2_s: number | null
  s3_s: number | null
  sectors_source?: string
  is_valid: boolean
  is_outlap: boolean
  is_inlap: boolean
  incident_tag?: string
  incident_detail?: string
  max_speed_kmh: number
  avg_tyre_temp_c: number
  max_tyre_temp_c: number
  fuel_used: number
  delta_to_best_s: number | null
  created_at: string
}

export interface SectorSplit {
  sector: number
  lap_s: number | null
  ref_s: number | null
  best_s: number | null
  delta_to_ref_s: number | null
  delta_to_best_s: number | null
  status: 'purple' | 'green' | 'yellow' | 'neutral'
}

export interface SectorSummary {
  sectors: SectorSplit[]
  theoretical_best_s: number | null
  session_best_s: number | null
  theoretical_gain_s: number | null
  sectors_source: string
}

export interface CornerIssue {
  code: string
  label: string
  severity: 'high' | 'medium' | 'low'
  detail: string
  metric_value: number
  unit: string
}

export interface CornerAnalysis {
  corner_index: number
  name: string
  start_m: number
  apex_m: number
  end_m: number
  time_loss_s: number
  entry_speed_kmh: number
  ref_entry_speed_kmh: number
  apex_speed_kmh: number
  ref_apex_speed_kmh: number
  exit_speed_kmh: number
  ref_exit_speed_kmh: number
  brake_point_m: number | null
  ref_brake_point_m: number | null
  brake_point_delta_m: number | null
  peak_brake_pct: number
  ref_peak_brake_pct: number
  coasting_s: number
  ref_coasting_s: number
  trail_brake_score: number
  ref_trail_brake_score: number
  throttle_point_delta_m: number | null
  abs_time_s: number
  tc_time_s: number
  apex_gear?: number
  ref_apex_gear?: number
  min_rpm?: number
  ref_min_rpm?: number
  issues: CornerIssue[]
}

export interface StraightAnalysis {
  straight_index: number
  name: string
  start_m: number
  end_m: number
  length_m: number
  time_loss_s: number
  entry_speed_kmh: number
  ref_entry_speed_kmh: number
  top_speed_kmh: number
  ref_top_speed_kmh: number
  top_speed_delta_kmh: number
  full_throttle_pct: number
  ref_full_throttle_pct: number
  avg_upshift_rpm: number | null
  ref_avg_upshift_rpm: number | null
  upshift_rpm_delta: number | null
  cause_code: 'clean' | 'exit_carry' | 'throttle_lift' | 'shift_rpm' | 'top_speed_drag' | string
  cause_label: string
  cause_detail: string
}

export interface TraceSeries {
  dist_m: number[]
  delta_s: number[]
  lap_speed: number[]
  ref_speed: number[]
  lap_throttle: number[]
  ref_throttle: number[]
  lap_brake: number[]
  ref_brake: number[]
  lap_gear: number[]
  ref_gear: number[]
  lap_rpm?: number[]
  ref_rpm?: number[]
  lap_steer: number[]
  ref_steer: number[]
  lap_abs: number[]
  lap_tc: number[]
  track_x: number[]
  track_y: number[]
  has_steering: boolean
  has_rpm?: boolean
}

export interface TyreStintSummary {
  fl_avg_c: number
  fr_avg_c: number
  rl_avg_c: number
  rr_avg_c: number
  hottest_tyre: string
  trend_note: string
}

export interface LapComparisonResponse {
  session: SessionSummary
  lap: LapSummary
  reference_lap: LapSummary
  total_delta_s: number
  sector_summary?: SectorSummary | null
  corners: CornerAnalysis[]
  top_focus_corners: CornerAnalysis[]
  straights?: StraightAnalysis[]
  tyre_summary: TyreStintSummary
  traces: TraceSeries
}

export interface CoachDebriefResponse {
  lap_id: number
  reference_lap_id: number
  headline: string
  radio_script: string
  detailed_markdown: string
  focus_corners: string[]
  model_used: string
  audio_url: string | null
  generated_at: string
}

export interface RadioBroadcastItem {
  seq: number
  priority: number
  kind: string
  script: string
  audio_url: string
}

export interface LiveStatus {
  simhub_connected: boolean
  simhub_running?: boolean
  simhub_active_game?: string
  gt7_native_enabled?: boolean
  gt7_native_connected?: boolean
  gt7_relay_active?: boolean
  packets_per_sec: number
  total_packets_received: number
  plugin_installed: boolean
  game: string
  track_name: string
  car_model: string
  current_lap: number
  speed_kmh: number
  throttle: number
  brake: number
  track_pos_pct: number
  radio_enabled: boolean
  radio_muted_by_wheel: boolean
  gemini_configured: boolean
  active_model: string
  active_voice: string
  last_radio_script: string
  last_radio_audio_url: string | null
  last_radio_seq?: number
  recent_radio_broadcasts?: RadioBroadcastItem[]
  wheel_event_id?: number
  wheel_event_kind?: string
  wheel_event_message?: string
  active_rig_driver?: string
  latest_session_id?: number | null
  latest_lap_id?: number | null
  latest_lap_number?: number
  latest_debrief_lap_id?: number | null
}

export interface GT7UDPStatus {
  enabled: boolean
  playstation_ip: string
  heartbeat_port: number
  listen_port: number
  packet_type: 'A' | 'B' | '~'
  forward_enabled: boolean
  forward_host: string
  forward_port: number
  listening: boolean
  connected: boolean
  packets_per_sec: number
  forwarded_per_sec: number
  total_packets: number
  total_forwarded: number
  last_packet_size: number
  last_sender_ip: string
  car_on_track: boolean
  is_paused: boolean
  is_loading: boolean
  error: string
}

export interface GT7UDPUpdate {
  enabled?: boolean
  playstation_ip?: string
  heartbeat_port?: number
  listen_port?: number
  packet_type?: 'A' | 'B' | '~'
  forward_enabled?: boolean
  forward_host?: string
  forward_port?: number
}

export interface AISettingsPublic {
  ai_provider: 'gemini' | 'openai_compatible'
  ai_api_key_set: boolean
  ai_api_key_preview: string
  ai_base_url: string
  ai_api_version: 'v1beta' | 'v1'
  ai_model: string

  tts_provider: 'gemini' | 'google_cloud_tts' | 'local_piper' | 'openai_compatible'
  tts_api_key_set: boolean
  tts_custom_api_key_set?: boolean
  tts_base_url: string
  tts_model: string
  tts_voice_gender: 'male' | 'female' | 'custom'
  tts_voice_name: string
  tts_speech_rate?: 'normal' | 'brisk' | 'fast'

  radio_effect_preset: 'off' | 'gt3' | 'heavy'
  radio_beep_enabled: boolean
  pit_radio_enabled: boolean
  pit_radio_max_focus_corners: number
  language: 'de' | 'en'

  image_model: string
  auto_generate_car_images: boolean
}

export interface AISettingsUpdate {
  ai_provider?: 'gemini' | 'openai_compatible'
  ai_api_key?: string
  ai_base_url?: string
  ai_api_version?: 'v1beta' | 'v1'
  ai_model?: string

  tts_provider?: 'gemini' | 'google_cloud_tts' | 'local_piper' | 'openai_compatible'
  tts_api_key?: string
  clear_tts_api_key?: boolean
  tts_base_url?: string
  tts_model?: string
  tts_voice_gender?: 'male' | 'female' | 'custom'
  tts_voice_name?: string
  tts_speech_rate?: 'normal' | 'brisk' | 'fast'

  radio_effect_preset?: 'off' | 'gt3' | 'heavy'
  radio_beep_enabled?: boolean
  pit_radio_enabled?: boolean
  pit_radio_max_focus_corners?: number
  language?: 'de' | 'en'

  image_model?: string
  auto_generate_car_images?: boolean
}

export type PlayableTyreCompound = 'hard' | 'medium' | 'soft' | 'inter' | 'wet'

export interface RaceConfig {
  mode: 'auto' | 'practice' | 'race'
  distance_override_mode: 'auto' | 'time_min' | 'laps'
  distance_override_value: number
  safety_margin_laps: number
  target_tyre_psi: number
  tyre_change_wear_threshold_pct: number
  mandatory_pit_stops: number
  mandatory_tyre_change: boolean
  pit_stop_loss_s?: number
  urgent_flag_radio_enabled: boolean
  auto_tactics_enabled: boolean
  weather_override?: 'auto' | 'dry' | 'damp' | 'wet' | 'heavy_rain'
  tyre_compound_override?: 'auto' | 'hard' | 'medium' | 'soft' | 'slick' | 'inter' | 'wet'
  allowed_tyre_compounds?: PlayableTyreCompound[]
  preflight_track_name?: string
  preflight_track_length_m?: number
  preflight_game?: string
}

export interface RaceTrackOption {
  track_id: string
  track_name: string
  length_m: number
}

export interface RaceAlert {
  timestamp: string
  kind: string
  severity: 'critical' | 'warning' | 'info'
  title: string
  radio_script: string
  urgent: boolean
}

export interface WheelStrategy {
  position: string
  temp_c: number
  pressure_psi: number
  pressure_delta_psi: number
  wear_pct: number
  status: 'ok' | 'warm' | 'hot' | 'cold' | 'worn'
}

export interface RaceStrategyState {
  active_mode: 'practice' | 'race'
  config: RaceConfig
  simhub_connected: boolean
  is_simulated_demo: boolean
  game: string
  track_name: string
  car_model: string
  session_type: string
  position: number
  class_position: number
  opponents_count: number
  current_lap: number
  session_time_left_s: number
  laps_remaining_in_race: number | null
  distance_source: string
  pit_speed_limit_kmh: number | null
  tyre_compound: string
  active_flags: string[]
  faster_car_behind: boolean
  fuel_l: number
  max_fuel_l: number
  fuel_per_lap_l: number
  fuel_burn_source?: string
  fuel_laps_remaining: number
  refuel_required_l: number
  pit_stops_remaining: number
  pit_stops_completed?: number
  mandatory_stops_remaining?: number
  pit_window_laps_left: number | null
  fuel_save_possible: boolean
  fuel_save_deficit_l: number
  fuel_target_per_lap_l?: number | null
  fuel_save_per_lap_l?: number
  fuel_save_pct?: number
  fuel_save_target_stops?: number | null
  fuel_save_net_gain_s?: number
  fuel_save_model_source?: 'heuristic' | 'blended' | 'telemetry'
  fuel_save_sec_per_pct?: number
  fuel_save_samples_count?: number
  live_lap_fuel_projected_l?: number | null
  fuel_corridor_status?: 'inactive' | 'on_target' | 'over' | 'under'
  fuel_corridor_delta_l?: number
  lap_progress_pct?: number
  is_final_lap?: boolean
  fuel_status: 'ok' | 'fuel_save' | 'pit_soon' | 'box_now' | 'unknown'
  pit_recommendation: string
  car_ahead_name: string
  car_ahead_class: string
  car_ahead_pos: number
  gap_ahead_s: number | null
  gap_ahead_trend_s: number | null
  car_behind_name: string
  car_behind_class: string
  car_behind_pos: number
  gap_behind_s: number | null
  gap_behind_trend_s: number | null
  wheels: WheelStrategy[]
  tyre_wear_available?: boolean
  tyre_pressure_available?: boolean
  stint_laps?: number
  stint_base_lap_s?: number | null
  tyre_deg_delta_s?: number
  tyre_deg_rate_s_per_lap?: number
  tyre_deg_status?: 'unknown' | 'fresh' | 'improving' | 'gradual' | 'cliff'
  filtered_outliers_count?: number
  last_lap_incident_tag?: string
  change_tyres_recommended: boolean
  tyre_recommendation: string
  pressure_adjustments: string[]
  weather_condition?: 'dry' | 'damp' | 'wet' | 'heavy_rain'
  track_wetness_pct?: number | null
  rain_intensity_pct?: number | null
  wetness_source?: 'sim' | 'physics' | 'manual' | 'none'
  accel_slip_avg_pct?: number
  active_tyre_category?: 'slick' | 'inter' | 'wet' | 'unknown'
  effective_tyre_compound?: 'auto' | 'hard' | 'medium' | 'soft' | 'slick' | 'inter' | 'wet'
  tyre_compound_assumed_on_pit?: boolean
  tyre_set_by_ai_sanity?: boolean
  crossover_status?: 'optimal' | 'stay_slicks' | 'switch_to_inters' | 'switch_to_wets' | 'switch_to_slicks'
  crossover_recommendation?: string
  recommended_dry_compound?: '' | 'hard' | 'medium' | 'soft'
  recommended_dry_compound_reason?: string
  race_finished?: boolean
  race_finished_ago_s?: number | null
  recent_alerts: RaceAlert[]
  pit_confirmed: boolean
  pit_confirm_checklist: string
  latest_tactical_plan: TacticalPlanResponse | null
  last_tactical_trigger: string
  last_tactical_updated_at: string
  selected_plan_code?: string
  selected_plan_title?: string
  tactical_sanity_checking?: boolean
}

export interface StrategyVariant {
  plan_code: string
  title: string
  recommended: boolean
  risk_level: 'Niedrig' | 'Mittel' | 'Hoch' | 'Low' | 'Medium' | 'High'
  pit_window: string
  refuel_l: number
  tyre_action: string
  rationale: string
  trigger_condition: string
}

export interface TacticalPlanResponse {
  situation_summary: string
  recommended_plan: string
  radio_summary: string
  variants: StrategyVariant[]
  model_used: string
  audio_url: string | null
}

export interface AuthMeResponse {
  auth_enabled: boolean
  allow_public_spectator: boolean
  setup_completed?: boolean
  setup_required?: boolean
  installation_variant?: 'local' | 'docker'
  authenticated: boolean
  username: string
  role: 'driver' | 'spectator' | 'anonymous'
  can_edit: boolean
  active_rig_driver: string
  rig_drivers: string[]
  users: Array<{ username: string; role: 'driver' | 'spectator' }>
}

export interface FirstSetupPayload {
  username: string
  password: string
  auth_enabled: boolean
  allow_public_spectator: boolean
  language: 'de' | 'en'
  ai_provider: 'gemini' | 'openai_compatible'
  ai_api_key: string
  installation_variant: 'local' | 'docker'
  gt7_udp_enabled: boolean
  gt7_playstation_ip: string
  gt7_relay_enabled: boolean
  gt7_relay_target_host: string
}
