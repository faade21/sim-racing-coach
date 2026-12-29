using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

namespace SimRacingCoach.SimHubPlugin
{
    /// <summary>
    /// Native SimHub WPF control panel for managing the AI Coach backend (local OR remote/Docker),
    /// toggling direct Windows pit-radio audio playback, opening the dashboard, and inspecting UDP status.
    /// Written in pure C# WPF so it compiles cleanly with .NET 4.8 csc.exe (zero XAML toolchain issues).
    /// </summary>
    public class CoachSettingsControl : UserControl
    {
        private readonly CoachBridgePlugin _plugin;
        private readonly DispatcherTimer _timer;

        private readonly TextBlock _statusBadge;
        private readonly TextBox _lanUrlBox;
        private readonly TextBlock _udpStatsText;
        private readonly TextBlock _lastTipText;

        private readonly Button _btnStart;
        private readonly Button _btnStop;
        private readonly Button _btnRestart;

        private readonly CheckBox _useRemoteBox;
        private readonly StackPanel _remotePanel;
        private readonly TextBox _remoteHostBox;
        private readonly TextBox _backendPortBox;
        private readonly TextBox _udpPortBox;

        private readonly StackPanel _localPanel;
        private readonly TextBox _projectRootBox;
        private readonly CheckBox _autoStartBox;
        private readonly CheckBox _stopOnExitBox;
        private readonly CheckBox _allowLanBox;

        private readonly CheckBox _playWinAudioBox;
        private readonly CheckBox _muteRadioBox;
        private readonly TextBox _logBox;

