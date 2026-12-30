# Changelog

All notable changes to **AI Racing Sim Driver Coach & Live Pitwall Strategist** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.2...dev
[1.0.0-alpha.2]: https://github.com/faade21/sim-racing-coach/compare/v1.0.0-alpha.1...v1.0.0-alpha.2
[1.0.0-alpha.1]: https://github.com/faade21/sim-racing-coach/releases/tag/v1.0.0-alpha.1
