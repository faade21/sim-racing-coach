using System;
using System.Globalization;
using System.Text;

namespace SimRacingCoach.SimHubPlugin
{
    /// <summary>
    /// Normalized telemetry snapshot extracted from SimHub GameData.
    /// Supports both Practice/Quali coaching and Race Mode (fuel, flags, gaps, pit strategy)
    /// across ACC, iRacing, LMU, and Gran Turismo 7.
    /// </summary>
    public sealed class TelemetryFrame
    {
        public long TimestampMs;
        public string GameName;
        public string SessionType;
        public string TrackId;
        public string TrackName;
        public double TrackLengthM;
        public string CarId;
        public string CarModel;
        public string CarClass;

        // Lap & timing
        public int CurrentLap;
        public int CompletedLaps;
        public double CurrentLapTimeS;
        public double LastLapTimeS;
        public double BestLapTimeS;
        public int CurrentSectorIndex;
        public double? Sector1LastS;
        public double? Sector2LastS;
        public double? Sector3LastS;
        public bool IsLapValid;
        public bool LapInvalidated;
        public bool IsInPit;
        public bool IsInPitLane;
        public bool IsReplay;

        // Race progress & pit metadata
        public bool SessionIsRace;
        public bool SessionLimitedByTime;
        public bool SessionLimitedByLaps;
        public double SessionTimeLeftS;
        public int RemainingLaps;
        public int TotalLaps;
        public int Position;
        public int ClassPosition;
        public int OpponentsCount;
        public double? PitSpeedLimitKmh;
        public bool PitLimiterOn;
        public string TyreCompound;
        public double? SimEstFuelLaps;

        // Flags
        public bool FlagYellow;
        public bool FlagBlue;
        public bool FlagGreen;
        public bool FlagWhite;
        public bool FlagCheckered;
        public bool FlagBlack;
        public bool FlagFcy;

        // Traffic & opponent gaps
        public string CarAheadName;
        public string CarAheadClass;
        public int CarAheadPos;
        public double? GapAheadS;
        public double? DistAheadM;
        public string CarBehindName;
        public string CarBehindClass;
        public int CarBehindPos;
        public double? GapBehindS;
        public double? DistBehindM;
        public bool FasterCarBehind;

        // Track position & coordinates
        public double TrackPositionPercent;
        public double TrackPositionMeters;
        public double? PosX;
        public double? PosY;
        public double? PosZ;

        // Driver inputs & dynamics
        public double SpeedKmh;
        public double Throttle;
        public double Brake;
        public double Clutch;
        public string Gear;
        public double Rpms;
        public double MaxRpm;
        public double? SteeringInput;
        public double? SteeringAngleDeg;
        public double? AccelSurgeG;
        public double? AccelSwayG;
        public double? AccelHeaveG;
        public double? YawVelocity;

        // Assists & car state
        public int AbsActive;
        public int TcActive;
        public int AbsLevel;
        public int TcLevel;
        public double BrakeBias;
        public double Fuel;
        public double MaxFuel;
        public double AirTempC;
        public double RoadTempC;
        public double? TrackWetnessPct;
        public double? RainIntensityPct;

        // Tyres & brakes (FL, FR, RL, RR)
        public double TyreTempFL;
        public double TyreTempFR;
        public double TyreTempRL;
        public double TyreTempRR;
        public double TyrePressFL;
        public double TyrePressFR;
        public double TyrePressRL;
        public double TyrePressRR;
        public double BrakeTempFL;
        public double BrakeTempFR;
        public double BrakeTempRL;
        public double BrakeTempRR;
        public double TyreWearFL;
        public double TyreWearFR;
        public double TyreWearRL;
        public double TyreWearRR;

        // Radio mute state & wheel-triggered strategy update counter
        public bool RadioMuted;
        public int StrategyRequestSeq;