        public CoachSettingsControl(CoachBridgePlugin plugin)
        {
            _plugin = plugin;

            ScrollViewer scroller = new ScrollViewer();
            scroller.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;

            StackPanel root = new StackPanel();
            root.Margin = new Thickness(16);

            // Title
            TextBlock title = new TextBlock();
            title.Text = "AI Racing Sim Driver Coach";
            title.FontSize = 20;
            title.FontWeight = FontWeights.Bold;
            title.Margin = new Thickness(0, 0, 0, 4);
            root.Children.Add(title);

            TextBlock subtitle = new TextBlock();
            subtitle.Text = "Verbindet SimHub bidirektional mit dem lokalen Backend oder einem Remote-/Docker-Server.";
            subtitle.Opacity = 0.75;
            subtitle.Margin = new Thickness(0, 0, 0, 14);
            root.Children.Add(subtitle);

            // Status Card
            Border statusCard = CreateCard();
            StackPanel statusStack = new StackPanel();

            _statusBadge = new TextBlock();
            _statusBadge.FontSize = 14;
            _statusBadge.FontWeight = FontWeights.SemiBold;
            statusStack.Children.Add(_statusBadge);

            _lanUrlBox = new TextBox();
            _lanUrlBox.IsReadOnly = true;
            _lanUrlBox.BorderThickness = new Thickness(0);
            _lanUrlBox.Background = Brushes.Transparent;
            _lanUrlBox.Foreground = new SolidColorBrush(Color.FromRgb(56, 189, 248));
            _lanUrlBox.FontFamily = new FontFamily("Consolas");
            _lanUrlBox.FontSize = 12;
            _lanUrlBox.Margin = new Thickness(0, 4, 0, 0);
            statusStack.Children.Add(_lanUrlBox);

            _udpStatsText = new TextBlock();
            _udpStatsText.Margin = new Thickness(0, 4, 0, 0);
            _udpStatsText.Opacity = 0.85;
            statusStack.Children.Add(_udpStatsText);

            _lastTipText = new TextBlock();
            _lastTipText.Margin = new Thickness(0, 4, 0, 0);
            _lastTipText.TextWrapping = TextWrapping.Wrap;
            _lastTipText.Opacity = 0.8;
            statusStack.Children.Add(_lastTipText);

            statusCard.Child = statusStack;
            root.Children.Add(statusCard);

            // Action Buttons
            WrapPanel btnPanel = new WrapPanel();
            btnPanel.Margin = new Thickness(0, 0, 0, 14);

            Button btnOpen = CreateButton("Analyse-Dashboard oeffnen", Color.FromRgb(14, 116, 144));
            btnOpen.Click += delegate
            {
                SaveFields();
                if (!_plugin.Settings.UseRemoteServer &&
                    !BackendProcessManager.IsBackendAvailable(_plugin.Settings.GetEffectivePort()))
                {
                    BackendProcessManager.Start(_plugin.Settings);
                }
                BackendProcessManager.OpenDashboardHost(
                    _plugin.Settings.GetEffectiveHost(),
                    _plugin.Settings.GetEffectivePort()
                );
                RefreshStatus();
            };
            btnPanel.Children.Add(btnOpen);

            _btnStart = CreateButton("Backend starten", Color.FromRgb(16, 124, 65));
            _btnStart.Click += delegate
            {
                SaveFields();
                BackendProcessManager.Start(_plugin.Settings);
                RefreshStatus();
            };
            btnPanel.Children.Add(_btnStart);

            _btnStop = CreateButton("Backend stoppen", Color.FromRgb(153, 27, 27));
            _btnStop.Click += delegate
            {
                BackendProcessManager.Stop(_plugin.Settings.GetEffectivePort());
                RefreshStatus();
            };
            btnPanel.Children.Add(_btnStop);

            _btnRestart = CreateButton("Neu starten", Color.FromRgb(55, 65, 81));
            _btnRestart.Click += delegate
            {
                SaveFields();
                BackendProcessManager.Restart(_plugin.Settings);
                RefreshStatus();
            };
            btnPanel.Children.Add(_btnRestart);

            root.Children.Add(btnPanel);

            // Configuration Card
            Border cfgCard = CreateCard();
            StackPanel cfgStack = new StackPanel();

            TextBlock cfgHeader = new TextBlock();
            cfgHeader.Text = "Server-Modus & Audio";
            cfgHeader.FontSize = 14;
            cfgHeader.FontWeight = FontWeights.SemiBold;
            cfgHeader.Margin = new Thickness(0, 0, 0, 8);
            cfgStack.Children.Add(cfgHeader);

            _useRemoteBox = new CheckBox();
            _useRemoteBox.Content = "Remote / Docker-Server verwenden (kein lokales Python-Backend starten)";
            _useRemoteBox.IsChecked = _plugin.Settings.UseRemoteServer;
            _useRemoteBox.FontWeight = FontWeights.SemiBold;
            _useRemoteBox.Margin = new Thickness(0, 0, 0, 8);
            _useRemoteBox.Checked += delegate { SaveFields(); UpdateModeVisibility(); _plugin.NotifyTargetChanged(); RefreshStatus(); };
            _useRemoteBox.Unchecked += delegate { SaveFields(); UpdateModeVisibility(); _plugin.NotifyTargetChanged(); RefreshStatus(); };
            cfgStack.Children.Add(_useRemoteBox);

            // Remote / Docker Server Fields
            _remotePanel = new StackPanel();
            _remotePanel.Margin = new Thickness(18, 0, 0, 10);

            Grid remoteGrid = new Grid();
            remoteGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(2, GridUnitType.Star) });
            remoteGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            remoteGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            StackPanel hostCol = new StackPanel();
            hostCol.Margin = new Thickness(0, 0, 8, 0);
            TextBlock hostLbl = new TextBlock { Text = "Docker / Server IP oder Hostname:", Margin = new Thickness(0, 0, 0, 3) };
            _remoteHostBox = new TextBox
            {
                Text = _plugin.Settings.RemoteHost ?? "127.0.0.1",
                Padding = new Thickness(6, 4, 6, 4),
                FontFamily = new FontFamily("Consolas")
            };
            _remoteHostBox.LostFocus += delegate { SaveFields(); _plugin.NotifyTargetChanged(); RefreshStatus(); };
            hostCol.Children.Add(hostLbl);
            hostCol.Children.Add(_remoteHostBox);
            Grid.SetColumn(hostCol, 0);
            remoteGrid.Children.Add(hostCol);

            StackPanel portCol = new StackPanel();
            portCol.Margin = new Thickness(0, 0, 8, 0);
            TextBlock portLbl = new TextBlock { Text = "HTTP-Port:", Margin = new Thickness(0, 0, 0, 3) };
            _backendPortBox = new TextBox
            {
                Text = _plugin.Settings.GetEffectivePort().ToString(),
                Padding = new Thickness(6, 4, 6, 4),
                FontFamily = new FontFamily("Consolas")
            };
            _backendPortBox.LostFocus += delegate { SaveFields(); _plugin.NotifyTargetChanged(); RefreshStatus(); };
            portCol.Children.Add(portLbl);
            portCol.Children.Add(_backendPortBox);
            Grid.SetColumn(portCol, 1);
            remoteGrid.Children.Add(portCol);

