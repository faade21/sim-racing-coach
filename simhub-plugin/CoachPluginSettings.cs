using System;

namespace SimRacingCoach.SimHubPlugin
{
    public class CoachPluginSettings
    {
        public string ProjectRoot = @"c:\Users\faade\Projekte\sim racing coach";
        public bool UseRemoteServer = false;
        public string RemoteHost = "127.0.0.1";
        public int BackendPort = 8000;
        public int TelemetryUdpPort = 20777;
        public bool AutoStartBackend = true;
        public bool StopBackendOnExit = true;
        public bool AllowLanAccess = false;
        public bool PlayWindowsAudio = false;
        public bool RadioMuted = false;

        public string GetEffectiveHost()
        {
            if (UseRemoteServer && !string.IsNullOrWhiteSpace(RemoteHost))
            {
                return RemoteHost.Trim();
            }
            return "127.0.0.1";
        }

        public int GetEffectivePort()
        {
            return BackendPort > 0 && BackendPort <= 65535 ? BackendPort : 8000;
        }

        public int GetEffectiveUdpPort()
        {
            return TelemetryUdpPort > 0 && TelemetryUdpPort <= 65535 ? TelemetryUdpPort : 20777;
        }
    }
}