        public string ToJson()
        {
            StringBuilder sb = new StringBuilder(1536);
            sb.Append('{');

            AppendLong(sb, "ts_ms", TimestampMs, true);
            AppendString(sb, "game", GameName);
            AppendString(sb, "session_type", SessionType);
            AppendString(sb, "track_id", TrackId);
            AppendString(sb, "track_name", TrackName);
            AppendDouble(sb, "track_length_m", TrackLengthM);
            AppendString(sb, "car_id", CarId);
            AppendString(sb, "car_model", CarModel);
            AppendString(sb, "car_class", CarClass);

            AppendInt(sb, "current_lap", CurrentLap);
            AppendInt(sb, "completed_laps", CompletedLaps);
            AppendDouble(sb, "current_lap_time_s", CurrentLapTimeS);
            AppendDouble(sb, "last_lap_time_s", LastLapTimeS);
            AppendDouble(sb, "best_lap_time_s", BestLapTimeS);
            AppendInt(sb, "sector_index", CurrentSectorIndex);
            AppendNullableDouble(sb, "s1_last_s", Sector1LastS);
            AppendNullableDouble(sb, "s2_last_s", Sector2LastS);
            AppendNullableDouble(sb, "s3_last_s", Sector3LastS);
            AppendBool(sb, "is_lap_valid", IsLapValid);
            AppendBool(sb, "lap_invalidated", LapInvalidated);
            AppendBool(sb, "is_in_pit", IsInPit);
            AppendBool(sb, "is_in_pit_lane", IsInPitLane);
            AppendBool(sb, "is_replay", IsReplay);

            AppendBool(sb, "session_is_race", SessionIsRace);
            AppendBool(sb, "session_limited_by_time", SessionLimitedByTime);
            AppendBool(sb, "session_limited_by_laps", SessionLimitedByLaps);
            AppendDouble(sb, "session_time_left_s", SessionTimeLeftS);
            AppendInt(sb, "remaining_laps", RemainingLaps);
            AppendInt(sb, "total_laps", TotalLaps);
            AppendInt(sb, "position", Position);
            AppendInt(sb, "class_position", ClassPosition);
            AppendInt(sb, "opponents_count", OpponentsCount);
            AppendNullableDouble(sb, "pit_speed_limit_kmh", PitSpeedLimitKmh);
            AppendBool(sb, "pit_limiter_on", PitLimiterOn);
            AppendString(sb, "tyre_compound", TyreCompound);
            AppendNullableDouble(sb, "sim_est_fuel_laps", SimEstFuelLaps);

            AppendBool(sb, "flag_yellow", FlagYellow);
            AppendBool(sb, "flag_blue", FlagBlue);
            AppendBool(sb, "flag_green", FlagGreen);
            AppendBool(sb, "flag_white", FlagWhite);
            AppendBool(sb, "flag_checkered", FlagCheckered);
            AppendBool(sb, "flag_black", FlagBlack);
            AppendBool(sb, "flag_fcy", FlagFcy);

            AppendString(sb, "car_ahead_name", CarAheadName);
            AppendString(sb, "car_ahead_class", CarAheadClass);
            AppendInt(sb, "car_ahead_pos", CarAheadPos);
            AppendNullableDouble(sb, "gap_ahead_s", GapAheadS);
            AppendNullableDouble(sb, "dist_ahead_m", DistAheadM);
            AppendString(sb, "car_behind_name", CarBehindName);
            AppendString(sb, "car_behind_class", CarBehindClass);
            AppendInt(sb, "car_behind_pos", CarBehindPos);
            AppendNullableDouble(sb, "gap_behind_s", GapBehindS);
            AppendNullableDouble(sb, "dist_behind_m", DistBehindM);
            AppendBool(sb, "faster_car_behind", FasterCarBehind);

            AppendDouble(sb, "track_pos_pct", TrackPositionPercent);
            AppendDouble(sb, "track_pos_m", TrackPositionMeters);
            AppendNullableDouble(sb, "pos_x", PosX);
            AppendNullableDouble(sb, "pos_y", PosY);
            AppendNullableDouble(sb, "pos_z", PosZ);

            AppendDouble(sb, "speed_kmh", SpeedKmh);
            AppendDouble(sb, "throttle", Throttle);
            AppendDouble(sb, "brake", Brake);
            AppendDouble(sb, "clutch", Clutch);
            AppendString(sb, "gear", Gear);
            AppendDouble(sb, "rpms", Rpms);
            AppendDouble(sb, "max_rpm", MaxRpm);
            AppendNullableDouble(sb, "steer_input", SteeringInput);
            AppendNullableDouble(sb, "steer_angle_deg", SteeringAngleDeg);
            AppendNullableDouble(sb, "accel_surge_g", AccelSurgeG);
            AppendNullableDouble(sb, "accel_sway_g", AccelSwayG);
            AppendNullableDouble(sb, "accel_heave_g", AccelHeaveG);
            AppendNullableDouble(sb, "yaw_vel", YawVelocity);

            AppendInt(sb, "abs_active", AbsActive);
            AppendInt(sb, "tc_active", TcActive);
            AppendInt(sb, "abs_level", AbsLevel);
            AppendInt(sb, "tc_level", TcLevel);
            AppendDouble(sb, "brake_bias", BrakeBias);
            AppendDouble(sb, "fuel", Fuel);
            AppendDouble(sb, "max_fuel", MaxFuel);
            AppendDouble(sb, "air_temp_c", AirTempC);
            AppendDouble(sb, "road_temp_c", RoadTempC);
            AppendNullableDouble(sb, "track_wetness_pct", TrackWetnessPct);
            AppendNullableDouble(sb, "rain_intensity_pct", RainIntensityPct);

            AppendDouble(sb, "tyre_temp_fl", TyreTempFL);
            AppendDouble(sb, "tyre_temp_fr", TyreTempFR);
            AppendDouble(sb, "tyre_temp_rl", TyreTempRL);
            AppendDouble(sb, "tyre_temp_rr", TyreTempRR);
            AppendDouble(sb, "tyre_press_fl", TyrePressFL);
            AppendDouble(sb, "tyre_press_fr", TyrePressFR);
            AppendDouble(sb, "tyre_press_rl", TyrePressRL);
            AppendDouble(sb, "tyre_press_rr", TyrePressRR);
            AppendDouble(sb, "brake_temp_fl", BrakeTempFL);
            AppendDouble(sb, "brake_temp_fr", BrakeTempFR);
            AppendDouble(sb, "brake_temp_rl", BrakeTempRL);
            AppendDouble(sb, "brake_temp_rr", BrakeTempRR);
            AppendDouble(sb, "tyre_wear_fl", TyreWearFL);
            AppendDouble(sb, "tyre_wear_fr", TyreWearFR);
            AppendDouble(sb, "tyre_wear_rl", TyreWearRL);
            AppendDouble(sb, "tyre_wear_rr", TyreWearRR);

            AppendBool(sb, "radio_muted", RadioMuted);
            AppendInt(sb, "strategy_request_seq", StrategyRequestSeq);

            sb.Append('}');
            return sb.ToString();
        }