            StackPanel udpCol = new StackPanel();
            TextBlock udpLbl = new TextBlock { Text = "UDP-Port:", Margin = new Thickness(0, 0, 0, 3) };
            _udpPortBox = new TextBox
            {
                Text = _plugin.Settings.GetEffectiveUdpPort().ToString(),
                Padding = new Thickness(6, 4, 6, 4),
                FontFamily = new FontFamily("Consolas")
            };
            _udpPortBox.LostFocus += delegate { SaveFields(); _plugin.NotifyTargetChanged(); RefreshStatus(); };
            udpCol.Children.Add(udpLbl);
            udpCol.Children.Add(_udpPortBox);
            Grid.SetColumn(udpCol, 2);
            remoteGrid.Children.Add(udpCol);

            _remotePanel.Children.Add(remoteGrid);

            TextBlock remoteHint = new TextBlock();
            remoteHint.Text = "Hinweis: SimHub sendet Telemetrie, Lenkrad-Tasten & Status an diese IP und empfaengt Tipps, Spielwechsel & Audio-URLs auf UDP-Port 20778.";
            remoteHint.FontSize = 11;
            remoteHint.Opacity = 0.7;
            remoteHint.TextWrapping = TextWrapping.Wrap;
            remoteHint.Margin = new Thickness(0, 5, 0, 0);
            _remotePanel.Children.Add(remoteHint);

            cfgStack.Children.Add(_remotePanel);

            // Local Backend Settings
            _localPanel = new StackPanel();
            _localPanel.Margin = new Thickness(0, 0, 0, 8);

            TextBlock pathLabel = new TextBlock();
            pathLabel.Text = "Projekt-Ordner (enthaelt backend\\ und frontend\\dist\\):";
            pathLabel.Margin = new Thickness(0, 0, 0, 4);
            _localPanel.Children.Add(pathLabel);

            _projectRootBox = new TextBox();
            _projectRootBox.Text = _plugin.Settings.ProjectRoot ?? string.Empty;
            _projectRootBox.Padding = new Thickness(6, 4, 6, 4);
            _projectRootBox.Margin = new Thickness(0, 0, 0, 8);
            _projectRootBox.LostFocus += delegate { SaveFields(); };
            _localPanel.Children.Add(_projectRootBox);

            _autoStartBox = new CheckBox();
            _autoStartBox.Content = "Backend automatisch beim SimHub-Start im Hintergrund starten";
            _autoStartBox.IsChecked = _plugin.Settings.AutoStartBackend;
            _autoStartBox.Margin = new Thickness(0, 0, 0, 6);
            _autoStartBox.Checked += delegate { SaveFields(); };
            _autoStartBox.Unchecked += delegate { SaveFields(); };
            _localPanel.Children.Add(_autoStartBox);

            _stopOnExitBox = new CheckBox();
            _stopOnExitBox.Content = "Backend automatisch beenden, wenn SimHub geschlossen wird";
            _stopOnExitBox.IsChecked = _plugin.Settings.StopBackendOnExit;
            _stopOnExitBox.Margin = new Thickness(0, 0, 0, 6);
            _stopOnExitBox.Checked += delegate { SaveFields(); };
            _stopOnExitBox.Unchecked += delegate { SaveFields(); };
            _localPanel.Children.Add(_stopOnExitBox);

            _allowLanBox = new CheckBox();
            _allowLanBox.Content = "Im lokalen Netzwerk erreichbar machen (0.0.0.0 — z. B. fuer Tablet/Zweit-PC, startet Backend neu)";
            _allowLanBox.IsChecked = _plugin.Settings.AllowLanAccess;
            _allowLanBox.Margin = new Thickness(0, 0, 0, 4);
            _allowLanBox.Checked += delegate
            {
                SaveFields();
                if (BackendProcessManager.IsBackendAvailable(_plugin.Settings.GetEffectivePort()))
                {
                    BackendProcessManager.Restart(_plugin.Settings);
                }
                RefreshStatus();
            };
            _allowLanBox.Unchecked += delegate
            {
                SaveFields();
                if (BackendProcessManager.IsBackendAvailable(_plugin.Settings.GetEffectivePort()))
                {
                    BackendProcessManager.Restart(_plugin.Settings);
                }
                RefreshStatus();
            };
            _localPanel.Children.Add(_allowLanBox);

            cfgStack.Children.Add(_localPanel);

            // Audio Controls (available in BOTH Local and Remote/Docker modes!)
            _playWinAudioBox = new CheckBox();
            _playWinAudioBox.Content = "Boxenfunk-Audio direkt ueber Windows (SimHub) abspielen (ideal fuer Docker/VR ohne Browser)";
            _playWinAudioBox.IsChecked = _plugin.Settings.PlayWindowsAudio;
            _playWinAudioBox.Margin = new Thickness(0, 4, 0, 6);
            _playWinAudioBox.Checked += delegate { _plugin.SetPlayWindowsAudio(true); RefreshStatus(); };
            _playWinAudioBox.Unchecked += delegate { _plugin.SetPlayWindowsAudio(false); RefreshStatus(); };
            cfgStack.Children.Add(_playWinAudioBox);

