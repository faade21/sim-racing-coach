param(
    [string]$SimHubPath = "C:\Program Files (x86)\SimHub",
    [switch]$Install
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$outDir = Join-Path $scriptDir "bin\Release"
$outDll = Join-Path $outDir "SimRacingCoach.SimHubPlugin.dll"

if (-not (Test-Path $outDir)) {
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
}

$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$wpfDir = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF"
if (-not (Test-Path $csc)) {
    throw "C# compiler not found at $csc"
}

$simHubPlugins = Join-Path $SimHubPath "SimHub.Plugins.dll"
$gameReader = Join-Path $SimHubPath "GameReaderCommon.dll"
$simHubLogging = Join-Path $SimHubPath "SimHub.Logging.dll"
$log4net = Join-Path $SimHubPath "log4net.dll"

foreach ($dll in @($simHubPlugins, $gameReader, $simHubLogging, $log4net)) {
    if (-not (Test-Path $dll)) {
        throw "Required SimHub assembly not found: $dll"
    }
}

$srcFiles = @(
    (Join-Path $scriptDir "CoachPluginSettings.cs"),
    (Join-Path $scriptDir "BackendProcessManager.cs"),
    (Join-Path $scriptDir "CoachSettingsControl.cs"),
    (Join-Path $scriptDir "TelemetryFrame.cs"),
    (Join-Path $scriptDir "CoachBridgePlugin.cs")
)

Write-Host "Compiling SimRacingCoach.SimHubPlugin.dll (with SimHub WPF Control Panel)..."
& $csc /nologo /target:library /optimize+ `
    /out:$outDll `
    /r:System.dll `
    /r:System.Core.dll `
    /r:System.Xaml.dll `
    /r:"$wpfDir\PresentationCore.dll" `
    /r:"$wpfDir\PresentationFramework.dll" `
    /r:"$wpfDir\WindowsBase.dll" `
    /r:$simHubPlugins `
    /r:$gameReader `
    /r:$simHubLogging `
    /r:$log4net `
    $srcFiles

if ($LASTEXITCODE -ne 0) {
    throw "Compilation failed with exit code $LASTEXITCODE"
}

Write-Host "Build succeeded: $outDll"

if ($Install) {
    $dest = Join-Path $SimHubPath "SimRacingCoach.SimHubPlugin.dll"
    Write-Host "Installing plugin to $dest ..."
    Copy-Item -Path $outDll -Destination $dest -Force

    # Ensure Windows Firewall allows Private-network access to Dashboard (TCP 8000) and Remote/Docker feedback (UDP 20778)
    $ruleName = "AI Racing Sim Coach Dashboard (TCP 8000)"
    if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
        Write-Host "Adding Windows Firewall rule (Private network, TCP 8000)..."
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort 8000 -Profile Private -Action Allow | Out-Null
    }
    $udpRuleName = "AI Racing Sim Coach Feedback (UDP 20778)"
    if (-not (Get-NetFirewallRule -DisplayName $udpRuleName -ErrorAction SilentlyContinue)) {
        Write-Host "Adding Windows Firewall rule (Private network, UDP 20778)..."
        New-NetFirewallRule -DisplayName $udpRuleName -Direction Inbound -Protocol UDP -LocalPort 20778 -Profile Private -Action Allow | Out-Null
    }

    Write-Host "Installed! Restart SimHub and enable 'AI Racing Coach Bridge' under Settings -> Plugins."
}
