using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

namespace SimRacingCoach.SimHubPlugin
{
    /// <summary>
    /// Native SimHub WPF control panel for managing the AI Coach backend,
    /// opening the analysis dashboard, and inspecting live UDP telemetry.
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
        private readonly TextBox _projectRootBox;
        private readonly CheckBox _autoStartBox;
        private readonly CheckBox _stopOnExitBox;
        private readonly CheckBox _allowLanBox;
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
            subtitle.Text = "Verwaltet das Python Analyse-Backend & Dashboard direkt aus SimHub (ohne PowerShell-Fenster).";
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
                if (!BackendProcessManager.IsBackendAvailable(_plugin.Settings.BackendPort))
                {
                    BackendProcessManager.Start(_plugin.Settings);
                }
                BackendProcessManager.OpenDashboard(_plugin.Settings.BackendPort);
                RefreshStatus();
            };
            btnPanel.Children.Add(btnOpen);

            Button btnStart = CreateButton("Backend starten", Color.FromRgb(16, 124, 65));
            btnStart.Click += delegate
            {
                SaveFields();
                BackendProcessManager.Start(_plugin.Settings);
                RefreshStatus();
            };
            btnPanel.Children.Add(btnStart);

            Button btnStop = CreateButton("Backend stoppen", Color.FromRgb(153, 27, 27));
            btnStop.Click += delegate
            {
                BackendProcessManager.Stop(_plugin.Settings.BackendPort);
                RefreshStatus();
            };
            btnPanel.Children.Add(btnStop);

            Button btnRestart = CreateButton("Neu starten", Color.FromRgb(55, 65, 81));
            btnRestart.Click += delegate
            {
                SaveFields();
                BackendProcessManager.Restart(_plugin.Settings);
                RefreshStatus();
            };
            btnPanel.Children.Add(btnRestart);

            root.Children.Add(btnPanel);

            // Configuration Card
            Border cfgCard = CreateCard();
            StackPanel cfgStack = new StackPanel();

            TextBlock cfgHeader = new TextBlock();
            cfgHeader.Text = "Einstellungen";
            cfgHeader.FontSize = 14;
            cfgHeader.FontWeight = FontWeights.SemiBold;
            cfgHeader.Margin = new Thickness(0, 0, 0, 8);
            cfgStack.Children.Add(cfgHeader);

            TextBlock pathLabel = new TextBlock();
            pathLabel.Text = "Projekt-Ordner (enthält backend\\ und frontend\\dist\\):";
            pathLabel.Margin = new Thickness(0, 0, 0, 4);
            cfgStack.Children.Add(pathLabel);

            _projectRootBox = new TextBox();
            _projectRootBox.Text = _plugin.Settings.ProjectRoot ?? string.Empty;
            _projectRootBox.Padding = new Thickness(6, 4, 6, 4);
            _projectRootBox.Margin = new Thickness(0, 0, 0, 10);
            _projectRootBox.LostFocus += delegate { SaveFields(); };
            cfgStack.Children.Add(_projectRootBox);

            _autoStartBox = new CheckBox();
            _autoStartBox.Content = "Backend automatisch beim SimHub-Start im Hintergrund starten";
            _autoStartBox.IsChecked = _plugin.Settings.AutoStartBackend;
            _autoStartBox.Margin = new Thickness(0, 0, 0, 6);
            _autoStartBox.Checked += delegate { SaveFields(); };
            _autoStartBox.Unchecked += delegate { SaveFields(); };
            cfgStack.Children.Add(_autoStartBox);

            _stopOnExitBox = new CheckBox();
            _stopOnExitBox.Content = "Backend automatisch beenden, wenn SimHub geschlossen wird";
            _stopOnExitBox.IsChecked = _plugin.Settings.StopBackendOnExit;
            _stopOnExitBox.Margin = new Thickness(0, 0, 0, 6);
            _stopOnExitBox.Checked += delegate { SaveFields(); };
            _stopOnExitBox.Unchecked += delegate { SaveFields(); };
            cfgStack.Children.Add(_stopOnExitBox);

            _allowLanBox = new CheckBox();
            _allowLanBox.Content = "Im lokalen Netzwerk erreichbar machen (0.0.0.0 — z. B. fuer Tablet/Zweit-PC, startet Backend neu)";
            _allowLanBox.IsChecked = _plugin.Settings.AllowLanAccess;
            _allowLanBox.Margin = new Thickness(0, 0, 0, 6);
            _allowLanBox.Checked += delegate
            {
                SaveFields();
                if (BackendProcessManager.IsBackendAvailable(_plugin.Settings.BackendPort))
                {
                    BackendProcessManager.Restart(_plugin.Settings);
                }
                RefreshStatus();
            };
            _allowLanBox.Unchecked += delegate
            {
                SaveFields();
                if (BackendProcessManager.IsBackendAvailable(_plugin.Settings.BackendPort))
                {
                    BackendProcessManager.Restart(_plugin.Settings);
                }
                RefreshStatus();
            };
            cfgStack.Children.Add(_allowLanBox);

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
            _logBox.Height = 170;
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
            this.Loaded += delegate { RefreshStatus(); if (this.IsVisible) _timer.Start(); };
            this.Unloaded += delegate { _timer.Stop(); };
            this.IsVisibleChanged += delegate
            {
                if (this.IsVisible) { RefreshStatus(); _timer.Start(); }
                else { _timer.Stop(); }
            };

            RefreshStatus();
        }

        private void SaveFields()
        {
            _plugin.Settings.ProjectRoot = (_projectRootBox.Text ?? string.Empty).Trim();
            _plugin.Settings.AutoStartBackend = _autoStartBox.IsChecked == true;
            _plugin.Settings.StopBackendOnExit = _stopOnExitBox.IsChecked == true;
            _plugin.Settings.AllowLanAccess = _allowLanBox.IsChecked == true;
            _plugin.SaveSettingsNow();
        }

        private void RefreshStatus()
        {
            int port = _plugin.Settings.BackendPort;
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

            _udpStatsText.Text = string.Format(
                "SimHub UDP-Stream (Port 20777): {0} Pakete gesendet | Backend-Rueckkanal: {1}",
                _plugin.SentPacketCount,
                _plugin.IsBackendConnected ? "Verbunden" : "Wartet auf Telemetrie"
            );

            _lastTipText.Text = string.IsNullOrEmpty(_plugin.LastLapTipText)
                ? "Letzter Boxenfunk: (noch keine Runde abgeschlossen)"
                : "Letzter Boxenfunk: " + _plugin.LastLapTipText;

            if (_muteRadioBox.IsChecked != _plugin.IsRadioMuted)
            {
                _muteRadioBox.IsChecked = _plugin.IsRadioMuted;
            }

            string logs = BackendProcessManager.GetLogsText();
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