            _muteRadioBox = new CheckBox();
            _muteRadioBox.Content = "Boxenfunk stumm schalten (auch per Lenkrad-Action 'ToggleRadioMute' mappbar)";
            _muteRadioBox.IsChecked = _plugin.IsRadioMuted;
            _muteRadioBox.Checked += delegate { _plugin.SetRadioMuted(true); };
            _muteRadioBox.Unchecked += delegate { _plugin.SetRadioMuted(false); };
            cfgStack.Children.Add(_muteRadioBox);

            cfgCard.Child = cfgStack;
            root.Children.Add(cfgCard);

            // Live Log Viewer
            TextBlock logLabel = new TextBlock();
            logLabel.Text = "Backend-Protokoll (Live)";
            logLabel.FontWeight = FontWeights.SemiBold;
            logLabel.Margin = new Thickness(0, 4, 0, 4);
            root.Children.Add(logLabel);

            _logBox = new TextBox();
            _logBox.IsReadOnly = true;
            _logBox.Height = 160;
            _logBox.FontFamily = new FontFamily("Consolas");
            _logBox.FontSize = 11;
            _logBox.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            _logBox.HorizontalScrollBarVisibility = ScrollBarVisibility.Auto;
            _logBox.Background = new SolidColorBrush(Color.FromRgb(13, 17, 25));
            _logBox.Foreground = new SolidColorBrush(Color.FromRgb(203, 213, 225));
            _logBox.Padding = new Thickness(6);
            root.Children.Add(_logBox);

            scroller.Content = root;
            this.Content = scroller;

            _timer = new DispatcherTimer();
            _timer.Interval = TimeSpan.FromSeconds(2);
            _timer.Tick += delegate { RefreshStatus(); };
            this.Loaded += delegate { UpdateModeVisibility(); RefreshStatus(); if (this.IsVisible) _timer.Start(); };
            this.Unloaded += delegate { _timer.Stop(); };
            this.IsVisibleChanged += delegate
            {
                if (this.IsVisible) { UpdateModeVisibility(); RefreshStatus(); _timer.Start(); }
                else { _timer.Stop(); }
            };

