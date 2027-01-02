param(
    [string]$SimHubPath = "C:\Program Files (x86)\SimHub"
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$buildScript = Join-Path $scriptDir "build_and_install.ps1"

function Refresh-ProcessPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = ($machinePath, $userPath | Where-Object { $_ }) -join ";"
}

function Ensure-WingetAvailable {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "winget wurde nicht gefunden. Bitte installiere die fehlende Abhaengigkeit manuell oder aktualisiere den App-Installer aus dem Microsoft Store."
    }
}

function Find-Python3 {
    Refresh-ProcessPath
    foreach ($ver in @("-3.12", "-3.11", "-3.10")) {
        $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
        if ($pyLauncher) {
            try {
                $exe = (& py $ver -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
                if ($exe -and (Test-Path $exe.Trim())) {
                    return $exe.Trim()
                }
            } catch {}
        }
    }
    foreach ($cmd in @("python", "python3")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found -and $found.Source -notlike "*WindowsApps*") {
            try {
                $ok = (& $found.Source -c "import sys; print(1 if sys.version_info >= (3, 10) else 0)" 2>$null | Select-Object -First 1)
                if ($ok -and $ok.Trim() -eq "1") {
                    return $found.Source
                }
            } catch {}
        }
    }
    foreach ($candidate in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files\Python311\python.exe"
    )) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Find-Npm {
    Refresh-ProcessPath
    foreach ($candidate in @(
        "C:\Program Files\nodejs\npm.cmd",
        "$env:ProgramFiles\nodejs\npm.cmd"
    )) {
        if (Test-Path $candidate) { return $candidate }
    }
    $found = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    $found2 = Get-Command npm -ErrorAction SilentlyContinue
    if ($found2) { return $found2.Source }
    return $null
}

function Load-Or-DefaultSettings([string]$settingsFile) {
    $defaults = [ordered]@{
        ProjectRoot      = ""
        UseRemoteServer  = $true
        RemoteHost       = "127.0.0.1"
        BackendPort      = 8000
        TelemetryUdpPort = 20777
        AutoStartBackend = $true
        StopBackendOnExit = $true
        AllowLanAccess   = $false
        PlayWindowsAudio = $false
        RadioMuted       = $false
    }
    if (Test-Path $settingsFile) {
        try {
            $existing = Get-Content -Path $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
            foreach ($key in @($defaults.Keys)) {
                if ($null -ne $existing.PSObject.Properties[$key]) {
                    $defaults[$key] = $existing.$key
                }
            }
        } catch {
            Write-Host "Hinweis: Bestehende Plugin-Settings konnten nicht gelesen werden, lege neue an." -ForegroundColor Yellow
        }
    }
    return $defaults
}