        private static void AppendKey(StringBuilder sb, string key, bool first)
        {
            if (!first)
            {
                sb.Append(',');
            }
            sb.Append('"').Append(key).Append("\":");
        }

        private static void AppendLong(StringBuilder sb, string key, long value, bool first)
        {
            AppendKey(sb, key, first);
            sb.Append(value.ToString(CultureInfo.InvariantCulture));
        }

        private static void AppendInt(StringBuilder sb, string key, int value)
        {
            AppendKey(sb, key, false);
            sb.Append(value.ToString(CultureInfo.InvariantCulture));
        }

        private static void AppendBool(StringBuilder sb, string key, bool value)
        {
            AppendKey(sb, key, false);
            sb.Append(value ? "true" : "false");
        }

        private static void AppendDouble(StringBuilder sb, string key, double value)
        {
            AppendKey(sb, key, false);
            if (double.IsNaN(value) || double.IsInfinity(value))
            {
                sb.Append("0");
            }
            else
            {
                sb.Append(Math.Round(value, 4).ToString(CultureInfo.InvariantCulture));
            }
        }

        private static void AppendNullableDouble(StringBuilder sb, string key, double? value)
        {
            AppendKey(sb, key, false);
            if (!value.HasValue || double.IsNaN(value.Value) || double.IsInfinity(value.Value))
            {
                sb.Append("null");
            }
            else
            {
                sb.Append(Math.Round(value.Value, 4).ToString(CultureInfo.InvariantCulture));
            }
        }

        private static void AppendString(StringBuilder sb, string key, string value)
        {
            AppendKey(sb, key, false);
            if (value == null)
            {
                sb.Append("null");
                return;
            }
            sb.Append('"');
            for (int i = 0; i < value.Length; i++)
            {
                char c = value[i];
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\b': sb.Append("\\b"); break;
                    case '\f': sb.Append("\\f"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20)
                        {
                            sb.Append("\\u").Append(((int)c).ToString("x4"));
                        }
                        else
                        {
                            sb.Append(c);
                        }
                        break;
                }
            }
            sb.Append('"');
        }
    }
}
