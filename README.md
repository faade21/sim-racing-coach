> 🇬🇧 **English** | 🇩🇪 [Deutsch (README.de.md)](README.de.md)

# 🏎️ AI Racing Sim Driver Coach & Live Pitwall Strategist

A simulator-agnostic **AI Race Engineer, Telemetry Analyst, and Live Pitwall Strategist** for **Assetto Corsa Competizione (ACC)**, **iRacing**, **Le Mans Ultimate (LMU)**, and **Gran Turismo 7 (GT7)** — running either **locally on your Windows gaming PC** or **24/7 as a Docker container on a homeserver / NAS**, with bidirectional **SimHub integration**, **native GT7 Direct UDP**, and full **English / German (`EN / DE`) internationalization**.

> **Core Principles:**
> - **Zero mid-lap chatter in Practice:** In Coaching Mode, pit radio only speaks **after crossing Start/Finish**, highlighting at most **1–2 corners with the biggest lap-time gain**.
> - **Zero driving-style lectures in a Race:** In **Race Mode (Pitwall)**, radio strictly focuses on **flags, traffic/gaps, fuel corridor, pit window, mandatory stops, tyres**, and a **hands-free AI Tactical Advisor (Plan A / B / C)**.
> - **PlayStation as Single Source of Truth for GT7:** Built-in GT7 Salsa20 UDP receiver with optional **Zero-Copy 1:1 UDP relay** to SimHub (for bass shakers / dashboards) — runs even without SimHub open.

---

## ✨ Key Features (`v1.0.0-alpha`)

### 🌐 0. Full Internationalization (`EN / DE`)
- **Automatic Browser Language Detection & 1-Click Switcher:** Automatically selects German for `de*` browsers and English for all others on first load, with instant switching in the Quick Menu or Settings.
- **End-to-End Synchronized:** Dashboard UI, deterministic telemetry diagnostics (corners, straights, tyres, incidents), Live Race Mode, AI Race Engineer debriefs & Q&A, Tactical Advisor (Plan A/B/C), and Pit Radio TTS (with language-isolated audio caches) adapt live.

### 📡 1. Native GT7 Direct UDP Receiver & Zero-Copy 1:1 Relay
- **Direct PlayStation Connection:** Sends GT7 heartbeats (`A` 296 B / `B` 316 B / `~` 344 B) to UDP port `33739` and decrypts telemetry in pure Python (**Salsa20**).
- **True GT7 Extended Signals:** Reads native `SimulatorFlags` (`Paused`, `CarOnTrack`, `Loading`, `TCSActive`), steering angle (`0x128` in packet `B`/`~`), and **real ABS activation (`0x13D`) + precise TCS (`0x13C`)** from packet `~` (344 B) — pausing mid-race never corrupts lap times or fuel calculations.
- **Zero-Copy 1:1 UDP Relay:** Optionally forwards every encrypted raw packet untouched to SimHub (`127.0.0.1:33741` or your gaming PC IP when running in Docker) — or run in passive mode receiving packets from SimHub GT7 forwarding (leave PlayStation IP empty).
- **Live Configuration (No Restart):** PlayStation IP, ports, packet type, relay toggle, and live diagnostics (`Hz`, packet size, status) can be changed on the fly under *Menu → SimHub & GT7*.
- **Automatic GT7 Catalog:** 584 cars + 87 track coordinate signatures (*gt7-datalogger*, MIT) with automatic weekly background refresh and 1-click manual update.