function Save-PluginSettings([string]$simHubDir, [hashtable]$cfg) {
    $commonDir = Join-Path $simHubDir "PluginsData\Common"
    if (-not (Test-Path $commonDir)) {
        New-Item -ItemType Directory -Path $commonDir -Force | Out-Null
    }
    $settingsFile = Join-Path $commonDir "CoachBridgePlugin.GeneralSettings.json"
    $json = $cfg | ConvertTo-Json -Compress
    [System.IO.File]::WriteAllText($settingsFile, $json, [System.Text.UTF8Encoding]::new($false))
    Write-Host "Plugin-Konfiguration gespeichert: $settingsFile" -ForegroundColor Green
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  AI Racing Sim Coach - Windows Installationsroutine" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

# 1. SimHub-Pfad pruefen
while (-not (Test-Path (Join-Path $SimHubPath "SimHub.Plugins.dll"))) {
    Write-Host "SimHub wurde nicht unter '$SimHubPath' gefunden." -ForegroundColor Yellow
    $inputPath = Read-Host "Bitte SimHub-Installationsordner eingeben (oder Enter zum Abbrechen)"
    if ([string]::IsNullOrWhiteSpace($inputPath)) {
        throw "Installation abgebrochen: SimHub-Pfad wird benoetigt."
    }
    $SimHubPath = $inputPath.Trim().Trim('"')
}
Write-Host "SimHub gefunden: $SimHubPath" -ForegroundColor Green

# 2. Laufendes SimHub erkennen
$simHubProc = Get-Process -Name "SimHubWPF" -ErrorAction SilentlyContinue
if ($simHubProc) {
    Write-Host ""
    Write-Host "SimHub laeuft aktuell. Zum Installieren der Plugin-DLL muss SimHub geschlossen sein." -ForegroundColor Yellow
    $stopAns = Read-Host "SimHub jetzt automatisch beenden? [J/n]"
    if ([string]::IsNullOrWhiteSpace($stopAns) -or $stopAns.Trim().ToLower() -in @("j", "ja", "y", "yes")) {
        $simHubProc | Stop-Process -Force
        Start-Sleep -Seconds 2
        Write-Host "SimHub wurde beendet." -ForegroundColor Green
    } else {
        Read-Host "Bitte SimHub manuell schliessen und danach ENTER druecken" | Out-Null
    }
}

# 3. Modus waehlen (Remote/Docker vs. Lokal)
$hasFullRepo = (Test-Path (Join-Path $repoRoot "backend\requirements.txt")) -and (Test-Path (Join-Path $repoRoot "frontend\package.json"))
$settingsPath = Join-Path $SimHubPath "PluginsData\Common\CoachBridgePlugin.GeneralSettings.json"
$cfg = Load-Or-DefaultSettings $settingsPath

$mode = "1"
if ($hasFullRepo) {
    Write-Host ""
    Write-Host "Wie moechtest du AI Racing Sim Coach betreiben?" -ForegroundColor Cyan
    Write-Host "  [1] Remote / Docker-Server  (Backend laeuft auf Server/NAS/Docker - nur SimHub-Plugin hier)"
    Write-Host "  [2] Lokal auf diesem PC     (Installiert Python, Node.js, Backend, Dashboard & SimHub-Plugin)"
    Write-Host ""
    $choice = Read-Host "Auswahl [1/2] (Standard: 1)"
    if ($choice.Trim() -eq "2") {
        $mode = "2"
    }
} else {
    Write-Host ""
    Write-Host "Plugin-Paket erkannt (ohne lokales Backend) -> Remote / Docker-Modus." -ForegroundColor Cyan
    $mode = "1"
}

if ($mode -eq "1") {
    Write-Host ""
    Write-Host "--- Remote / Docker-Server Konfiguration ---" -ForegroundColor Cyan
    $defaultHost = if ($cfg.RemoteHost -and $cfg.RemoteHost -ne "127.0.0.1") { $cfg.RemoteHost } else { "192.168.178.50" }
    $hostInput = Read-Host "Server-IP oder Hostname (Standard: $defaultHost)"
    $remoteHost = if ([string]::IsNullOrWhiteSpace($hostInput)) { $defaultHost } else { $hostInput.Trim() }

    $defaultPort = if ($cfg.BackendPort -gt 0) { [string]$cfg.BackendPort } else { "8000" }
    $portInput = Read-Host "Backend-Port (Standard: $defaultPort)"
    $backendPort = if ([string]::IsNullOrWhiteSpace($portInput)) { [int]$defaultPort } else { [int]$portInput.Trim() }

    # Kurzer Health-Check
    $healthUrl = "http://${remoteHost}:${backendPort}/api/health"
    Write-Host "Pruefe Erreichbarkeit von $healthUrl ..."
    try {
        $resp = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 4
        if ($resp.StatusCode -eq 200) {
            Write-Host "Server erreichbar (HTTP 200)!" -ForegroundColor Green
        }
    } catch {
        Write-Host "Hinweis: Server aktuell nicht erreichbar ($healthUrl). Du kannst ihn spaeter starten oder die Adresse in SimHub anpassen." -ForegroundColor Yellow
    }

    Write-Host ""
    & $buildScript -SimHubPath $SimHubPath -Install

    $cfg.UseRemoteServer = $true
    $cfg.RemoteHost = $remoteHost
    $cfg.BackendPort = $backendPort
    $cfg.ProjectRoot = ""
    Save-PluginSettings $SimHubPath $cfg

    Write-Host ""
    Write-Host "Fertig! SimHub-Plugin wurde fuer Remote-Server '${remoteHost}:${backendPort}' eingerichtet." -ForegroundColor Green
    Write-Host "Bitte SimHub jetzt starten und unter Settings -> Plugins 'AI Racing Coach Bridge' aktivieren."
}
else {
    Write-Host ""
    Write-Host "--- Lokale Vollinstallation auf diesem Windows-PC ---" -ForegroundColor Cyan

    # A) Python 3.10+ pruefen / per winget installieren
    $pythonExe = Find-Python3
    if (-not $pythonExe) {
        Write-Host "Python 3.10+ nicht gefunden. Installiere Python 3.12 ueber winget..." -ForegroundColor Yellow
        Ensure-WingetAvailable
        & winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        $pythonExe = Find-Python3
        if (-not $pythonExe) {
            throw "Python 3.12 wurde installiert, aber noch nicht im PATH gefunden. Bitte Installer einmal neu starten."
        }
    }
    Write-Host "Python gefunden: $pythonExe" -ForegroundColor Green

    # B) Node.js / npm pruefen / per winget installieren
    $npmCmd = Find-Npm
    if (-not $npmCmd) {
        Write-Host "Node.js / npm nicht gefunden. Installiere Node.js LTS ueber winget..." -ForegroundColor Yellow
        Ensure-WingetAvailable
        & winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
        $npmCmd = Find-Npm
        if (-not $npmCmd) {
            throw "Node.js wurde installiert, aber npm noch nicht im PATH gefunden. Bitte Installer einmal neu starten."
        }
    }
    Write-Host "npm gefunden: $npmCmd" -ForegroundColor Green

    # C) Python Virtual Environment + Backend-Abhaengigkeiten
    $backendDir = Join-Path $repoRoot "backend"
    $venvDir = Join-Path $backendDir ".venv"
    $venvPython = Join-Path $venvDir "Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        Write-Host "Erstelle Python Virtual Environment unter $venvDir ..." -ForegroundColor Cyan
        & $pythonExe -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw "Konnte Python venv nicht erstellen." }
    }
    Write-Host "Installiere Python-Abhaengigkeiten (requirements.txt)..." -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r (Join-Path $backendDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install fehlgeschlagen." }

    # D) Frontend bauen (damit FastAPI das Dashboard direkt ausliefert)
    $frontendDir = Join-Path $repoRoot "frontend"
    Write-Host "Installiere Frontend-Abhaengigkeiten und baue Dashboard..." -ForegroundColor Cyan
    Push-Location $frontendDir
    try {
        if (Test-Path (Join-Path $frontendDir "package-lock.json")) {
            & $npmCmd ci
        } else {
            & $npmCmd install
        }
        if ($LASTEXITCODE -ne 0) { throw "npm install/ci fehlgeschlagen." }
        & $npmCmd run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend-Build fehlgeschlagen." }
    } finally {
        Pop-Location
    }

    # E) SimHub-Plugin kompilieren & installieren
    Write-Host ""
    & $buildScript -SimHubPath $SimHubPath -Install

    # F) Plugin-Settings mit lokalem Projektpfad schreiben
    $cfg.UseRemoteServer = $false
    $cfg.ProjectRoot = $repoRoot
    $cfg.AutoStartBackend = $true
    $cfg.BackendPort = 8000
    Save-PluginSettings $SimHubPath $cfg

    Write-Host ""
    Write-Host "Fertig! Lokales Backend, Dashboard und SimHub-Plugin sind komplett eingerichtet." -ForegroundColor Green
    Write-Host "Projektpfad: $repoRoot"
    Write-Host "Bitte SimHub jetzt starten und unter Settings -> Plugins 'AI Racing Coach Bridge' aktivieren."
}
