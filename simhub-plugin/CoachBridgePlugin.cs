using GameReaderCommon;
using SimHub.Plugins;
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.Media;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace SimRacingCoach.SimHubPlugin
{
    [PluginName("AI Racing Coach Bridge")]
    [PluginDescription("Streams normalized telemetry via UDP to the AI Sim Racing Coach backend, manages the backend process, and exposes overlay properties.")]
    [PluginAuthor("AI Racing Coach")]
    public class CoachBridgePlugin : IPlugin, IDataPlugin, IWPFSettingsV2
    {
        private const int FeedbackUdpPort = 20778;
        private const int MaxQueueSize = 64;
        private const int MaxCommandQueueSize = 8;
        private const long ActionDebounceMs = 800;
        private const long StatusHeartbeatIntervalMs = 3000;
        private const double ActiveIntervalMs = 33.0;  // Max ~30 Hz while driving (1 sample per ~2m at 250 km/h)
        private const double IdleIntervalMs = 500.0;   // 2 Hz while parked/stationary

        private static readonly ImageSource CachedSidebarIcon = BuildSidebarIcon();
        private static readonly double TicksToMs = 1000.0 / Stopwatch.Frequency;

        private readonly ConcurrentQueue<TelemetryFrame> _queue = new ConcurrentQueue<TelemetryFrame>();
        private readonly ConcurrentQueue<string> _commandQueue = new ConcurrentQueue<string>();
        private readonly AutoResetEvent _frameAvailable = new AutoResetEvent(false);

        private volatile bool _running;
        private volatile bool _backendConnected;
        private volatile bool _radioMuted;
        private volatile bool _pitConfirmed;
        private bool _wasInPitLane;
        private int _strategyRequestSeq;
        private long _lastMuteActionMs;
        private long _lastStrategyActionMs;
        private long _lastPitConfirmActionMs;
        private long _sentPacketCount;
        private long _lastEnqueuedTicks;
        private int _lastSeenLap = -1;
        private int _lastCompletedLaps = -1;
        private string _lastLapTip = string.Empty;
        private string _lastLapDelta = string.Empty;
        private long _lastFeedbackUtcMs;
        private long _lastStatusHeartbeatMs;
        private int _lastPlayedAudioSeq;
        private readonly object _audioPlayLock = new object();
        private SoundPlayer _activeSoundPlayer;

        // Cached active SimHub game detection (works in Standby/Menu even when PluginManager.GameName is empty!)
        private string _recentSwitchGame = string.Empty;
        private long _recentSwitchGameUtcMs;
        private DateTime _simHubLogLastWriteUtc = DateTime.MinValue;
        private long _simHubLogLastSize = -1;
        private string _simHubLogCachedGame = string.Empty;
        private static readonly Regex SimHubLogGameRegex = new Regex(
            @"(?:\(Re\)Starting\s+([A-Za-z0-9_]+)\s+Game Manager|([A-Za-z0-9_]+)\s+game manager created)",
            RegexOptions.Compiled
        );

        private Thread _senderThread;
        private Thread _feedbackThread;
        private UdpClient _feedbackClient;

        public CoachPluginSettings Settings;
        public PluginManager PluginManager { get; set; }

        public string LeftMenuTitle
        {
            get { return "AI Racing Coach"; }
        }

        public ImageSource PictureIcon
        {
            get { return CachedSidebarIcon; }
        }

        public long SentPacketCount
        {
            get { return Interlocked.Read(ref _sentPacketCount); }
        }

        public bool IsBackendConnected
        {
            get { return _backendConnected && (UtcNowMs() - _lastFeedbackUtcMs < 15000); }
        }

        public string LastLapTipText
        {
            get { return _lastLapTip; }
        }

        public bool IsRadioMuted
        {
            get { return _radioMuted; }
        }

        public void SetRadioMuted(bool muted)
        {
            _radioMuted = muted;
            if (muted)
            {
                StopWindowsAudio();
            }
            if (Settings != null)
            {
                Settings.RadioMuted = muted;
                SaveSettingsNow();
            }
            EnqueueCommand("toggle_radio_mute");
            EnqueueStatusHeartbeat();
        }

        public void SetPlayWindowsAudio(bool enabled)
        {
            if (Settings != null)
            {
                Settings.PlayWindowsAudio = enabled;
                SaveSettingsNow();
            }
            if (!enabled)
            {
                StopWindowsAudio();
            }
            EnqueueStatusHeartbeat();
        }

        public void NotifyTargetChanged()
        {
            _backendConnected = false;
            EnqueueStatusHeartbeat();
        }

        private string ResolveActiveSimHubGame()
        {
            // 1. Optimistic hint right after a remote switch_game while SimHub reloads
            if (!string.IsNullOrEmpty(_recentSwitchGame) && (UtcNowMs() - _recentSwitchGameUtcMs) < 10000)
            {
                return _recentSwitchGame;
            }
            // 2. Direct SimHub PluginManager.GameName when populated
            try
            {
                if (PluginManager != null && !string.IsNullOrEmpty(PluginManager.GameName))
                {
                    return PluginManager.GameName.Trim();
                }
            }
            catch
            {
            }
            // 3. Cached fallback: parse last 64 KB of SimHub\Logs\SimHub.txt (works in Standby/Menu!)
            try
            {
                string logPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"Logs\SimHub.txt");
                if (!File.Exists(logPath))
                {
                    logPath = @"C:\Program Files (x86)\SimHub\Logs\SimHub.txt";
                }
                if (File.Exists(logPath))
                {
                    FileInfo fi = new FileInfo(logPath);
                    if (fi.LastWriteTimeUtc == _simHubLogLastWriteUtc && fi.Length == _simHubLogLastSize)
                    {
                        return _simHubLogCachedGame;
                    }
                    string tail = string.Empty;
                    using (FileStream fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                    {
                        long start = fs.Length > 65536 ? fs.Length - 65536 : 0;
                        fs.Seek(start, SeekOrigin.Begin);
                        using (StreamReader sr = new StreamReader(fs, Encoding.UTF8))
                        {
                            tail = sr.ReadToEnd();
                        }
                    }
                    MatchCollection matches = SimHubLogGameRegex.Matches(tail);
                    string found = string.Empty;
                    if (matches.Count > 0)
                    {
                        Match last = matches[matches.Count - 1];
                        found = !string.IsNullOrEmpty(last.Groups[1].Value)
                            ? last.Groups[1].Value.Trim()
                            : last.Groups[2].Value.Trim();
                    }
                    _simHubLogLastWriteUtc = fi.LastWriteTimeUtc;
                    _simHubLogLastSize = fi.Length;
                    _simHubLogCachedGame = found;
                    return found;
                }
            }
            catch
            {
            }
            return _simHubLogCachedGame ?? string.Empty;
        }

        private void EnqueueStatusHeartbeat()
        {
            try
            {
                string resolved = ResolveActiveSimHubGame();
                string activeGame = string.IsNullOrEmpty(resolved)
                    ? string.Empty
                    : resolved.Replace("\\", "\\\\").Replace("\"", "\\\"");
                bool winAudio = Settings != null && Settings.PlayWindowsAudio;
                string json = string.Format(
                    System.Globalization.CultureInfo.InvariantCulture,
                    "{{\"type\":\"simhub_status\",\"running\":true,\"active_game\":\"{0}\",\"windows_audio_enabled\":{1},\"radio_muted\":{2}}}",
                    activeGame,
                    winAudio ? "true" : "false",
                    _radioMuted ? "true" : "false"
                );
                _commandQueue.Enqueue(json);
                _frameAvailable.Set();
            }
            catch
            {
            }
        }

        private void EnqueueCommand(string commandName)
        {
            try
            {
                while (_commandQueue.Count >= MaxCommandQueueSize)
                {
                    string dropped;
                    _commandQueue.TryDequeue(out dropped);
                }
                string json = string.Format(
                    System.Globalization.CultureInfo.InvariantCulture,
                    "{{\"type\":\"command\",\"command\":\"{0}\",\"radio_muted\":{1},\"strategy_request_seq\":{2},\"pit_confirmed\":{3}}}",
                    commandName,
                    _radioMuted ? "true" : "false",
                    _strategyRequestSeq,
                    _pitConfirmed ? "true" : "false"
                );
                _commandQueue.Enqueue(json);
                _frameAvailable.Set();
            }
            catch
            {
            }
        }

        public void SaveSettingsNow()
        {
            try
            {
                if (Settings != null)
                {
                    this.SaveCommonSettings("GeneralSettings", Settings);
                }
            }
            catch
            {
            }
        }

        public Control GetWPFSettingsControl(PluginManager pluginManager)
        {
            return new CoachSettingsControl(this);
        }

        public void Init(PluginManager pluginManager)
        {
            PluginManager = pluginManager;
            Settings = this.ReadCommonSettings("GeneralSettings", delegate { return new CoachPluginSettings(); });
            if (Settings == null)
            {
                Settings = new CoachPluginSettings();
            }
            _radioMuted = Settings.RadioMuted;

            SimHub.Logging.Current.Info(
                "AI Racing Coach Bridge: Initializing UDP bridge (" +
                Settings.GetEffectiveHost() + ":" + Settings.GetEffectiveUdpPort() +
                ", remote=" + Settings.UseRemoteServer +
                ", winAudio=" + Settings.PlayWindowsAudio + ")"
            );

            // Overlay properties usable in SimHub Dash Studio
            this.AttachDelegate("Connected", delegate { return IsBackendConnected; });
            this.AttachDelegate("LastLapTip", delegate { return _lastLapTip; });
            this.AttachDelegate("LastLapDelta", delegate { return _lastLapDelta; });
            this.AttachDelegate("RadioMuted", delegate { return _radioMuted; });
            this.AttachDelegate("PitConfirmed", delegate { return _pitConfirmed; });

            // Native SimHub Event (only fired by external backend feedback — never self-triggered by actions!)
            this.AddEvent("PitRadioReceived");

            // Wheel-mappable SimHub action to mute/unmute post-lap pit radio (debounced 800ms)
            this.AddAction("ToggleRadioMute", delegate(PluginManager pm, string actionName)
            {
                long now = UtcNowMs();
                if (now - _lastMuteActionMs < ActionDebounceMs)
                {
                    return;
                }
                _lastMuteActionMs = now;
                SetRadioMuted(!_radioMuted);
                SimHub.Logging.Current.Info("AI Racing Coach Bridge: Radio muted = " + _radioMuted);
            });

            // Wheel-mappable SimHub action to ask the Race Strategist for a live spoken Plan A/B/C update hands-free
            this.AddAction("RequestStrategyUpdate", delegate(PluginManager pm, string actionName)
            {
                long now = UtcNowMs();
                if (now - _lastStrategyActionMs < ActionDebounceMs)
                {
                    return;
                }
                _lastStrategyActionMs = now;
                Interlocked.Increment(ref _strategyRequestSeq);
                EnqueueCommand("request_strategy_update");
                SimHub.Logging.Current.Info("AI Racing Coach Bridge: Wheel requested strategy update #" + _strategyRequestSeq);
            });

            // Wheel-mappable SimHub action to confirm "Box this lap" (toggle: 2nd press = Stay Out, debounced 800ms)
            this.AddAction("ConfirmPitStop", delegate(PluginManager pm, string actionName)
            {
                long now = UtcNowMs();
                if (now - _lastPitConfirmActionMs < ActionDebounceMs)
                {
                    return;
                }
                _lastPitConfirmActionMs = now;
                _pitConfirmed = !_pitConfirmed;
                EnqueueCommand("confirm_pit_stop");
                SimHub.Logging.Current.Info("AI Racing Coach Bridge: Pit confirm = " + _pitConfirmed);
            });

            // Auto-start the Python backend silently inside SimHub ONLY in local mode
            if (!Settings.UseRemoteServer && Settings.AutoStartBackend)
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    BackendProcessManager.Start(Settings);
                });
            }

            _running = true;
            EnqueueStatusHeartbeat();

            _senderThread = new Thread(SenderLoop);
            _senderThread.IsBackground = true;
            _senderThread.Name = "AICoachTelemetrySender";
            _senderThread.Start();

            _feedbackThread = new Thread(FeedbackLoop);
            _feedbackThread.IsBackground = true;
            _feedbackThread.Name = "AICoachFeedbackListener";
            _feedbackThread.Start();
        }

        public void DataUpdate(PluginManager pluginManager, ref GameData data)
        {
            if (!_running || !data.GameRunning || data.NewData == null)
            {
                return;
            }
            if (data.GamePaused || data.GameInMenu)
            {
                return;
            }

            try
            {
                StatusDataBase nd = data.NewData;
                if (nd.Spectating)
                {
                    return;
                }

                // Auto-reset Pit Confirm cleanly after leaving pit lane for the next stint
                bool inPitNow = (nd.IsInPitLane > 0) || (nd.IsInPit > 0);
                if (_wasInPitLane && !inPitNow && _pitConfirmed)
                {
                    _pitConfirmed = false;
                    EnqueueCommand("pit_exit_reset");
                    SimHub.Logging.Current.Info("AI Racing Coach Bridge: Pit confirm auto-reset on pit exit.");
                }
                _wasInPitLane = inPitNow;

                // Rate-limit to max 30 Hz driving / 2 Hz parked (never drop lap transitions!)
                long nowTicks = Stopwatch.GetTimestamp();
                bool lapTransition = (nd.CurrentLap != _lastSeenLap) || (nd.CompletedLaps != _lastCompletedLaps);
                if (!lapTransition)
                {
                    double elapsedMs = (nowTicks - _lastEnqueuedTicks) * TicksToMs;
                    bool isIdle = (nd.SpeedKmh < 0.5 && nd.Throttle < 1.0 && nd.Brake < 1.0);
                    double minInterval = isIdle ? IdleIntervalMs : ActiveIntervalMs;
                    if (elapsedMs < minInterval)
                    {
                        return;
                    }
                }
                _lastEnqueuedTicks = nowTicks;
                _lastSeenLap = nd.CurrentLap;
                _lastCompletedLaps = nd.CompletedLaps;

                // Prevent unbounded queue growth if backend is offline
                while (_queue.Count >= MaxQueueSize)
                {
                    TelemetryFrame dropped;
                    _queue.TryDequeue(out dropped);
                }

                double? posX = null;
                double? posY = null;
                double? posZ = null;
                if (nd.CarCoordinates != null && nd.CarCoordinates.Length >= 3)
                {
                    posX = nd.CarCoordinates[0];
                    posY = nd.CarCoordinates[1];
                    posZ = nd.CarCoordinates[2];
                }

                // Extract closest opponent ahead & behind on track (ignoring cars in pit lane)
                Opponent ahead = FindClosestOnTrack(nd.OpponentsAheadOnTrack);
                Opponent behind = FindClosestOnTrack(nd.OpponentsBehindOnTrack);
                double? gapAhead = ExtractGapSeconds(ahead);
                double? gapBehind = ExtractGapSeconds(behind);
                bool fasterBehind = false;
                if (behind != null)
                {
                    bool differentClass = !string.IsNullOrEmpty(nd.CarClass) &&
                                          !string.IsNullOrEmpty(behind.CarClass) &&
                                          !string.Equals(nd.CarClass, behind.CarClass, StringComparison.OrdinalIgnoreCase);
                    bool lappingUs = behind.LapsToPlayer.HasValue && behind.LapsToPlayer.Value > 0;
                    bool closeEnough = (!gapBehind.HasValue || Math.Abs(gapBehind.Value) <= 4.0);
                    fasterBehind = closeEnough && (lappingUs || (differentClass && nd.Flag_Blue > 0));
                }

                string sessType = nd.SessionTypeName ?? string.Empty;
                bool isRace = (nd.SessionIsRace.HasValue && nd.SessionIsRace.Value) ||
                              sessType.IndexOf("race", StringComparison.OrdinalIgnoreCase) >= 0;

                TelemetryFrame frame = new TelemetryFrame
                {
                    TimestampMs = UtcNowMs(),
                    GameName = data.GameName ?? "Unknown",
                    SessionType = sessType,
                    TrackId = !string.IsNullOrEmpty(nd.TrackIdWithConfig) ? nd.TrackIdWithConfig : (nd.TrackId ?? string.Empty),
                    TrackName = !string.IsNullOrEmpty(nd.TrackNameWithConfig) ? nd.TrackNameWithConfig : (nd.TrackName ?? string.Empty),
                    TrackLengthM = nd.TrackLength > 0 ? nd.TrackLength : nd.ReportedTrackLength,
                    CarId = nd.CarId ?? string.Empty,
                    CarModel = nd.CarModel ?? string.Empty,
                    CarClass = nd.CarClass ?? string.Empty,

                    CurrentLap = nd.CurrentLap,
                    CompletedLaps = nd.CompletedLaps,
                    CurrentLapTimeS = nd.CurrentLapTime.TotalSeconds,
                    LastLapTimeS = nd.LastLapTime.TotalSeconds,
                    BestLapTimeS = nd.BestLapTime.TotalSeconds,
                    CurrentSectorIndex = nd.CurrentSectorIndex,
                    Sector1LastS = nd.Sector1LastLapTime.HasValue ? (double?)nd.Sector1LastLapTime.Value.TotalSeconds : null,
                    Sector2LastS = nd.Sector2LastLapTime.HasValue ? (double?)nd.Sector2LastLapTime.Value.TotalSeconds : null,
                    Sector3LastS = nd.Sector3LastLapTime.HasValue ? (double?)nd.Sector3LastLapTime.Value.TotalSeconds : null,
                    IsLapValid = nd.IsLapValid,
                    LapInvalidated = nd.LapInvalidated,
                    IsInPit = nd.IsInPit > 0,
                    IsInPitLane = nd.IsInPitLane > 0,
                    IsReplay = nd.IsGameReplay || data.GameReplay,

                    SessionIsRace = isRace,
                    SessionLimitedByTime = nd.SessionIsLimitedByTime.HasValue && nd.SessionIsLimitedByTime.Value,
                    SessionLimitedByLaps = nd.SessionIsLimitedByLaps.HasValue && nd.SessionIsLimitedByLaps.Value,
                    SessionTimeLeftS = nd.SessionTimeLeft.TotalSeconds > 0 ? nd.SessionTimeLeft.TotalSeconds : 0.0,
                    RemainingLaps = nd.RemainingLaps,
                    TotalLaps = nd.TotalLaps,
                    Position = nd.Position,
                    ClassPosition = nd.PlayerClassPosition,
                    OpponentsCount = nd.OpponentsCount,
                    PitSpeedLimitKmh = nd.PitSpeedLimitKmh,
                    PitLimiterOn = nd.PitLimiterOn > 0,
                    TyreCompound = nd.FrontTyreCompound ?? string.Empty,
                    SimEstFuelLaps = nd.EstimatedFuelRemaingLaps,

                    FlagYellow = nd.Flag_Yellow > 0,
                    FlagBlue = nd.Flag_Blue > 0,
                    FlagGreen = nd.Flag_Green > 0,
                    FlagWhite = nd.Flag_White > 0,
                    FlagCheckered = nd.Flag_Checkered > 0,
                    FlagBlack = nd.Flag_Black > 0,
                    FlagFcy = nd.Flag_FullCourseCaution > 0,

                    CarAheadName = ahead != null ? (ahead.Name ?? string.Empty) : string.Empty,
                    CarAheadClass = ahead != null ? (ahead.CarClass ?? string.Empty) : string.Empty,
                    CarAheadPos = ahead != null ? ahead.Position : 0,
                    GapAheadS = gapAhead,
                    DistAheadM = ahead != null ? ahead.RelativeDistanceToPlayer : null,
                    CarBehindName = behind != null ? (behind.Name ?? string.Empty) : string.Empty,
                    CarBehindClass = behind != null ? (behind.CarClass ?? string.Empty) : string.Empty,
                    CarBehindPos = behind != null ? behind.Position : 0,
                    GapBehindS = gapBehind,
                    DistBehindM = behind != null ? behind.RelativeDistanceToPlayer : null,
                    FasterCarBehind = fasterBehind,

                    TrackPositionPercent = nd.TrackPositionPercent,
                    TrackPositionMeters = nd.TrackPositionMeters,
                    PosX = posX,
                    PosY = posY,
                    PosZ = posZ,

                    SpeedKmh = nd.SpeedKmh,
                    Throttle = nd.Throttle,
                    Brake = nd.Brake,
                    Clutch = nd.Clutch,
                    Gear = nd.Gear ?? "N",
                    Rpms = nd.Rpms,
                    MaxRpm = nd.MaxRpm > 0 ? nd.MaxRpm : nd.Redline,
                    SteeringInput = nd.SteeringInput,
                    SteeringAngleDeg = nd.SteeringWheelAngleDegrees,
                    AccelSurgeG = nd.AccelerationSurge,
                    AccelSwayG = nd.AccelerationSway,
                    AccelHeaveG = nd.AccelerationHeave,
                    YawVelocity = nd.YawChangeVelocitySanitized,

                    AbsActive = nd.ABSActive,
                    TcActive = nd.TCActive,
                    AbsLevel = nd.ABSLevel,
                    TcLevel = nd.TCLevel,
                    BrakeBias = nd.BrakeBias,
                    Fuel = nd.Fuel,
                    MaxFuel = nd.MaxFuel,
                    AirTempC = nd.AirTemperature,
                    RoadTempC = nd.RoadTemperature,
                    TrackWetnessPct = ReadOptionalWeatherPct(
                        pluginManager,
                        "DataCorePlugin.GameRawData.Telemetry.TrackWetness",
                        "DataCorePlugin.GameRawData.Graphics.surfaceGrip",
                        "DataCorePlugin.GameRawData.Graphics.trackStatus",
                        "DataCorePlugin.GameRawData.Physics.RoadWetness"
                    ),
                    RainIntensityPct = ReadOptionalWeatherPct(
                        pluginManager,
                        "DataCorePlugin.GameRawData.Telemetry.Precipitation",
                        "DataCorePlugin.GameRawData.Graphics.rainIntensity",
                        "DataCorePlugin.GameRawData.Graphics.rainIntensityIn10min"
                    ),

                    TyreTempFL = nd.TyreTemperatureFrontLeft,
                    TyreTempFR = nd.TyreTemperatureFrontRight,
                    TyreTempRL = nd.TyreTemperatureRearLeft,
                    TyreTempRR = nd.TyreTemperatureRearRight,
                    TyrePressFL = nd.TyrePressureFrontLeft,
                    TyrePressFR = nd.TyrePressureFrontRight,
                    TyrePressRL = nd.TyrePressureRearLeft,
                    TyrePressRR = nd.TyrePressureRearRight,
                    BrakeTempFL = nd.BrakeTemperatureFrontLeft,
                    BrakeTempFR = nd.BrakeTemperatureFrontRight,
                    BrakeTempRL = nd.BrakeTemperatureRearLeft,
                    BrakeTempRR = nd.BrakeTemperatureRearRight,
                    TyreWearFL = nd.TyreWearFrontLeft,
                    TyreWearFR = nd.TyreWearFrontRight,
                    TyreWearRL = nd.TyreWearRearLeft,
                    TyreWearRR = nd.TyreWearRearRight,

                    RadioMuted = _radioMuted,
                    StrategyRequestSeq = _strategyRequestSeq
                };

                _queue.Enqueue(frame);
                _frameAvailable.Set();
            }
            catch
            {
                // Never propagate exceptions onto SimHub's critical telemetry path
            }
        }

        private static double? ReadOptionalWeatherPct(PluginManager pm, params string[] propertyNames)
        {
            if (pm == null || propertyNames == null)
            {
                return null;
            }
            for (int i = 0; i < propertyNames.Length; i++)
            {
                try
                {
                    object raw = pm.GetPropertyValue(propertyNames[i]);
                    if (raw == null)
                    {
                        continue;
                    }
                    if (raw is string)
                    {
                        string s = ((string)raw).Trim().ToLowerInvariant();
                        if (string.IsNullOrEmpty(s))
                        {
                            continue;
                        }
                        if (s.Contains("flood")) return 90.0;
                        if (s.Contains("heavy")) return 80.0;
                        if (s.Contains("wet")) return 60.0;
                        if (s.Contains("damp") || s.Contains("greasy") || s.Contains("drizzle")) return 30.0;
                        if (s.Contains("dry") || s.Contains("optimum") || s.Contains("fast") || s.Contains("green")) return 0.0;
                        continue;
                    }
                    double val = Convert.ToDouble(raw, System.Globalization.CultureInfo.InvariantCulture);
                    if (double.IsNaN(val) || double.IsInfinity(val) || val < 0.0)
                    {
                        continue;
                    }
                    // Normalize 0..1 fractions (e.g. iRacing Precipitation) or 0..5 ACC RainIntensity enums to 0..100%
                    if (val <= 1.0)
                    {
                        return Math.Round(val * 100.0, 1);
                    }
                    if (val <= 5.0 && propertyNames[i].IndexOf("rainIntensity", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return Math.Round((val / 5.0) * 100.0, 1);
                    }
                    if (val <= 7.0 && propertyNames[i].IndexOf("TrackWetness", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        // iRacing TrackWetness enum: 0=Unknown, 1=Dry, 2=MostlyDry, 3=VeryLightlyWet, 4=LightlyWet, 5=ModeratelyWet, 6=VeryWet, 7=ExtremelyWet
                        if (val <= 1.0) return 0.0;
                        return Math.Round(Math.Min(100.0, ((val - 1.0) / 6.0) * 100.0), 1);
                    }
                    return Math.Round(Math.Min(100.0, val), 1);
                }
                catch
                {
                }
            }
            return null;
        }

        public void End(PluginManager pluginManager)
        {
            SaveSettingsNow();
            _running = false;
            StopWindowsAudio();
            _frameAvailable.Set();

            try
            {
                if (_feedbackClient != null)
                {
                    _feedbackClient.Close();
                }
            }
            catch
            {
            }

            if (_senderThread != null && _senderThread.IsAlive)
            {
                _senderThread.Join(500);
            }
            if (_feedbackThread != null && _feedbackThread.IsAlive)
            {
                _feedbackThread.Join(500);
            }

            // Note: Do NOT kill the backend here because SimHub calls End() on every game switch;
            // BackendProcessManager stops cleanly on SimHub exit via ProcessExit hook.
            SimHub.Logging.Current.Info("AI Racing Coach Bridge: Stopped.");
        }

        private IPEndPoint ResolveTargetEndpoint(ref string cachedHost, ref int cachedPort, ref IPEndPoint cachedEp)
        {
            string host = Settings != null ? Settings.GetEffectiveHost() : "127.0.0.1";
            int port = Settings != null ? Settings.GetEffectiveUdpPort() : 20777;
            if (cachedEp != null && string.Equals(host, cachedHost, StringComparison.OrdinalIgnoreCase) && port == cachedPort)
            {
                return cachedEp;
            }
            try
            {
                IPAddress ip;
                if (!IPAddress.TryParse(host, out ip))
                {
                    IPAddress[] addrs = Dns.GetHostAddresses(host);
                    for (int i = 0; i < addrs.Length; i++)
                    {
                        if (addrs[i].AddressFamily == AddressFamily.InterNetwork)
                        {
                            ip = addrs[i];
                            break;
                        }
                    }
                }
                if (ip != null)
                {
                    cachedHost = host;
                    cachedPort = port;
                    cachedEp = new IPEndPoint(ip, port);
                    return cachedEp;
                }
            }
            catch
            {
            }
            return cachedEp;
        }

        private void SenderLoop()
        {
            using (UdpClient udp = new UdpClient())
            {
                string cachedHost = string.Empty;
                int cachedPort = 0;
                IPEndPoint endpoint = null;

                while (_running)
                {
                    long nowMs = UtcNowMs();
                    if (nowMs - _lastStatusHeartbeatMs >= StatusHeartbeatIntervalMs)
                    {
                        _lastStatusHeartbeatMs = nowMs;
                        EnqueueStatusHeartbeat();
                    }

                    string cmdJson;
                    TelemetryFrame frame;
                    if (_commandQueue.TryDequeue(out cmdJson))
                    {
                        try
                        {
                            IPEndPoint ep = ResolveTargetEndpoint(ref cachedHost, ref cachedPort, ref endpoint);
                            if (ep != null)
                            {
                                byte[] cmdBytes = Encoding.UTF8.GetBytes(cmdJson);
                                udp.Send(cmdBytes, cmdBytes.Length, ep);
                            }
                        }
                        catch
                        {
                            // Backend offline or transient socket error
                        }
                    }
                    else if (_queue.TryDequeue(out frame))
                    {
                        try
                        {
                            IPEndPoint ep = ResolveTargetEndpoint(ref cachedHost, ref cachedPort, ref endpoint);
                            if (ep != null)
                            {
                                byte[] payload = Encoding.UTF8.GetBytes(frame.ToJson());
                                udp.Send(payload, payload.Length, ep);
                                Interlocked.Increment(ref _sentPacketCount);
                            }
                        }
                        catch
                        {
                            // Backend offline or transient socket error; ignore and continue
                        }
                    }
                    else
                    {
                        _frameAvailable.WaitOne(50);
                    }
                }
            }
        }

        private void FeedbackLoop()
        {
            try
            {
                // Bind IPAddress.Any so BOTH local 127.0.0.1 and remote Docker/LAN servers can push feedback!
                _feedbackClient = new UdpClient(new IPEndPoint(IPAddress.Any, FeedbackUdpPort));
                IPEndPoint remote = new IPEndPoint(IPAddress.Any, 0);

                while (_running)
                {
                    byte[] data = _feedbackClient.Receive(ref remote);
                    string msg = Encoding.UTF8.GetString(data);
                    _backendConnected = true;
                    _lastFeedbackUtcMs = UtcNowMs();

                    string incomingAudioUrl = null;
                    int incomingAudioSeq = 0;
                    string incomingSwitchGame = null;

                    string[] lines = msg.Split(new char[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
                    for (int i = 0; i < lines.Length; i++)
                    {
                        string line = lines[i].Trim();
                        if (line.StartsWith("tip="))
                        {
                            string newTip = line.Substring(4);
                            if (!string.IsNullOrEmpty(newTip) && !string.Equals(newTip, _lastLapTip, StringComparison.Ordinal))
                            {
                                _lastLapTip = newTip;
                                try
                                {
                                    this.TriggerEvent("PitRadioReceived");
                                }
                                catch
                                {
                                }
                            }
                            else
                            {
                                _lastLapTip = newTip;
                            }
                        }
                        else if (line.StartsWith("delta="))
                        {
                            _lastLapDelta = line.Substring(6);
                        }
                        else if (line.StartsWith("audio_url="))
                        {
                            incomingAudioUrl = line.Substring(10).Trim();
                        }
                        else if (line.StartsWith("audio_seq="))
                        {
                            int parsedSeq;
                            if (int.TryParse(line.Substring(10).Trim(), out parsedSeq))
                            {
                                incomingAudioSeq = parsedSeq;
                            }
                        }
                        else if (line.StartsWith("switch_game="))
                        {
                            incomingSwitchGame = line.Substring(12).Trim();
                        }
                    }

                    if (!string.IsNullOrEmpty(incomingSwitchGame))
                    {
                        HandleRemoteSwitchGame(incomingSwitchGame);
                    }

                    if (!string.IsNullOrEmpty(incomingAudioUrl) &&
                        incomingAudioSeq > _lastPlayedAudioSeq &&
                        Settings != null &&
                        Settings.PlayWindowsAudio &&
                        !_radioMuted)
                    {
                        _lastPlayedAudioSeq = incomingAudioSeq;
                        string urlToPlay = incomingAudioUrl;
                        ThreadPool.QueueUserWorkItem(delegate { PlayRemoteAudioWav(urlToPlay); });
                    }
                }
            }
            catch
            {
                // Expected on shutdown when socket is closed
            }
        }

        private void HandleRemoteSwitchGame(string gameCode)
        {
            try
            {
                // Strict alphanumeric whitelist for safety
                for (int i = 0; i < gameCode.Length; i++)
                {
                    char c = gameCode[i];
                    if (!char.IsLetterOrDigit(c) && c != '_')
                    {
                        return;
                    }
                }
                string exePath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "SimHubWPF.exe");
                if (!File.Exists(exePath))
                {
                    exePath = @"C:\Program Files (x86)\SimHub\SimHubWPF.exe";
                }
                if (!File.Exists(exePath))
                {
                    return;
                }
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exePath;
                psi.Arguments = "-switchgame " + gameCode;
                psi.WorkingDirectory = Path.GetDirectoryName(exePath);
                psi.UseShellExecute = false;
                Process.Start(psi);
                _recentSwitchGame = gameCode;
                _recentSwitchGameUtcMs = UtcNowMs();
                EnqueueStatusHeartbeat();
                SimHub.Logging.Current.Info("AI Racing Coach Bridge: Remote switch_game executed -> " + gameCode);
            }
            catch (Exception ex)
            {
                SimHub.Logging.Current.Warn("AI Racing Coach Bridge: Remote switch_game failed: " + ex.Message);
            }
        }

        private void PlayRemoteAudioWav(string relativeUrl)
        {
            try
            {
                string host = Settings != null ? Settings.GetEffectiveHost() : "127.0.0.1";
                int port = Settings != null ? Settings.GetEffectivePort() : 8000;
                string fullUrl = relativeUrl.StartsWith("http", StringComparison.OrdinalIgnoreCase)
                    ? relativeUrl
                    : "http://" + host + ":" + port + (relativeUrl.StartsWith("/") ? relativeUrl : "/" + relativeUrl);

                byte[] wavBytes;
                using (WebClient wc = new WebClient())
                {
                    wavBytes = wc.DownloadData(fullUrl);
                }
                if (wavBytes == null || wavBytes.Length < 64 || _radioMuted)
                {
                    return;
                }

                lock (_audioPlayLock)
                {
                    StopWindowsAudioLocked();
                    MemoryStream ms = new MemoryStream(wavBytes);
                    SoundPlayer sp = new SoundPlayer(ms);
                    _activeSoundPlayer = sp;
                    sp.PlaySync();
                    sp.Dispose();
                    ms.Dispose();
                    if (_activeSoundPlayer == sp)
                    {
                        _activeSoundPlayer = null;
                    }
                }
            }
            catch (Exception ex)
            {
                SimHub.Logging.Current.Warn("AI Racing Coach Bridge: Windows audio playback failed: " + ex.Message);
            }
        }

        private void StopWindowsAudio()
        {
            lock (_audioPlayLock)
            {
                StopWindowsAudioLocked();
            }
        }

        private void StopWindowsAudioLocked()
        {
            try
            {
                if (_activeSoundPlayer != null)
                {
                    _activeSoundPlayer.Stop();
                    _activeSoundPlayer = null;
                }
            }
            catch
            {
            }
        }

        private static ImageSource BuildSidebarIcon()
        {
            try
            {
                DrawingGroup dg = new DrawingGroup();
                Pen pen = new Pen(Brushes.White, 2.0);
                pen.StartLineCap = PenLineCap.Round;
                pen.EndLineCap = PenLineCap.Round;
                pen.LineJoin = PenLineJoin.Round;

                // Minimalist 24x24 telemetry pulse + gauge circle icon
                dg.Children.Add(new GeometryDrawing(null, pen, new EllipseGeometry(new Point(12, 12), 10, 10)));
                StreamGeometry wave = new StreamGeometry();
                using (StreamGeometryContext ctx = wave.Open())
                {
                    ctx.BeginFigure(new Point(4, 13), false, false);
                    ctx.LineTo(new Point(8, 13), true, false);
                    ctx.LineTo(new Point(10.5, 7), true, false);
                    ctx.LineTo(new Point(13.5, 17), true, false);
                    ctx.LineTo(new Point(16, 12), true, false);
                    ctx.LineTo(new Point(20, 12), true, false);
                }
                wave.Freeze();
                dg.Children.Add(new GeometryDrawing(null, pen, wave));
                DrawingImage img = new DrawingImage(dg);
                img.Freeze();
                return img;
            }
            catch
            {
                return null;
            }
        }

        private static Opponent FindClosestOnTrack(System.Collections.Generic.List<Opponent> list)
        {
            if (list == null || list.Count == 0) return null;
            for (int i = 0; i < list.Count; i++)
            {
                Opponent op = list[i];
                if (op != null && !op.IsPlayer && !op.IsCarInPitLane && !op.IsCarInPit)
                {
                    return op;
                }
            }
            return null;
        }

        private static double? ExtractGapSeconds(Opponent op)
        {
            if (op == null) return null;
            if (op.RelativeGapToPlayer.HasValue && !double.IsNaN(op.RelativeGapToPlayer.Value))
            {
                return Math.Abs(op.RelativeGapToPlayer.Value);
            }
            if (op.GaptoPlayer.HasValue && !double.IsNaN(op.GaptoPlayer.Value))
            {
                return Math.Abs(op.GaptoPlayer.Value);
            }
            return null;
        }

        private static long UtcNowMs()
        {
            return (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalMilliseconds;
        }
    }
}