            UpdateModeVisibility();
            RefreshStatus();
        }

        private void UpdateModeVisibility()
        {
            bool remote = _useRemoteBox.IsChecked == true;
            _remotePanel.Visibility = remote ? Visibility.Visible : Visibility.Collapsed;
            _localPanel.Visibility = remote ? Visibility.Collapsed : Visibility.Visible;
            _btnStart.Visibility = remote ? Visibility.Collapsed : Visibility.Visible;
            _btnStop.Visibility = remote ? Visibility.Collapsed : Visibility.Visible;
            _btnRestart.Visibility = remote ? Visibility.Collapsed : Visibility.Visible;
        }

        private void SaveFields()
        {
            _plugin.Settings.UseRemoteServer = _useRemoteBox.IsChecked == true;
            _plugin.Settings.RemoteHost = (_remoteHostBox.Text ?? "127.0.0.1").Trim();
            int parsedPort;
            if (int.TryParse((_backendPortBox.Text ?? string.Empty).Trim(), out parsedPort) && parsedPort > 0 && parsedPort <= 65535)
            {
                _plugin.Settings.BackendPort = parsedPort;
            }
            int parsedUdp;
            if (int.TryParse((_udpPortBox.Text ?? string.Empty).Trim(), out parsedUdp) && parsedUdp > 0 && parsedUdp <= 65535)
            {
                _plugin.Settings.TelemetryUdpPort = parsedUdp;
            }
            _plugin.Settings.ProjectRoot = (_projectRootBox.Text ?? string.Empty).Trim();
            _plugin.Settings.AutoStartBackend = _autoStartBox.IsChecked == true;
            _plugin.Settings.StopBackendOnExit = _stopOnExitBox.IsChecked == true;
            _plugin.Settings.AllowLanAccess = _allowLanBox.IsChecked == true;
            _plugin.Settings.PlayWindowsAudio = _playWinAudioBox.IsChecked == true;
            _plugin.SaveSettingsNow();
        }

        private void RefreshStatus()
        {
            string host = _plugin.Settings.GetEffectiveHost();
            int port = _plugin.Settings.GetEffectivePort();
            int udpPort = _plugin.Settings.GetEffectiveUdpPort();

            if (_plugin.Settings.UseRemoteServer)
            {
                bool reachable = _plugin.IsBackendConnected || BackendProcessManager.IsHostPortListening(host, port, 180);
                if (reachable)
                {
                    _statusBadge.Text = "● Remote / Docker-Server VERBUNDEN (" + host + ":" + port + ")";
                    _statusBadge.Foreground = new SolidColorBrush(Color.FromRgb(52, 211, 153));
                }
                else
                {
                    _statusBadge.Text = "● Remote / Docker-Server NICHT ERREICHBAR (" + host + ":" + port + ")";
                    _statusBadge.Foreground = new SolidColorBrush(Color.FromRgb(251, 191, 36));
                }
                _lanUrlBox.Text = "Remote Dashboard: http://" + host + ":" + port;
            }
            else
            {
                bool running = BackendProcessManager.IsBackendAvailable(port);
                if (running)
                {
                    string mode = BackendProcessManager.IsManagedRunning
                        ? "von SimHub verwaltet, PID " + BackendProcessManager.ManagedPid
                        : "extern gestartet — klicke 'Neu starten' zum Uebernehmen";
                    _statusBadge.Text = "● Backend AKTIV (" + mode + ")";
                    _statusBadge.Foreground = new SolidColorBrush(Color.FromRgb(52, 211, 153));
                }
                else if (!string.IsNullOrEmpty(BackendProcessManager.LastError))
                {
                    _statusBadge.Text = "● Fehler: " + BackendProcessManager.LastError;
                    _statusBadge.Foreground = new SolidColorBrush(Color.FromRgb(248, 113, 113));
                }
                else
                {
                    _statusBadge.Text = "● Backend GESTOPPT";
                    _statusBadge.Foreground = new SolidColorBrush(Color.FromRgb(251, 191, 36));
                }

                if (_plugin.Settings.AllowLanAccess)
                {
                    string lanIp = BackendProcessManager.GetLocalLanIp();
                    _lanUrlBox.Text = "Lokal: http://127.0.0.1:" + port + "   |   Netzwerk (Tablet/PC): http://" + lanIp + ":" + port;
                }
                else
                {
                    _lanUrlBox.Text = "Nur lokal erreichbar: http://127.0.0.1:" + port + " (LAN-Zugriff deaktiviert)";
                }
            }

            _udpStatsText.Text = string.Format(
                "SimHub UDP ({0}:{1}): {2} Pakete | Rueckkanal (Port 20778): {3} | Windows-Ton: {4}",
                host,
                udpPort,
                _plugin.SentPacketCount,
                _plugin.IsBackendConnected ? "Verbunden" : "Wartet...",
                _plugin.Settings.PlayWindowsAudio ? "EIN" : "AUS"
            );

            _lastTipText.Text = string.IsNullOrEmpty(_plugin.LastLapTipText)
                ? "Letzter Boxenfunk: (noch keine Runde abgeschlossen)"
                : "Letzter Boxenfunk: " + _plugin.LastLapTipText;

            if (_muteRadioBox.IsChecked != _plugin.IsRadioMuted)
            {
                _muteRadioBox.IsChecked = _plugin.IsRadioMuted;
            }
            if (_playWinAudioBox.IsChecked != _plugin.Settings.PlayWindowsAudio)
            {
                _playWinAudioBox.IsChecked = _plugin.Settings.PlayWindowsAudio;
            }

            string logs = _plugin.Settings.UseRemoteServer
                ? "[Remote-Modus] Lokales Backend-Log deaktiviert. Logs befinden sich im Docker-Container (docker compose logs -f)."
                : BackendProcessManager.GetLogsText();
            if (_logBox.Text != logs)
            {
                _logBox.Text = logs;
                _logBox.ScrollToEnd();
            }
        }

        private static Border CreateCard()
        {
            Border card = new Border();
            card.Background = new SolidColorBrush(Color.FromArgb(40, 255, 255, 255));
            card.BorderBrush = new SolidColorBrush(Color.FromArgb(60, 255, 255, 255));
            card.BorderThickness = new Thickness(1);
            card.CornerRadius = new CornerRadius(6);
            card.Padding = new Thickness(12);
            card.Margin = new Thickness(0, 0, 0, 12);
            return card;
        }

        private static Button CreateButton(string label, Color bg)
        {
            Button btn = new Button();
            btn.Content = label;
            btn.Padding = new Thickness(14, 7, 14, 7);
            btn.Margin = new Thickness(0, 0, 8, 6);
            btn.FontWeight = FontWeights.SemiBold;
            btn.Background = new SolidColorBrush(bg);
            btn.Foreground = Brushes.White;
            btn.BorderThickness = new Thickness(0);
            return btn;
        }
    }
}
