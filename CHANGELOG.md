# Changelog

All notable changes to **AI Racing Sim Driver Coach & Live Pitwall Strategist** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Guided Windows Installer (`install_simhub_plugin.bat` / `simhub-plugin/install_wizard.ps1`):** Added an interactive Windows setup wizard supporting both **Remote / Docker Server** mode (with `/api/health` reachability check and automatic SimHub plugin configuration) and **Local Windows** mode (automatically installing Python 3.12 and Node.js LTS via `winget` if missing, creating `backend\.venv`, installing `requirements.txt`, building `frontend\dist`, compiling/installing the SimHub DLL, and pre-configuring the local `ProjectRoot` in SimHub), plus automatic detection of running SimHub instances before copying the DLL.

### Fixed
- **Remove Hardcoded Local Path Default in SimHub Plugin:** Cleared the personal default `ProjectRoot` in `CoachPluginSettings.cs`, defaulted fresh plugin installations to `UseRemoteServer = true`, and added a clear error message in `BackendProcessManager.cs` when `ProjectRoot` is empty in local mode.

### Security
- **API, Auth & Media Hardening:** Disabled CORS credentials with configurable `CORS_ALLOW_ORIGINS`, restricted query-string `?token=` authentication to WebSockets, protected `/api/audio/{filename}`, `/api/cars/image/{slug}`, and `/api/simhub/game-logo/{game}` with `require_read_access` (using authenticated `fetch()` + Blob URLs in the dashboard), raised minimum password length for new/changed passwords to 10 characters, added sliding-window login rate limiting (`HTTP 429`), rejected newline injection in `/api/settings/gemini-key`, and enforced `0600` POSIX permissions on `.env`, `auth.json`, `auth_sessions.json`, and `ai_settings.json`.
- **SSRF & API-Key Protection:** Validated `ai_base_url` and `tts_base_url` to allow only `http://`/`https://` while blocking link-local and cloud metadata targets (`169.254.0.0/16`, `fe80::/10`, `metadata.google.internal`) — keeping local/LAN Ollama and llama.cpp hosts allowed — and cleared stored API keys automatically on host changes.
- **UDP, Container, CI/CD & Dependency Hardening:** Enforced UDP datagram size limits and strict JSON object / GT7 relay length checks, switched the Docker runtime image to a non-root `appuser` (UID `1000`), moved `pytest` to `backend/requirements-dev.txt`, upgraded `echarts` to `^6.1.0` (`GHSA-fgmj-fm8m-jvvx`), pinned all GitHub Actions workflows to commit SHAs with least-privilege job permissions, escaped `</untrusted_issue_data>` in `ai_issue_triage.py`, passed Windows TTS temp paths via environment variable, and validated hostnames before `Process.Start` in the SimHub plugin.

---

## [1.0.0-alpha.4] - 2027-01-02

Public Alpha release introducing the scroll-free smartphone & tablet Touch Buttonboard, Pure Black OLED theme, About/License tab, built-in offline Piper TTS & Google Cloud Chirp 3 HD TTS, optional local LLM Docker profiles (`llama.cpp` SYCL/Vulkan/CUDA & Ollama), and a simulator-aware Pre-Race Preflight overlay with clickable Plan A/B/C strategies.