### 📊 2. Telemetry, Sector, Corner & Straight Analysis
- **Deterministic 2-Meter Distance Resampling & Live Follow:** Every lap is resampled onto an exact 2 m distance grid (with 3D coordinate fallback and GT7 rolling-start trimming) and stored locally in **SQLite + Apache Parquet**.
- **Virtual 2 m Sectors & Purple Sectors:** Exact S1/S2/S3 splits via spatial FIA-style timing lines, **Purple Sectors** (`fuchsia` reserved exclusively for session-best sectors), and **theoretical best lap**.
- **Track-Agnostic Pit & Incident Detection:** Automatically detects spins (`SPIN`), off-track excursions (`OFF-TRACK`), single-sector outliers (`OUTLIER`), and pit stops (`PIT IN`, `PIT OUT`, `PIT IN/OUT` — including mid-lap pit lanes like *Eiger Nordwand*, Lap 1 without a reference lap, and GT7 race-cutscene filtering).
- **2-Stage Corner, Straight & Shift-RPM Engine:**
  - **Stage 1 (Real-World Circuits):** Uses 100% official corner numbers, corner names, named straights, and sector markers from [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (locally cached in `data/track_data/` with cross-sim matching for ACC, iRacing, LMU & real GT7 circuits).
  - **Stage 2 (Fantasy Circuits & Unknown Layouts, e.g. *Eiger Nordwand*):** Combined **2D curvature (`pos_x/pos_z`) + speed detector** with track-length-aware spacing.
  - Evaluates braking-point offset (m), coasting duration (s), trail-braking score, apex/exit speed, apex gear, min RPM, straight top speed, full-throttle %, shift-RPM losses, and **PB self-check**.
- **5 Synchronized Telemetry Channels & 2D Track Map:** Time delta, speed, throttle/brake + ABS/TC dots, gear/RPM, and steering angle with linked zoom and corner focus.
- **Session Picker Overlay & Reference Library:** Fast filtering by sim, driver, track, car, and date range (calendar picker); save personal bests or imported `.coachlap.json` laps with tyre/setup notes in the **Reference Library**.
- **AI Car Garage:** Optionally generates a single cached showroom image per car (`data/car_images/`).

### 🏁 3. Live Race Mode (Pitwall & Hands-Free AI Tactical Advisor)
- **Live Fuel & Strategy Calculator:** Consumption per lap, self-learning fuel-vs-pace slope, fuel-saving vs extra pit stop comparison from Lap 2 (with configurable pit-stop time loss), dynamic fuel corridor, mandatory stop counter, and pace-based tyre degradation estimation for GT7.
- **Smart Pit Reminders:** Never calls you into the pits on the final lap; timely last-third-of-lap reminders including pit limiter & pit-entry line warnings.
- **Flags & Traffic Radar:** Yellow/Blue flags, Full Course Yellow (FCY), gaps ahead/behind with closing rate (`s/lap`), and **0-ms instant cached radio alerts**.
- **Hands-Free AI Tactical Advisor (Plan A / B / C):** Automatically refreshes 3 race strategies after Lap 2, entering the pit window, on FCY, every 5 laps, or via a **steering-wheel button (`RequestStrategyUpdate`)**.

### 🎧 4. Priority Pit Radio, Browser Audio & Windows Plugin Audio
- **4-Level Priority Radio Queue (`PitRadioQueue`):** Critical P1 warnings (flags, *BOX NOW*) interrupt lower-priority messages without clipping or overlap.
- **Configurable Cloud LLM & TTS:** Defaults to **Google Gemini** (`gemini-2.5-flash` / `gemini-3.8-flash` + `gemini-2.5-flash-preview-tts`), or any **OpenAI-compatible endpoint**, with automatic local Windows SAPI voice fallback if cloud TTS hits quota limits.
- **GT3 Pit Radio DSP:** Consistent race engineer voice (`Charon` / `Kore` / custom voice ID) with bandpass EQ, compression, start chirp, roger beep, and squelch.
- **Flexible Audio Routing:** Play directly in the **browser / PWA** (tablet, phone, PC) **or** route directly through the **SimHub plugin on Windows** (ideal for Docker / VR setups without a browser open).

### 📱 5. Responsive PWA, Multi-Driver Endurance & Access Control
- **Installable PWA (Phone, Tablet & Desktop):** Custom tachometer icon, network-first service worker, 4-tab mobile navigation, tablet drawer, **Screen Wake Lock**, and 6 color themes (*Carbon Cyan*, *Scuderia Rosso*, *Papaya McLaren*, *British Racing Green*, *Midnight Telemetry*, *Pitwall Light*).
- **1-Tap Endurance Driver Swap & Profile Renaming:** Instant driver switching for team stints from a shared rig browser, plus safe profile renaming with full session migration.
- **Simulator Switcher:** Switch the active game in SimHub straight from the dashboard — locally via `SimHubWPF.exe` or remotely over UDP via the SimHub plugin when running in Docker.
- **Observer & Login Mode:** Optional LAN protection with Driver/Admin and read-only Observer accounts (PBKDF2-SHA256 password hashes & persistent Bearer tokens).

### 🔌 6. Native SimHub C# Plugin (`simhub-plugin/`)
- **Two Modes Directly Inside SimHub:**
  - **Local:** Starts/stops the Python backend silently in the background (`pythonw.exe`, no console window).
  - **Remote / Docker Server:** Connects to a homeserver/Docker container (no local Python required!).
- **Bidirectional UDP (`20777` ↔ `20778`):** Streams telemetry, wheel buttons & live status (`simhub_status`) to the server; receives overlay properties (`LastLapTip`, `LastLapDelta`, `PitConfirmed`, `RadioMuted`), `switch_game` commands, and optional **Windows Pit Radio audio playback**.
- **Steering Wheel Actions (`CoachBridgePlugin.*`):** `ToggleRadioMute`, `RequestStrategyUpdate`, `ConfirmPitStop`, plus the SimHub event `PitRadioReceived`.

---

## 🏗️ Architecture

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

## 🚀 Installation & Quick Start

### Option A: Docker Container on Homeserver / NAS (Recommended for 24/7 & GT7)

Pre-built `linux/amd64` images are published automatically via GitHub Actions to **GitHub Container Registry (`ghcr.io`)**. See [CHANGELOG.md](CHANGELOG.md) for full release notes.

**Release Channels (Docker Tags):**
- **`:latest`** (default, recommended) — tested, stable releases from `main` (e.g. `v1.0.0`).
- **`:beta`** — testing & pre-release builds from the `dev` branch and pre-release tags (`v1.0.0-alpha.x`, `v1.0.0-beta.x`).

1. **Create a `docker-compose.yml`** (see [docker-compose.yml](docker-compose.yml)):
   ```yaml
   services:
     sim-racing-coach:
       image: ghcr.io/faade21/sim-racing-coach:latest
       container_name: sim-racing-coach
       restart: unless-stopped
       network_mode: host
       environment:
         - TELEMETRY_UDP_HOST=0.0.0.0
         - TELEMETRY_UDP_PORT=20777
         - SIMHUB_FEEDBACK_PORT=20778
         - LOCAL_SERVER_AUDIO=false
         - TZ=UTC
       volumes:
         - ./data:/app/data
   ```
   *(No `docker login` is required for public GHCR images. Only private forks require a GitHub PAT with `read:packages`.)*
2. **Start the container:**
   ```bash
   docker compose pull && docker compose up -d
   ```
3. **Open the Dashboard:** `http://<homeserver-ip>:8000` (or via your HTTPS reverse proxy with **WebSockets enabled** to install as a PWA).
4. **Optional — Connect SimHub on your Windows Gaming PC:**
   - Download the SimHub plugin ZIP from GitHub Releases (or build/install locally by running `install_simhub_plugin.bat` as Administrator — automatically opens UDP port `20778` in Windows Firewall).
   - In SimHub → **AI Racing Coach**: enable **"Use Remote / Docker Server"**, enter your homeserver IP, and optionally enable **"Play Pit Radio audio directly via Windows"**.

---

### Option B: Local Windows Installation (Gaming PC)

#### Prerequisites
- **SimHub** (`C:\Program Files (x86)\SimHub\`, .NET Framework 4.8)
- **Python 3.12+** & **Node.js 20+**
- **Google Gemini API Key** ([Google AI Studio](https://aistudio.google.com/)) or any OpenAI-compatible API key

#### Setup
```powershell
git clone https://github.com/faade21/sim-racing-coach.git
cd sim-racing-coach

# Backend virtual environment & dependencies
python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

# Build frontend (served directly by FastAPI on port 8000)
npm install --prefix frontend
npm run build --prefix frontend
```

Optionally copy `.env.example` to `.env` (or configure your API key directly in the Dashboard under *AI & Radio*), then run **`install_simhub_plugin.bat`** as **Administrator**, restart SimHub, and enable **"AI Racing Coach Bridge"** under *Settings → Plugins*.

> **Manual start without SimHub auto-launch:**
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\start_coach.ps1
> ```

---

## 🛠️ Development & Testing

```powershell
# Run the full backend test suite
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v

# Frontend dev server (hot reload on port 5173 proxying API/WS to port 8000)
npm run dev --prefix frontend

# Frontend production build (served by FastAPI on port 8000)
npm run build --prefix frontend

# Compile SimHub C# plugin only (without installing to SimHub)
powershell -ExecutionPolicy Bypass -File .\simhub-plugin\build_and_install.ps1
```

---

## 📁 Project Structure

```text
├── .github/workflows/        # Docker Build & Push (GHCR) + Release Assets
├── backend/                  # FastAPI backend, telemetry ingest, analysis, AI & auth
│   ├── app/
│   │   ├── analysis/         # 2m resampling, corners/straights/sectors, pit limiter & GT7 catalog
│   │   ├── api/              # REST & WebSocket endpoints + PWA/SPA static hosting
│   │   ├── coach/            # Gemini/OpenAI debriefs, GT3 pit-radio TTS, priority queue, car garage
│   │   ├── ingest/           # SimHub UDP, native GT7 Salsa20 UDP + 1:1 relay, lap slicer
│   │   ├── race/             # Live race strategy (fuel/tyres/mandatory stops/flags) & Plan A/B/C
│   │   ├── storage/          # SQLite metadata & Apache Parquet traces
│   │   └── auth.py           # Driver/Admin login, Observer mode & multi-driver stints
│   ├── tests/                # Pytest suite (end-to-end, strategy, telemetry & i18n tests)
│   └── run_silent.py         # Windowless launcher for the SimHub plugin
├── frontend/                 # React + TypeScript + Tailwind + ECharts PWA Dashboard (EN / DE)
│   ├── public/               # PWA manifest, service worker & tachometer icons
│   └── src/
│       ├── i18n/             # EN/DE message catalog & browser language detection
│       └── components/       # LiveBoard, TelemetryCharts, TrackMap2D, RaceModeView, SettingsModal, ...
├── simhub-plugin/            # Native SimHub C# plugin (Local/Remote, Windows Audio, WPF UI)
├── Dockerfile                # Multi-stage Docker image (Node 22 -> Python 3.12-slim)
├── docker-compose.yml        # Ready-to-use homeserver / NAS Compose setup
├── .dockerignore             # Strictly excludes secrets & runtime data from images
├── install_simhub_plugin.bat # 1-click installer (as Admin) for SimHub plugin & Firewall
└── start_coach.ps1           # Manual development starter
```

---

## 🔒 Privacy, Security & Legal Notices

### Privacy & External Services
- **Local-First Storage:** All telemetry traces, lap times, SQLite databases, and settings stay strictly on your own PC or homeserver. Local secrets & user data (`.env`, `data/auth.json`, `data/ai_settings.json`, `data/gt7_udp_settings.json`, `data/coach.db`, Parquet traces, audio & image caches) are excluded via `.gitignore` and `.dockerignore`.
- **AI Coaching & API Costs (Optional):** Lap/corner summaries are only sent to an external AI provider if you configure your **own API key** (Google Gemini or OpenAI-compatible endpoint) in Settings. Any API usage costs are billed directly to your own provider account.
- **Official Circuit Data (Optional at Runtime):** When analyzing real-world tracks, the backend optionally downloads public corner & sector metadata from [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (licensed under **CC BY-NC-SA 4.0**, *Lovely Sim Racing*) and caches it locally in `data/track_data/`. This data is not bundled in this Git repository or Docker image and is restricted to non-commercial use under CC BY-NC-SA 4.0.

### Security & Networking (LAN Notice)
- This application is designed for use on your **private local network (LAN)**. Do **not** expose port `8000` (or UDP ports `20777`, `20778`, `33740`) directly to the public Internet without protection.
- For shared home/rig network access (e.g. tablets/phones), enable the built-in **Observer & Login Mode** (PBKDF2-SHA256 hashed passwords and Bearer tokens) to protect settings and paid AI endpoints. For remote access, use a VPN (e.g. WireGuard / Tailscale) or an HTTPS reverse proxy with Login Mode enabled.

### License, Third-Party Attributions & Trademarks
- **Project License:** **Apache License 2.0** — see [`LICENSE`](./LICENSE) and [`NOTICE`](./NOTICE). Provided *"AS IS"* without warranty or liability.
- **Third-Party Licenses & Data Sources:** Full notices (including MIT license text for *gt7-datalogger* / *gt7info*, CC BY-NC-SA 4.0 for *Lovely Sim Racing*, and open-source libraries) are listed in [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) and [`backend/app/data/ATTRIBUTION.md`](./backend/app/data/ATTRIBUTION.md).
- **No Third-Party Binaries or Game Logos:** Neither this repository nor published Docker images include SimHub DLLs or copyrighted game logos.
- **Independent Community Project:** Unofficial community integration (including passive reading of local GT7 UDP telemetry) — not affiliated with, endorsed by, or sponsored by Sony Interactive Entertainment / Polyphony Digital, Kunos Simulazioni, iRacing.com Motorsport Simulations, Studio 397, or SimHub. All product names and trademarks are the property of their respective owners.
