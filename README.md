> 🇬🇧 **English** | 🇩🇪 [Deutsch (README.de.md)](README.de.md)

# 🏎️ AI Racing Sim Driver Coach & Live Pitwall Strategist

Your personal **AI Race Engineer, Telemetry Analyst, and Live Pitwall Strategist** for **Gran Turismo 7 (GT7)**, **Assetto Corsa Competizione (ACC)**, **iRacing**, and **Le Mans Ultimate (LMU)** — running **locally on your Windows gaming PC** or **24/7 in Docker on a homeserver / NAS** with full **English & German (`EN / DE`)** support.

> **Why this project exists:**
> Originally started as a hobby project for and with my son on our home sim rig — created 100% through AI-assisted development (*"vibe coding"*), and battle-tested in real GT7 and SimHub sessions. Bug reports, ideas, and pull requests are always welcome!

![AI Racing Sim Coach — Analysis Overview](docs/screenshots/analysis-overview.jpg)

---

## 🖼️ Dashboard & Plugin Impressions

| 5-Channel Telemetry & AI Race Engineer | Live Pitwall & Tactical Plans (Plan A / B / C) |
| :---: | :---: |
| ![Telemetry & AI Race Engineer](docs/screenshots/telemetry-ai-engineer.jpg) | ![Live Race Mode Pitwall](docs/screenshots/race-mode-pitwall.jpg) |
| **Basic Settings (GT7 Direct UDP)** | **Expert Settings (Voice, DSP & Models)** |
| ![Basic Settings View](docs/screenshots/settings-basic.jpg) | ![Expert Settings View](docs/screenshots/settings-expert.jpg) |
| **Quick Menu, Themes & Language Switch** | **Native SimHub C# Bridge Plugin** |
| ![Quick Menu & Color Themes](docs/screenshots/quick-menu-themes.jpg) | ![SimHub C# Bridge Plugin](docs/screenshots/simhub-plugin.jpg) |

---

## 🎯 Core Philosophy

- **Zero mid-lap chatter in Practice:** In Coaching Mode, pit radio stays completely silent during the lap and only speaks **after crossing Start/Finish**, focusing on the **1–2 corners with the biggest lap-time gain**.
- **Zero driving lectures in a Race:** In **Race Mode (Pitwall)**, pit radio switches strictly to race operations — **flags, traffic & gaps, fuel corridor, pit window, mandatory stops, tyre wear**, and a **hands-free AI Tactical Advisor (Plan A / B / C)**.
- **Local-First & Private:** All telemetry laps, lap times, settings, and user accounts stay on your own PC or homeserver.

---

## ✨ Key Features

### 📡 Native GT7 Direct PlayStation UDP & SimHub Bridge
- **Gran Turismo 7 Direct UDP:** Connects directly to your PlayStation 5 (`Salsa20`, 60 Hz) with authentic pause/loading detection, steering angle, ABS & TCS signals — runs even without SimHub open.
- **Optional 1:1 UDP Relay:** Forwards raw encrypted GT7 packets untouched to SimHub for bass shakers and dashboards.
- **PC Simulators via SimHub C# Plugin:** Bidirectional integration for **ACC, iRacing, LMU**, and GT7 with steering-wheel actions (`ToggleRadioMute`, `RequestStrategyUpdate`, `ConfirmPitStop`), remote simulator switching, and optional Windows pit-radio audio playback.

### 📊 Telemetry, Sector & Corner Analysis
- **Official Circuit Corner Names & Sectors:** Uses real FIA turn numbers, corner names, named straights, and virtual purple sectors (with automatic 2D-curvature detection for fantasy circuits like *Eiger Nordwand*).
- **5 Linked Telemetry Channels & 2D Track Map:** Time delta, speed, throttle/brake + ABS/TC indicators, gear/RPM, and steering angle with synchronized zoom and corner focus.
- **Reference Library & Sharing:** Save your best laps with tyre/setup notes or import shared `.coachlap.json` benchmarks (protected by SHA-256 checksum & physical telemetry validation).

### 🏁 Live Race Mode (Pitwall) & Realistic Pit Radio
- **Fuel & Strategy Calculator:** Self-learning fuel-save vs. extra-stop math, dynamic fuel corridor, mandatory stop counter, pace-based tyre degradation (even for GT7), and last-third pit reminders.
- **Hands-Free AI Tactical Advisor (Plan A / B / C):** Automatically refreshes race strategies after Lap 2, entering the pit window, on FCY, or via steering-wheel button.
- **4-Tier Priority Pit Radio:** Critical alerts (flags, *BOX NOW*) interrupt lower-priority chatter; realistic **GT3 Pit Radio DSP** audio effects with Google Gemini or OpenAI-compatible AI/TTS.

### 📱 Effortless Onboarding, PWA & Multi-Driver Support
- **Guided First-Run Setup Wizard:** Sets up your driver account, optional AI key, and Local vs. Docker/GT7 mode in ~60 seconds.
- **Basic & Expert Settings:** Clean everyday view by default, with an **Expert Mode** toggle for custom models, endpoints, ports, and catalogs.
- **Installable Responsive PWA:** Works on PC, tablet, and smartphone with Screen Wake Lock, 6 motorsport themes, `EN / DE` live language switching, 1-tap endurance driver swap, and optional LAN login + read-only spectator mode.

---

## 🚀 Quick Start

### Option A: Docker on Homeserver / NAS (Recommended for 24/7 & GT7)

Pre-built `linux/amd64` images are published automatically to GitHub Container Registry (`ghcr.io`):
- **`:beta`** *(current Public Alpha)* — latest preview builds (`v1.0.0-alpha.x` / `dev`).
- **`:latest`** — stable releases (available starting with final `v1.0.0`).

1. Create a `docker-compose.yml` (see [docker-compose.yml](docker-compose.yml)):
   ```yaml
   services:
     sim-racing-coach:
       image: ghcr.io/faade21/sim-racing-coach:beta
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
2. Start the container:
   ```bash
   docker compose pull && docker compose up -d
   ```
3. Open **`http://<homeserver-ip>:8000`** — the **First-Run Setup Wizard** guides you through account creation, optional AI API key, and GT7 PlayStation IP setup.
4. *(Optional, for PC sims or SimHub shakers)* Download the **SimHub Plugin ZIP** from [GitHub Releases](https://github.com/faade21/sim-racing-coach/releases), run `install_simhub_plugin.bat` as Administrator, and enable **"Use Remote / Docker Server"** inside SimHub → **AI Racing Coach**.

### Option B: Local Windows Gaming PC

**Prerequisites:** [SimHub](https://www.simhubdash.com/), Python 3.12+, Node.js 20+, and an optional [Google Gemini](https://aistudio.google.com/) or OpenAI-compatible API key.

```powershell
git clone https://github.com/faade21/sim-racing-coach.git
cd sim-racing-coach

python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

npm install --prefix frontend
npm run build --prefix frontend
```

Run **`install_simhub_plugin.bat`** as Administrator, restart SimHub, enable **"AI Racing Coach Bridge"** under *Settings → Plugins*, and open **`http://localhost:8000`**.

---

## 🔌 Network Ports & Password Recovery

| Port | Protocol | Purpose |
| :--- | :--- | :--- |
| `8000` | TCP | Dashboard Web UI, REST API & WebSockets (PWA) |
| `20777` | UDP | Incoming telemetry, wheel buttons & status from SimHub plugin |
| `20778` | UDP | Outgoing tips, `switch_game` commands & audio URLs to SimHub |
| `33739` | UDP | Outgoing GT7 heartbeat to PlayStation 5 |
| `33740` | UDP | Incoming GT7 encrypted telemetry from PlayStation 5 |
| `33741` | UDP | Optional 1:1 GT7 UDP relay target (e.g., SimHub GT7 port) |

**Forgot your driver/admin password?** Reset it safely from your host/server shell without losing any sessions or laps:
```bash
# Docker / Homeserver
docker exec -it sim-racing-coach python -m app.reset_password <username>

# Temporarily disable login protection (keeps all accounts & data)
docker exec -it sim-racing-coach python -m app.reset_password --disable-auth
```

---

## 🤝 Contributing & Development

Want to hack on the code, run the test suite, or build the SimHub plugin from source? See **[CONTRIBUTING.md](CONTRIBUTING.md)** for the full developer guide, project structure, and release workflow, and **[CHANGELOG.md](CHANGELOG.md)** for version history.

---

## 🔒 Privacy, Security & Legal Notices

- **Local-First Storage:** Telemetry traces, SQLite databases, and settings stay strictly on your own device/server.
- **Optional Cloud AI:** Lap summaries are only sent to an AI provider if you configure your own API key (Google Gemini or OpenAI-compatible). Any API usage costs are billed directly through your own provider account.
- **LAN Security:** Designed for your private local network (LAN). Do **not** expose port `8000` or UDP ports directly to the public Internet without protection — enable Login Protection and use a VPN (WireGuard/Tailscale) or HTTPS reverse proxy for remote access.
- **Optional Circuit Metadata:** Real-world corner & sector definitions are fetched on demand from [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (**CC BY-NC-SA 4.0**, non-commercial use only) and cached locally in `data/track_data/`.
- **License & Notices:** Licensed under the **Apache License 2.0** ([`LICENSE`](./LICENSE), [`NOTICE`](./NOTICE)) and provided *"AS IS"* without warranty. Third-party attributions (including MIT-licensed *gt7-datalogger* / *gt7info*) are listed in [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) and [`backend/app/data/ATTRIBUTION.md`](./backend/app/data/ATTRIBUTION.md).
- **Independent Community Project:** Not affiliated with, endorsed by, or sponsored by Sony Interactive Entertainment / Polyphony Digital, Kunos Simulazioni, iRacing.com Motorsport Simulations, Studio 397, or SimHub. All trademarks belong to their respective owners.
