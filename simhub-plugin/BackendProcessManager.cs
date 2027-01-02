using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace SimRacingCoach.SimHubPlugin
{
    /// <summary>
    /// Static singleton manager for the Python FastAPI + Dashboard backend process.
    /// Kept static so SimHub's plugin rebuild on game-switch does NOT interrupt the backend,
    /// and cleanly takes over / stops externally started uvicorn processes on the configured port.
    /// </summary>
    public static class BackendProcessManager
    {
        private static readonly object SyncLock = new object();
        private static readonly Queue<string> LogLines = new Queue<string>();
        private const int MaxLogLines = 60;

        private static Process _process;
        private static bool _exitHookRegistered;
        private static bool _stopOnExit = true;
        private static int _lastPort = 8000;
        private static string _lastBindHost = "127.0.0.1";
        private static string _lastLogFilePath = string.Empty;
        private static string _lastError = string.Empty;
        private static string _cachedLanIp = string.Empty;
        private static long _cachedLanIpTicks;
        private static bool _cachedPortOpen;
        private static long _cachedPortTicks;

        public static string LastBindHost
        {
            get { lock (SyncLock) { return _lastBindHost; } }
        }

        public static string GetLocalLanIp()
        {
            long now = Stopwatch.GetTimestamp();
            if (!string.IsNullOrEmpty(_cachedLanIp) && (now - _cachedLanIpTicks) < Stopwatch.Frequency * 60)
            {
                return _cachedLanIp;
            }
            try
            {
                NetworkInterface[] nics = NetworkInterface.GetAllNetworkInterfaces();
                for (int i = 0; i < nics.Length; i++)
                {
                    NetworkInterface nic = nics[i];
                    if (nic.OperationalStatus != OperationalStatus.Up) continue;
                    if (nic.NetworkInterfaceType == NetworkInterfaceType.Loopback ||
                        nic.NetworkInterfaceType == NetworkInterfaceType.Tunnel) continue;

                    IPInterfaceProperties props = nic.GetIPProperties();
                    foreach (UnicastIPAddressInformation ua in props.UnicastAddresses)
                    {
                        if (ua.Address.AddressFamily == AddressFamily.InterNetwork)
                        {
                            string ip = ua.Address.ToString();
                            if (!ip.StartsWith("169.254.") && !ip.StartsWith("127."))
                            {
                                _cachedLanIp = ip;
                                _cachedLanIpTicks = now;
                                return ip;
                            }
                        }
                    }
                }
            }
            catch
            {
            }
            _cachedLanIp = "127.0.0.1";
            _cachedLanIpTicks = now;
            return _cachedLanIp;
        }

        public static string LastError
        {
            get { lock (SyncLock) { return _lastError; } }
        }

        public static bool IsManagedRunning
        {
            get
            {
                lock (SyncLock)
                {
                    return _process != null && !_process.HasExited;
                }
            }
        }

        public static int ManagedPid
        {
            get
            {
                lock (SyncLock)
                {
                    return (_process != null && !_process.HasExited) ? _process.Id : 0;
                }
            }
        }

        public static bool IsPortListening(int port)
        {
            return IsHostPortListening("127.0.0.1", port, 120);
        }

        public static bool IsHostPortListening(string host, int port, int timeoutMs)
        {
            try
            {
                string cleanHost = string.IsNullOrWhiteSpace(host) ? "127.0.0.1" : host.Trim();
                using (TcpClient client = new TcpClient())
                {
                    IAsyncResult res = client.BeginConnect(cleanHost, port, null, null);
                    bool ok = res.AsyncWaitHandle.WaitOne(timeoutMs);
                    if (ok && client.Connected)
                    {
                        client.EndConnect(res);
                        return true;
                    }
                }
            }
            catch
            {
            }
            return false;
        }

        public static bool IsBackendAvailable(int port)
        {
            if (IsManagedRunning) return true;
            long now = Stopwatch.GetTimestamp();
            if ((now - _cachedPortTicks) < Stopwatch.Frequency * 3)
            {
                return _cachedPortOpen;
            }
            _cachedPortOpen = IsPortListening(port);
            _cachedPortTicks = now;
            return _cachedPortOpen;
        }

        public static string GetLogsText()
        {
            StringBuilder sb = new StringBuilder();
            string logFile;
            lock (SyncLock)
            {
                foreach (string line in LogLines)
                {
                    sb.AppendLine(line);
                }
                logFile = _lastLogFilePath;
            }

            if (!string.IsNullOrEmpty(logFile) && File.Exists(logFile))
            {
                try
                {
                    List<string> tail = new List<string>();
                    using (FileStream fs = new FileStream(logFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                    using (StreamReader sr = new StreamReader(fs, Encoding.UTF8))
                    {
                        string l;
                        while ((l = sr.ReadLine()) != null)
                        {
                            tail.Add(l);
                            if (tail.Count > 35) tail.RemoveAt(0);
                        }
                    }
                    if (tail.Count > 0)
                    {
                        sb.AppendLine("--- backend.log ---");
                        for (int i = 0; i < tail.Count; i++)
                        {
                            sb.AppendLine(tail[i]);
                        }
                    }
                }
                catch
                {
                }
            }
            return sb.ToString();
        }

        public static void AppendLog(string line)
        {
            if (string.IsNullOrEmpty(line)) return;
            lock (SyncLock)
            {
                LogLines.Enqueue(line);
                while (LogLines.Count > MaxLogLines)
                {
                    LogLines.Dequeue();
                }
            }
        }

        public static bool Start(CoachPluginSettings settings)
        {
            if (settings == null) return false;

            lock (SyncLock)
            {
                _stopOnExit = settings.StopBackendOnExit;
                _lastPort = settings.BackendPort;
                RegisterExitHookLocked();

                if (_process != null && !_process.HasExited)
                {
                    return true;
                }

                if (IsPortListening(settings.BackendPort))
                {
                    _lastError = string.Empty;
                    AppendLog("[Plugin] Externes Backend laeuft bereits auf Port " + settings.BackendPort + " (klicke 'Neu starten' zum Uebernehmen).");
                    return true;
                }

                string root = (settings.ProjectRoot ?? string.Empty).Trim().Trim('"');
                if (string.IsNullOrWhiteSpace(root))
                {
                    _lastError = "Kein lokaler Projektordner konfiguriert. Bitte Projektordner waehlen oder auf Remote/Docker-Server umschalten.";
                    AppendLog("[FEHLER] " + _lastError);
                    return false;
                }
                string backendDir = Path.Combine(root, "backend");
                string pythonwExe = Path.Combine(backendDir, @".venv\Scripts\pythonw.exe");
                string pythonExe = File.Exists(pythonwExe)
                    ? pythonwExe
                    : Path.Combine(backendDir, @".venv\Scripts\python.exe");
                string launcherScript = Path.Combine(backendDir, "run_silent.py");
                _lastLogFilePath = Path.Combine(root, @"data\backend.log");

                if (!File.Exists(pythonExe))
                {
                    _lastError = "Python venv nicht gefunden: " + pythonExe;
                    AppendLog("[FEHLER] " + _lastError);
                    return false;
                }

                try
                {
                    string bindHost = settings.AllowLanAccess ? "0.0.0.0" : "127.0.0.1";
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = pythonExe;
                    psi.Arguments = File.Exists(launcherScript)
                        ? "\"run_silent.py\" --host " + bindHost + " --port " + settings.BackendPort
                        : "-m uvicorn app.main:app --host " + bindHost + " --port " + settings.BackendPort + " --no-access-log";
                    psi.WorkingDirectory = backendDir;
                    // CRITICAL: UseShellExecute = true prevents Windows handle inheritance (bInheritHandles = FALSE),
                    // so pythonw.exe NEVER inherits SimHub's UDP sockets (e.g. GT7 port 33740) or COM ports!
                    psi.UseShellExecute = true;
                    psi.WindowStyle = ProcessWindowStyle.Hidden;

                    Process proc = new Process();
                    proc.StartInfo = psi;
                    proc.EnableRaisingEvents = true;
                    proc.Exited += delegate
                    {
                        AppendLog("[Plugin] Backend-Prozess beendet.");
                    };

                    proc.Start();

                    _process = proc;
                    _lastBindHost = bindHost;
                    _cachedPortTicks = 0;
                    _lastError = string.Empty;
                    string urlHint = settings.AllowLanAccess
                        ? "http://" + GetLocalLanIp() + ":" + settings.BackendPort + " (LAN + Localhost)"
                        : "http://127.0.0.1:" + settings.BackendPort + " (nur Localhost)";
                    AppendLog("[Plugin] Backend gestartet (PID " + proc.Id + ", isolierte Handles) auf " + urlHint);
                    return true;
                }
                catch (Exception ex)
                {
                    _lastError = ex.Message;
                    AppendLog("[FEHLER] Start fehlgeschlagen: " + ex.Message);
                    return false;
                }
            }
        }

        public static void Stop(int port)
        {
            lock (SyncLock)
            {
                _lastPort = port;
                bool stoppedAny = false;

                if (_process != null)
                {
                    try
                    {
                        if (!_process.HasExited)
                        {
                            int pid = _process.Id;
                            _process.Kill();
                            _process.WaitForExit(1500);
                            stoppedAny = true;
                            AppendLog("[Plugin] Verwaltetes Backend (PID " + pid + ") gestoppt.");
                        }
                    }
                    catch (Exception ex)
                    {
                        AppendLog("[Plugin] Stop-Hinweis: " + ex.Message);
                    }
                    finally
                    {
                        try { _process.Dispose(); } catch { }
                        _process = null;
                    }
                }

                // Also cleanly terminate any externally started Python backend still bound to this port
                if (IsPortListening(port))
                {
                    int killedExt = KillExternalPythonOnPort(port);
                    if (killedExt > 0)
                    {
                        stoppedAny = true;
                        AppendLog("[Plugin] Externes Python-Backend auf Port " + port + " beendet (" + killedExt + " Prozess(e)).");
                    }
                    else
                    {
                        _lastError = "Port " + port + " wird von einem fremden Prozess belegt.";
                        AppendLog("[WARNUNG] " + _lastError);
                    }
                }

                // Wait briefly until port is released
                for (int i = 0; i < 15; i++)
                {
                    if (!IsPortListening(port)) break;
                    Thread.Sleep(100);
                }

                if (!stoppedAny && !IsPortListening(port))
                {
                    AppendLog("[Plugin] Backend ist gestoppt.");
                }
                _cachedPortTicks = 0;
            }
        }

        public static void Restart(CoachPluginSettings settings)
        {
            if (settings == null) return;
            Stop(settings.BackendPort);
            Start(settings);
        }

        public static void OpenDashboard(int port)
        {
            OpenDashboardHost("127.0.0.1", port);
        }

        public static void OpenDashboardHost(string host, int port)
        {
            try
            {
                string cleanHost = string.IsNullOrWhiteSpace(host) ? "127.0.0.1" : host.Trim();
                if (Uri.CheckHostName(cleanHost) == UriHostNameType.Unknown || port < 1 || port > 65535)
                {
                    AppendLog("[FEHLER] Ungueltiger Dashboard-Host oder Port: " + cleanHost + ":" + port);
                    return;
                }
                string url = (cleanHost.Contains(":") && !cleanHost.StartsWith("["))
                    ? "http://[" + cleanHost + "]:" + port
                    : "http://" + cleanHost + ":" + port;
                Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            }
            catch (Exception ex)
            {
                AppendLog("[FEHLER] Browser konnte nicht geoeffnet werden: " + ex.Message);
            }
        }

        private static int KillExternalPythonOnPort(int port)
        {
            int killed = 0;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = "netstat.exe";
                psi.Arguments = "-ano -p TCP";
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;

                string output;
                using (Process ns = Process.Start(psi))
                {
                    output = ns.StandardOutput.ReadToEnd();
                    ns.WaitForExit(2000);
                }

                HashSet<int> pids = new HashSet<int>();
                string portSuffix = ":" + port;
                string[] lines = output.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                for (int i = 0; i < lines.Length; i++)
                {
                    string line = lines[i].Trim();
                    if (line.IndexOf(portSuffix, StringComparison.Ordinal) < 0) continue;
                    if (line.IndexOf("LISTENING", StringComparison.OrdinalIgnoreCase) < 0 &&
                        line.IndexOf("ABH", StringComparison.OrdinalIgnoreCase) < 0) continue;

                    string[] cols = line.Split(new char[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                    if (cols.Length >= 5 && cols[1].EndsWith(portSuffix, StringComparison.Ordinal))
                    {
                        int pid;
                        if (int.TryParse(cols[cols.Length - 1], out pid) && pid > 0)
                        {
                            pids.Add(pid);
                        }
                    }
                }

                foreach (int pid in pids)
                {
                    try
                    {
                        Process p = Process.GetProcessById(pid);
                        string pname = (p.ProcessName ?? string.Empty).ToLowerInvariant();
                        // Safety check: ONLY terminate python/uvicorn processes!
                        if (pname.Contains("python") || pname.Contains("uvicorn"))
                        {
                            p.Kill();
                            p.WaitForExit(1500);
                            killed++;
                        }
                    }
                    catch
                    {
                    }
                }
            }
            catch (Exception ex)
            {
                AppendLog("[Plugin] Port-Pruefung fehlgeschlagen: " + ex.Message);
            }
            return killed;
        }

        private static void RegisterExitHookLocked()
        {
            if (_exitHookRegistered) return;
            _exitHookRegistered = true;
            AppDomain.CurrentDomain.ProcessExit += delegate
            {
                if (_stopOnExit)
                {
                    Stop(_lastPort);
                }
            };
        }
    }
}
