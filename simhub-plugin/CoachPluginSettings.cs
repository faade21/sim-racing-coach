using System;

namespace SimRacingCoach.SimHubPlugin
{
    public class CoachPluginSettings
    {
        public string ProjectRoot = @"c:\Users\faade\Projekte\sim racing coach";
        public bool AutoStartBackend = true;
        public bool StopBackendOnExit = true;
        public bool AllowLanAccess = false;
        public int BackendPort = 8000;
        public bool RadioMuted = false;
    }
}
