# Contributing & Developer Guide

Thanks for your interest in contributing to **AI Racing Sim Driver Coach & Live Pitwall Strategist**!

This project started as a hobby project for a home sim rig and welcomes bug reports, telemetry improvements, track/sim adapters, translations, and pull requests.

---

## 🏗️ Architecture Overview

```mermaid
flowchart LR
    PS5["PlayStation 5<br/>(GT7 UDP 33739/33740)"] -- "Salsa20 60 Hz" --> BE
    BE -- "1:1 UDP Relay (33741, optional)" --> SH
    SIM["PC Simulators<br/>(ACC / iRacing / LMU)"] --> SH["SimHub (Gaming PC)<br/>+ C# Bridge Plugin"]
    SH -- "UDP 20777<br/>Telemetry, Buttons, Status" --> BE["FastAPI Backend<br/>(Local or Docker :8000)"]
    BE -- "UDP 20778<br/>Tips, switch_game, Audio URL" --> SH
    BE --> STORE["SQLite + Parquet<br/>(2m Grid in /data)"]
    BE --> ANALYSE["Sector, Corner, Straight<br/>& Race Strategy Engine"]
    ANALYSE --> AI["Gemini / OpenAI API<br/>(LLM + TTS + Car Garage)"]
    AI --> RADIO["Priority Queue &<br/>GT3 Pit Radio DSP"]
    BE -- "REST + WebSockets + PWA" --> UI["React Dashboard (EN/DE)<br/>(PC / Tablet / Phone)"]
```

---

## 📁 Project Structure

```text
├── .github/
│   ├── scripts/              # Owner-triggered AI issue triage helper
│   └── workflows/            # Docker GHCR publish, Release ZIPs, AI triage
├── backend/                  # FastAPI backend, telemetry ingest, analysis, AI & auth
│   ├── app/
│   │   ├── analysis/         # 2m resampling, corners/straights/sectors, lap integrity, GT7 catalog
│   │   ├── api/              # REST & WebSocket endpoints + PWA/SPA static hosting
│   │   ├── coach/            # Gemini/OpenAI debriefs, GT3 pit-radio TTS, priority queue, car garage
│   │   ├── ingest/           # SimHub UDP, native GT7 Salsa20 UDP + 1:1 relay, lap slicer
│   │   ├── race/             # Live race strategy (fuel/tyres/mandatory stops/flags) & Plan A/B/C
│   │   ├── storage/          # SQLite metadata & Apache Parquet traces
│   │   ├── auth.py           # Driver/Admin login, Observer mode, First-Run Setup & multi-driver stints
│   │   └── reset_password.py # Local host/container password recovery CLI
│   ├── tests/                # Pytest test suite (end-to-end, strategy, telemetry, integrity & i18n)
│   └── run_silent.py         # Windowless launcher for the SimHub plugin
├── frontend/                 # React + TypeScript + Tailwind + ECharts PWA Dashboard (EN / DE)
│   ├── public/               # PWA manifest, service worker & tachometer icons
│   └── src/
│       ├── i18n/             # EN/DE translation provider & browser language detection
│       └── components/       # LiveBoard, TelemetryCharts, TrackMap2D, RaceModeView, SettingsModal, SetupWizardModal, ...
├── simhub-plugin/            # Native SimHub C# plugin (.NET Framework 4.8, WPF UI, Windows Audio)
├── Dockerfile                # Multi-stage build (Node 22 -> Python 3.12-slim)
├── docker-compose.yml        # Ready-to-use homeserver / NAS Compose setup
├── install_simhub_plugin.bat # 1-click Windows Administrator installer for SimHub plugin & Firewall
└── start_coach.ps1           # Manual local development launcher
```

---

## 🛠️ Local Development Setup

### Prerequisites
- **Python 3.12+**
- **Node.js 20+**
- **Windows + SimHub + .NET Framework 4.8** *(only required if compiling `simhub-plugin/`)*

### 1. Backend
```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

# Run backend tests
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v

# Manual backend start (port 8000)
powershell -ExecutionPolicy Bypass -File .\start_coach.ps1
```

### 2. Frontend
```powershell
npm install --prefix frontend

# Hot-reload dev server (port 5173, proxies /api to port 8000)
npm run dev --prefix frontend

# Production build (served directly by FastAPI on port 8000)
npm run build --prefix frontend
```

### 3. SimHub C# Plugin (Windows)
```powershell
# Compile DLL only (outputs simhub-plugin\bin\Release\SimRacingCoach.SimHubPlugin.dll)
powershell -ExecutionPolicy Bypass -File .\simhub-plugin\build_and_install.ps1

# Compile and install into SimHub + add Windows Firewall rules (requires Administrator)
powershell -ExecutionPolicy Bypass -File .\simhub-plugin\build_and_install.ps1 -Install
```

---

## 🎨 UI, Color & i18n Guidelines

Please keep contributions consistent with the dashboard's visual hierarchy and bilingual design:

1. **Clickable vs. Read-Only Hierarchy:**
   - **Primary buttons** (save, sign in, confirm): solid accent (`bg-cyan-500 text-carbon-950 font-bold`).
   - **Secondary buttons** (normal actions, toggles, menus): raised neutral surface (`bg-carbon-800 border border-carbon-600 text-slate-100 hover:border-cyan-400/70`).
   - **Read-only displays** (lap times, telemetry readouts, KPI tiles): flat recessed well (`bg-carbon-950 border border-carbon-800`).
2. **Single Accent Color (`cyan-*`):** Active tabs (Analysis & Race), selected items, and focus rings use the theme accent color — avoid arbitrary extra feature colors.
3. **Strict Traffic-Light Semantics:**
   - `emerald`: healthy/connected, toggle ON, time gained, throttle.
   - `amber`: warning, reference/PB comparison, yellow flag, pit window soon, coasting, wheel mute.
   - `rose`: error, critical (`BOX NOW`), missing API key, time lost, brake, spin/off-track, delete.
4. **Purple (`fuchsia`) Exclusively for Best Sectors:** Reserved strictly for session-best **Purple Sectors** and theoretical best lap.
5. **Bilingual (`EN / DE`):** Every user-facing string in the frontend should use `useI18n()` (`tr(de, en)`), and backend diagnostics/prompts should honor the active request language (`_resolve_req_lang(request)` / `settings.get_language()`).

---

## 🚢 Release Channels & Pull Requests

- Target pull requests against the **`dev`** branch.
- **`dev`** automatically builds `ghcr.io/faade21/sim-racing-coach:beta` without touching `:latest`.
- **`main`** holds tested, stable releases only; tagging `vX.Y.Z` on `main` builds `:latest`, `:vX.Y.Z`, and publishes a GitHub Release with the compiled SimHub plugin ZIP.
- Add user-facing changes under `## [Unreleased]` in **[CHANGELOG.md](CHANGELOG.md)** in English (*Keep a Changelog* format).
- **Never commit** `.env`, `data/`, SQLite databases, Parquet files, or third-party SimHub DLLs.
