param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$pythonExe = Join-Path $root "backend\.venv\Scripts\python.exe"
if (Test-Path "C:\Program Files\nodejs") {
    $env:PATH = "C:\Program Files\nodejs;" + $env:PATH
}
$npmCmd = "C:\Program Files\nodejs\npm.cmd"

if (-not (Test-Path $pythonExe)) {
    throw "Python venv nicht gefunden unter $pythonExe"
}
if (-not (Test-Path $npmCmd)) {
    $npmCmd = "npm.cmd"
}

Write-Host "Starte AI Racing Sim Coach Backend (FastAPI + SimHub UDP Listener auf Port 20777)..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $pythonExe `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory (Join-Path $root "backend") `
    -PassThru

Write-Host "Starte Analyse-Dashboard (Vite auf http://localhost:5173)..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath $npmCmd `
    -ArgumentList "run", "dev" `
    -WorkingDirectory (Join-Path $root "frontend") `
    -PassThru

Start-Sleep -Seconds 2
if (-not $NoBrowser) {
    Start-Process "http://localhost:5173"
}

Write-Host ""
Write-Host "AI Racing Sim Coach laeuft!" -ForegroundColor Green
Write-Host "  Dashboard:  http://localhost:5173"
Write-Host "  API Docs:   http://127.0.0.1:8000/docs"
Write-Host "  SimHub UDP: 127.0.0.1:20777"
Write-Host ""
Write-Host "Druecke ENTER zum Beenden beider Prozesse..."
Read-Host | Out-Null

Stop-Process -Id $backendProc.Id -ErrorAction SilentlyContinue
Stop-Process -Id $frontendProc.Id -ErrorAction SilentlyContinue