### Added
- **Pure Black (OLED) Theme (#16):** Added a true `#000000` OLED `Pure Black` color theme with subtle panel contrast borders and unchanged status/telemetry semantics in `index.css` and the Quick Menu theme picker.
- **Scroll-Free Touch Buttonboard for Smartphones & Tablets (#15):** Added a full-viewport (`100dvh`, zero scrollbars) `ButtonBoardView` accessible via the header (`Board` on tablet/desktop), Quick Menu, and direct rig URL (`?view=board`) with inset vignette & compound-colored 4× acknowledge flashing, haptic vibration, 450 ms double-tap debounce, proportional smartphone (`2×2` + `3×2` vertical tyre tiles, or direct weather/plan layout when tyres are hidden) and 4-tier tablet portrait/landscape layouts, direct Weather (`AUTO`/`DRY`/`DAMP`/`WET`), Plan `A`/`B`/`C` strategy override + enlarged refresh, Pit Confirm, Radio Mute, and a GT7-aware auto-shown motorsport `TyreCompoundSelector`.
- **About, License & Open-Source Credits Tab in Settings (#14):** Added a bilingual `About` tab in `SettingsModal` (also reachable via the version badge and Quick Menu) showing build/version metadata, GitHub/Changelog/Issues links, origin story, Apache-2.0 / combined GPL-3.0-or-later license notices, and third-party acknowledgements (`lovely-track-data`, `gt7-datalogger`, `gt7info`, `Piper TTS`, `SimHub`).
- **Optional Local LLM Docker Compose Profiles (`llama.cpp` SYCL / Vulkan / CUDA & `Ollama`):** Added opt-in `local-ai-intel` (`server-intel` SYCL for Intel Arc/Core Ultra), `local-ai-vulkan` (`server-vulkan` for AMD/Intel), `local-ai-nvidia` (`server-cuda` for NVIDIA) preconfigured for `gemma3:4b` on `127.0.0.1:11435`, and `local-ai` (`ollama/ollama` on `127.0.0.1:11434`) profiles to `docker-compose.yml`, plus a dedicated **Local AI (Docker)** provider card in Settings, keyless LAN endpoint support, and 90 s cold-start timeout.
- **Google Cloud Text-to-Speech (`Chirp 3 HD` / `Neural2`) Provider:** Added `google_cloud_tts` (`texttospeech.googleapis.com/v1/text:synthesize`) as a first-class TTS engine in Settings with German and English Chirp 3 HD voice presets (`de-DE-Chirp3-HD-Charon` / `Kore`, `en-US-Chirp3-HD-Charon` / `Kore`), full GT3 pit-radio DSP pass-through, shared content-hash WAV caching, and automatic offline Piper fallback (enabling ~10,000 free calls/month via Google Cloud's 1M-character free tier with no 100-RPD daily cap).
- **Offline Local Piper TTS & Shared Lazy Model Manager (#17):** Added built-in `local_piper` CPU ONNX voice synthesis (`piper-tts`) with CC0/Public-Domain German and English voices (`thorsten`, `kerstin`, `joe`, `kristin`), full GT3 pit-radio DSP pass-through, speech tempo presets (`normal` / `brisk` / `fast`), on-demand voice downloads to `data/models/tts/`, automatic 300 s idle RAM unload via `LocalModelManager`, local OpenAI-compatible presets (Kokoro / OpenedAI / LocalAI), and updated `THIRD_PARTY_NOTICES.md`.
- **Pit Radio 429 Cooldown & Content-Hash Audio Cache (#17):** Added per-model `429`/`RESOURCE_EXHAUSTED` cooldowns (5 min / 30 min daily) with direct automatic fallback to local Piper offline TTS to prevent quota-hammering, plus a global SHA-256 content-hash WAV cache so identical radio phrases incur zero API calls.
- **GT7 Pre-Race Allowed/Locked Tyre Compounds:** Added per-compound checkboxes on the motorsport tyre selector in the GT7 Pre-Race Preflight modal so races with restricted tyre regulations exclude locked compounds from starting-tyre, Plan A/B/C, and crossover recommendations.
- **Clickable Tactical Plan Selection (Plan A / B / C):** Drivers can now click any of the three AI Tactical Strategist cards (`POST /api/race/tactics/select`) to lock in their chosen strategy with an `ACTIVE` highlight and Pit Radio confirmation; the Chief Strategist supports the active plan on subsequent updates and only recommends switching away if race conditions genuinely change (rain crossover, FCY, or tyre cliff).
- **Pre-Race Preflight Overlay (Race Mode):** Added a simulator-aware Pre-Race Preflight modal over Race Mode (select simulator → optional GT7 track picker with recent tracks & catalog search → game-specific race duration/laps, starting tyre with Stint-1 recommendation, pit loss & mandatory stops → *Start Race Pitwall*) that immediately generates stint-sequence Plan A/B/C strategies (e.g. `Soft → Hard` undercut, `Hard → Soft` overcut) with a non-blocking background AI sanity check when the track & AI key are available, plus automatic re-display 2 minutes after `RACE_FINISH`.
- **Dynamic Dry-Compound Recommendation on Wet → Slick Crossover:** When transitioning from Intermediates/Wets back to slicks, the strategy engine now recommends `Soft (RS)`, `Medium (RM)`, or `Hard (RH)` dynamically based on remaining stint distance (km & fuel-stop splits), pit stop loss, car class, and measured wear from any earlier dry stint in the same race — announcing the exact compound over Race Radio and auto-assuming it on pit exit.
- **Build Number & Commit Metadata in UI, Health API & Diagnostic Dump:** GitHub Actions Docker builds now pass `APP_BUILD_NUMBER`, `APP_GIT_SHA`, and `APP_BUILD_TIME` into both the frontend and backend, displaying `vX.Y.Z · #<build>` in the desktop header and Quick Menu (with full commit SHA & build timestamp in the tooltip/subline, `/api/health`, and diagnostic `meta.json`).

### Fixed
- **Prevent Historical Pit Radio Replay on Page Reload:** Stopped the frontend from replaying already-delivered historical pit-radio broadcasts when reloading or reconnecting to the dashboard, ensuring only live incoming radio events trigger audio playback.
- **Natural Telemetry Pronunciation for Cloud & Local TTS:** Added central speech-text normalization (`normalize_speech_text`) before synthesis so telemetry abbreviations, decimal points (spelled-out German `Komma`), numeric ranges/dashes, and German ordinal numbers (e.g. `im 5. Gang` → `im fünften Gang`, `+0.658s`, `12m`, `2.4L`, `27.3 PSI`, `1:48.520`) are spoken naturally by Google Cloud TTS (`Chirp 3 HD`) and local Piper ONNX.
- **TTS Settings Autofill, Custom Token Reset & LXC/Docker ONNX Threading (#17):** Hardened custom TTS endpoint/token inputs against browser autofill, added a 1-click *Reset (use LLM token)* action (`clear_tts_api_key`) with an active custom-token badge, guarded invalid non-`http(s)://` Gemini base URLs, fixed Quick Menu active Piper voice language resolution, and set explicit ONNX Runtime CPU thread counts to eliminate `pthread_setaffinity_np` errors in Proxmox LXC/Docker containers.
- **Pre-Race Preflight Form Reset & Visual Hierarchy:** Fixed a WebSocket-driven form reset in `RacePreflightModal` (syncing state strictly once on modal open) and unified the overlay with the dashboard design system (shared round motorsport `TyreCompoundSelector`, tinted active selection pills, recessed read-only status bar, and a single solid primary *Start Race Pitwall* action).
- **Offset Start/Finish Opening Laps Excluded from PB & Reference (e.g., Spa 24h):** Automatically detects shortened/offset Lap 1 traces (`> 180 m` start-to-finish gap or `< 93%` track length), marks them as `short_start_lap` (`is_outlap = true`, `is_valid = false`) so they never become bogus PBs or cause false `off_track` tags on subsequent laps, and retroactively repairs affected existing sessions on startup.
- **Zero Pit-Lane / Post-Pit Overtake Radio Calls:** Silenced `OVERTAKE_MADE`/`OVERTAKE_LOST` alerts during pit entry/lane/exit, while `Pit Confirm` is active, at pit-limiter speeds (`< 95 km/h`), and during a 45 s post-pit cooldown while silently syncing the driver's real track position.
- **Earlier Slick → Intermediate Rain Crossover Detection:** Added a per-car dry slick tyre-temperature baseline (detecting sudden `≥ 4.5 °C` rain cooling such as Spa `82 °C → 73 °C`), TC-aware traction-zone rain scoring for GT3 cars, and a faster 12 s persistence hysteresis on slicks so `box for Intermediates` calls arrive before an off-track spin.
- **Mobile Top-Bar Collision & Responsive Tyre Touch Grid:** Preserved the brand logo and simulator status pill (`GT7` / `ACC`) without overlap on narrow smartphones by rendering unique driver initials (e.g., `CH` / `CN`) on `< sm` viewports and switching the motorsport tyre selector to 2 wide columns per row on phones (`grid-cols-2 sm:grid-cols-3`).
- **Self-Contained Simulator Switcher Cards & Mobile Scroll Fix:** Replaced local-only SimHub logo requests with bespoke motorsport SVG banners (consistent across Windows, Docker, and mobile with zero 404s) and decoupled the modal scroll container from the CSS grid so titles and subtitles are never clipped on iOS Safari.
- **GT7 Session Lap-1 Numbering:** Reset internal lap counters on discarded pre-start approaches/teleports and resolved saved lap numbers from the mode of driven `current_lap > 0` frames so GT7 practice and race sessions always start cleanly at Lap 1 instead of Lap 2, 3, or 5.

---

## [1.0.0-alpha.3] - 2026-12-30

Public Alpha release optimizing Race Mode operations with atmospheric context-aware pit radio, physics-backed rain & tyre crossover strategy (including glove-friendly motorsport tyre selectors), non-blocking 60 Hz telemetry ingestion, and a 1-click redacted diagnostic dump for troubleshooting.

### Added
- **Atmospheric & Context-Sensitive Race Mode Pit Radio (#11):**
  - Added Race-Mode-only motivational **Race Start** callout (`RACE_START`), **Lap 1 Opening Summary** (`LAP1_SUMMARY` with position delta instead of noisy lap-1 chatter), and **Checkered Flag Race Finish Summary** (`RACE_FINISH`).
  - Added occasional motivational mid-race calls from Lap 2+ for stable overtakes (`OVERTAKE_MADE`, ≥ 5 s held), lost positions (`OVERTAKE_LOST`, ≥ 5 s held), and on-track spin/off-track recovery (`INCIDENT_RECOVERY`, ignored in pits/FCY/yellow/start) with strict cooldowns.
  - Added normalized text-hash deduplication in `PitRadioQueue` so identical or repeated radio messages are automatically suppressed within the dedup window.
- **Rain, Traction-Zone Slip & Tyre Crossover Strategy (#11):**
  - Extended the SimHub C# plugin (`CoachBridgePlugin.cs` / `TelemetryFrame.cs`) with `track_wetness_pct` and `rain_intensity_pct` telemetry for ACC, iRacing, and LMU.
  - Added AWD-safe wheel-vs-ground traction slip computation (`accel_slip_pct`) in the native GT7 UDP receiver plus a corner-exit traction-zone & rolling tyre-temperature wetness estimator.
  - Added large 52 px touch-friendly **Motorsport Tyre Buttons** (`RH` White / `RM` Yellow / `RS` Red / `IM` Green / `W` Blue / `AUTO`) directly on the Tyre Card with combined pit-stop auto-assumption (manual selection always wins), 1-click Pitwall **Weather Overrides**, and a *Rain Crossover* demo scenario in `RaceModeView`.
- **1-Click Diagnostic Session Dump (`.zip`) for Troubleshooting (#12):**
  - Added driver-authenticated `GET /api/diagnostics/bundle` generating a compact in-memory `.zip` containing `meta.json`, `settings_sanitized.json`, `race_state.json` (with full Race Radio log & Plan A/B/C), `session_summary.json`, compressed `traces/*.parquet` (up to 15 laps, optional toggle), and `backend_recent.log` (via an in-memory log ring buffer).
  - Strict automatic redaction removes all API keys, passwords, password hashes, login tokens, and private LAN/PlayStation IPv4 addresses across JSON and log entries.
  - Added a **Support & Diagnostic Bundle** card in Settings (visible in Basic & Expert mode) and a `.github/ISSUE_TEMPLATE/bug_report.md` pointing users to the 1-click export.
- **Instant Plan A/B/C Recalculation on Strategy Config Changes (#11):**
  - Toggling mandatory pit stops, mandatory tyre changes, race distance overrides, pit stop loss, fuel margin, or weather/tyre overrides (`PUT /api/race/config`) now immediately recalculates Plan A/B/C silently and updates the live Pitwall UI with a compact recalculating badge.

### Fixed
- **Non-Blocking 60Hz Telemetry Ingestion & Sector/Corner Alignment Resilience:**
  - Decoupled post-lap AI debriefs, urgent pit-radio TTS synthesis, and live tactical refreshes from the 60 Hz telemetry worker loop (`asyncio.create_task` + expanded 2048-frame queue), eliminating start/finish packet drops that previously shifted sectors and misaligned lap traces.
  - Protected spatial sector/incident reference selection against traces containing > 100 m data gaps (`has_trace_spatial_gap`), added automatic startup backfill repair for affected sessions, and enabled global forward re-sync in `align_lap_spatially_to_reference`.
- **Stable Wet-Track Detection, Gravel-Spike Immunity & GT7 Unknown-Compound Radio (#11):**
  - Restricted physics-based traction-slip sampling strictly to corner-exit traction zones (`55–165 km/h`, `≥ 50 %` throttle, gears `1–4`) while ignoring > 25 % gravel/off-track spikes and high-speed straights (`> 165 km/h`), combined with sustained water-cooled tyre temperatures (`< 68 °C`) and a 20 s persistence hysteresis so weather status stays stable on straights and gravel excursions never call Full Wets.
  - Introduced explicit `unknown` active-tyre handling when a simulator omits the mounted compound (e.g., GT7 on `Auto`): radio and Pitwall now state neutrally which tyre fits current conditions instead of commanding a false switch, and crossover calls are suppressed during the opening 45 s and final 2 laps.
  - Eliminated bare position-only `GAP_UPDATE` calls (when no opponent gaps are available), silenced post-finish radio/tactic triggers after the checkered flag, auto-reset per-race lifecycle locks on same-race restarts, and added a 2 s rolling-start position-settle guard against transient GT7 `P1` start frames.
  - Improved pace-based tyre degradation to detect drying/improving tracks (`tyre_deg_status: "improving"`, dynamically tracking true stint best lap and pausing lap-time wear alerts while lap times drop).
- **German TTS Position Pronunciation (#11):** Race radio alerts and German tactical `radio_summary` scripts now consistently format positions as `Platz X` (e.g., `Platz 10`) instead of `P10` so German TTS no longer pronounces positions in English (*"P ten"*).

---

## [1.0.0-alpha.2] - 2026-12-30

Public Alpha release adding full English/German internationalization, guided first-run onboarding, Basic/Expert settings, active reference visibility with export integrity checks, and interactive pit-radio controls.

### Added
- **Full English & German Internationalization (`EN / DE`) (#3):**
  - Automatic browser language detection (`de*` → German, otherwise English) with instant live switching in the Quick Menu and Settings (zero page reload).
  - Synchronized backend language setting (`language: "en" | "de"`) plus `X-App-Language` header support so telemetry corner/straight/tyre diagnostics, AI race engineer debriefs & chat, tactical Plan A/B/C strategist, live pit-radio alerts, and audio caches all match the active language.
  - Translated the native SimHub C# plugin settings UI (`CoachSettingsControl.cs`) to English.
- **First-Run Setup Wizard & Local Password Recovery (#4):**
  - Guided 3-step onboarding wizard on fresh installations (`POST /api/auth/first-setup`) covering primary driver account creation (min. 5-character passwords, optional LAN login/spectator toggles), optional AI provider + API token setup, and Local vs. Homeserver/Docker installation variant (with optional GT7 PlayStation Direct UDP & 1:1 relay setup).
  - Existing deployments upgrading to v1.0 are automatically preserved (`setup_required = false`) and never interrupted.
  - Added secure local host/container password recovery CLI (`python -m app.reset_password <username>` / `--disable-auth` / `--list`) with an expandable *"Forgot password?"* help section in the Login modal.
- **Basic vs. Expert Settings Mode (#5):**
  - Global persistent **Expert Mode** toggle switch in the Settings header (default: Basic view) separating everyday controls (provider, API key, language, voice, PS5 IP, access control) from advanced model IDs, custom endpoints, UDP ports, packet formats, and catalog management.
- **Visible Active Reference Card, Smart Unload & Export Integrity (#6):**
  - Prominent active-reference status card in the sidebar showing source badge (*Library*, *All-Time PB*, or manual lap), lap time, recording date, optional setup notes, and a 1-click **Unload** button (without exposing driver names for clean cross-user sharing), plus an **Unload** action inside the Reference Library modal.
  - Smart session switching preserves a loaded library reference while track and car match, and automatically unloads it with an explanatory notification toast when switching to a different track or car.
  - Exported `.coachlap.json` files (`format_version: 2`) include `recorded_at` and a canonical SHA-256 checksum (`data_hash`). Imports strictly enforce both `data_hash` verification and physical telemetry plausibility checks (distance, speed-vs-lap-time integration, pedal bounds, and sector consistency).
- **Interactive Race Radio Button & 0-ms Wheel Mute Voice Feedback:**
  - Replaced the static `RACE RADIO ACTIVE` badge in Race Mode with a synchronized 1-click master toggle (`ON` / `MUTED (WHEEL)` / `OFF`) matching the Quick Menu.
  - Pressing the SimHub steering-wheel `ToggleRadioMute` button now plays a 0-ms locally cached pit-radio voice confirmation (`EN / DE`).
- **End-User Documentation & Developer Guide (#8):**
  - Streamlined [README.md](README.md) (English) and [README.de.md](README.de.md) (German) strictly for end users with screenshots under `docs/screenshots/`, port reference, and password recovery commands.
  - Moved local development setup, architecture, project tree, UI guidelines, and release workflow into [CONTRIBUTING.md](CONTRIBUTING.md).
- Automated two-track release pipeline (`dev` → Docker `:beta`, stable `vX.Y.Z` on `main` → Docker `:latest` + GitHub Release with SimHub plugin ZIP).

### Fixed
- **Menu Button Status Indicators (#7):** Header Menu button now displays consistent status dots for all 3 *Live & Audio* toggles (*Keep screen awake*, *Browser Audio*, *Pit Radio* including wheel-mute state) in addition to the missing-API-key warning dot.
- **Contextual Toast Titles:** Simulator switching and reference unloading now display accurate contextual toast titles (*Simulator Switch* / *Reference Lap*) and icons instead of *SimHub Wheel Command*.
- **Pitwall Light Contrast & Race Standby i18n:** Added crisp dark cyan/sky ink overrides for the *Pitwall Light* theme and localized Race Mode standby & demo-scenario status strings (`EN / DE`).

---

## [1.0.0-alpha.1] - 2026-12-30

First public alpha milestone consolidating the native Gran Turismo 7 UDP engine, Docker/SimHub bidirectional architecture, official FIA corner detection, and race strategy pitwall.

### Added
- **Native Gran Turismo 7 UDP Receiver & 1:1 Zero-Copy Relay:** Pure-Python Salsa20 decryption (`A` / `B` / `~` packets), authentic `Paused` / `CarOnTrack` / `Loading` flags, steering angle (`0x128`), wheel-slip-validated ABS detection (`0xA4`–`0xC0` + one-sided `0x13D`), and optional unmodified 1:1 UDP forwarding to SimHub.
- **2-Stage Corner Detection Engine:**
  - *Stage 1:* Official circuit turn numbers, corner names, named straights, and sector splits from [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (CC BY-NC-SA 4.0) with local caching, telemetry-validated cross-sim candidate selection, and automatic start/finish offset calibration.
  - *Stage 2:* Combined 2D horizontal track curvature + speed-minima detector with track-length-adaptive spacing for fantasy tracks (e.g., Eiger Nordwand).
- **Bidirectional Docker & SimHub Architecture:** Host-networked `linux/amd64` GHCR container with remote SimHub C# plugin support, UDP `20777`/`20778` feedback, remote simulator switching (`switch_game`), and toggleable Windows pit-radio audio playback.
- **Live Pitwall & AI Race Engineer:** 2-meter spatial lap comparison, virtual FIA sectors & purple sectors, track-agnostic pit-limiter scanner (`BOX IN` / `BOX OUT`), multi-tier priority pit radio queue with GT3 DSP audio effects, and Gemini (`gemini-3.8-flash` default) / OpenAI-compatible AI coaching with formatted Markdown output.
- **Multi-Driver & LAN Access Control:** Local PBKDF2-SHA256 user accounts (Driver/Admin & Read-Only Spectator), lossless username renaming with full session migration, 1-tap endurance driver switching, session picker overlay with date-range calendar, and installable responsive PWA.
- **Open-Source Compliance:** Added `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`, and dataset attribution notices.

### Changed
- Standardized corner labels to concise motorsport `T`-notation (`T1`, `T4`, `T1 La Source`).
- Enforced SimHub active-game priority so background PlayStation GT7 packets are ignored while SimHub is running a non-GT7 simulator (ACC, iRacing, LMU).
- Unified Dashboard UI color and button hierarchy across primary actions, secondary actions, read-only displays, traffic-light statuses, and `fuchsia` purple sectors.

### Fixed
- Eliminated mid-lap GT7 pause time-delta jumps and compressed sector times by using the pause-immune lap clock and physical travel-time bridging in lap resampling.
- Prevented empty `GT7_NATIVE` (`0R`) ghost sessions via lazy session persistence on first completed lap plus automatic startup cleanup of orphaned 0-lap entries.
- Blocked random AI showroom image generation and hid cached placeholders for unresolved numeric GT7 car IDs.
- Removed the hardcoded `driver` username prefill in the login dialog in favor of remembering the last signed-in user.

[Unreleased]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.4...dev
[1.0.0-alpha.4]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.3...v1.0.0-alpha.4
[1.0.0-alpha.3]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.2...v1.0.0-alpha.3
[1.0.0-alpha.2]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.1...v1.0.0-alpha.2
[1.0.0-alpha.1]: https://github.com/faade21/sim-racing-coach/releases/tag/v1.0.0-alpha.1
