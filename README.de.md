> 🇬🇧 [English README](README.md) | 🇩🇪 **Deutsch**

# 🏎️ AI Racing Sim Driver Coach & Live Pitwall Strategist

Ein simulatorunabhängiger **KI-Renningenieur, Telemetrie-Analyst und Live-Pitwall-Stratege** für **Assetto Corsa Competizione (ACC)**, **iRacing**, **Le Mans Ultimate (LMU)** und **Gran Turismo 7 (GT7)** – wahlweise **lokal auf dem Gaming-PC** oder **24/7 als Docker-Container auf einem Homeserver / NAS** mit bidirektionaler **SimHub-Anbindung**, **nativem GT7 Direkt-UDP** und vollständiger **Englisch / Deutsch (`EN / DE`) Mehrsprachigkeit**.

> **Kernprinzipien:**
> - **Kein Zwischenreingequatsche im Training:** Im Coaching-Modus meldet sich der Boxenfunk ausschließlich **nach Zieldurchfahrt** mit maximal **1–2 Kurven mit dem größten Zeit-Hebel**.
> - **Keine Fahrstil-Tipps im Rennen:** Im **Rennmodus (Pitwall)** fokussiert sich der Funk streng auf **Flaggen, Verkehr/Abstände, Sprit-Korridor, Boxenfenster, Pflichtstopps, Reifen** und einen **vollautomatischen KI-Taktikberater (Plan A / B / C)**.
> - **PlayStation als Single Source of Truth für GT7:** Nativer GT7 UDP-Empfänger (Salsa20) mit optionaler **Zero-Copy 1:1 UDP-Durchleitung** an SimHub (Bass-Shaker / Dashes) – läuft auch komplett ohne gestartetes SimHub.

---

## ✨ Features im Überblick (`v1.0.0-alpha`)

### 🌐 0. Vollständige Mehrsprachigkeit (`EN / DE`)
- **Automatische Browser-Erkennung & 1-Klick-Umschalter:** Erkennt beim Erststart automatisch die Browser-Sprache (`de*` → Deutsch, sonst Englisch) und lässt sich jederzeit im Schnell-Menü oder in den Einstellungen umschalten.
- **Durchgängig synchronisiert:** Dashboard, Telemetrie-Diagnosen (Kurven, Geraden, Reifen, Vorfälle), Live-Rennmodus, KI-Renningenieur-Prompts, Taktikberater (Plan A/B/C) und Boxenfunk-Stimme (inkl. sprachgetrenntem Audio-Cache) passen sich live an.

### 📡 1. Nativer GT7 Direkt-UDP-Empfang & Zero-Copy 1:1 Relay
- **Direkte PlayStation-Verbindung:** Sendet den GT7-Heartbeat (`A` 296 B / `B` 316 B / `~` 344 B) an Port `33739` und entschlüsselt alle Pakete in reinem Python (**Salsa20**).
- **Echte GT7-Zusatzsignale:** Wertet echte `SimulatorFlags` (`Paused`, `CarOnTrack`, `Loading`, `TCSActive`), Lenkwinkel (`0x128` in Paket `B`/`~`) sowie **echtes ABS-Regeln (`0x13D`) & präzises TCS (`0x13C`)** aus Paket `~` (344 B) aus – Pausen im Rennen verfälschen weder Rundenzeit noch Spritverbrauch.
- **Zero-Copy 1:1 UDP-Relay:** Leitet auf Wunsch jedes verschlüsselte Rohpaket unverändert an SimHub weiter (`127.0.0.1:33741` oder Gaming-PC-IP bei Docker-Betrieb) – alternativ auch passiver Empfang per SimHub-GT7-Forwarding (PlayStation-IP leer lassen).
- **Alles im Dashboard konfigurierbar (ohne Neustart):** Unter *Menü → SimHub & GT7* sind PlayStation-IP, Ports, Pakettyp, Relay JA/NEIN und Live-Diagnose (`Hz`, Paketgröße, Status) jederzeit änderbar.
- **Automatische GT7-Datenbank:** 584 Fahrzeuge + 87 Strecken-Koordinatensignaturen (*gt7-datalogger*, MIT) inkl. automatischer wöchentlicher Aktualisierung und 1-Klick-Refresh.

### 📊 2. Telemetrie-, Sektoren-, Kurven- & Geraden-Analyse
- **Deterministische 2-Meter-Distanzanalyse & Live-Follow:** Jede Runde wird auf ein exaktes 2-m-Distanzraster resampled (inkl. 3D-Koordinaten-Fallback & Rolling-Start-Trimming für GT7) und lokal in **SQLite + Apache Parquet** gespeichert.
- **Virtuelle 2-m-Sektoren & Purple Sectors:** Exakte S1/S2/S3-Splits (über räumliche FIA-Zeitmesslinien), **Purple Sectors** (`fuchsia` exklusiv für Session-Best-Sektoren) und **theoretische Bestzeit**.
- **Ortsunabhängige Boxen- & Vorfall-Erkennung:** Erkennt Dreher (`DREHER`), Abflüge (`ABFLUG`), Einzel-Sektor-Ausreißer (`AUSREISSER`) sowie Boxenfahrten (`BOX IN`, `BOX OUT`, `BOX IN/OUT` auch bei mittigen Boxengassen wie *Eiger Nordwand*, bereits auf Runde 1 ohne Referenzrunde, und inkl. GT7-Renn-Cutscene-Schutz).
- **Kurven-, Geraden-, Gang- & Schaltdrehzahl-Analyse (2-Stufen-Kurven-Engine):**
  - **Stufe 1 (Echte Strecken):** Übernimmt 100 % offizielle Kurvennummern, Kurvennamen, benannte Geraden & Sektor-Marker aus [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (inkl. lokalem Cache in `data/track_data/` und Cross-Sim-Matching für ACC, iRacing, LMU & echte GT7-Strecken).
  - **Stufe 2 (Phantasiestrecken & unbekannte Layouts, z. B. *Eiger Nordwand*):** Kombinierter **2D-Krümmungs- (`pos_x/pos_z`) + Geschwindigkeits-Detektor** mit streckenlängen-abhängigem Mindestabstand.
  - Analysiert pro Kurve Bremspunkt-Versatz (m), Coasting-Dauer (s), Trail-Braking-Score, Apex-/Exit-Speed, Apex-Gang, Min-RPM sowie Geraden-Topspeed, Vollgasanteil, Schaltdrehzahl-Verluste & **PB-Selbstcheck**.
- **5 gekoppelte Telemetrie-Kanäle & 2D-Streckenkarte:** Zeit-Delta, Speed, Gas/Bremse + ABS/TC, Gang/Drehzahl und Lenkwinkel mit Synchron-Zoom & Kurven-Fokus.
- **Session-Picker-Overlay & Referenz-Bibliothek:** Schnelle Filter nach Spiel, Fahrer, Strecke, Fahrzeug und Zeitraum (inkl. Kalender); eigene PBs oder importierte `.coachlap.json`-Runden lassen sich mit Setup-/Reifen-Notizen in der **Referenz-Bibliothek** verwalten.
- **KI-Fahrzeug-Garage:** Generiert auf Wunsch pro Fahrzeug genau **einmalig** ein Showroom-Bild (`data/car_images/`).

### 🏁 3. Live-Rennmodus (Pitwall & Hands-Free KI-Taktikberater)
- **Live-Sprit- & Strategie-Rechner:** Verbrauch pro Runde, selbstlernender Sprit-vs.-Pace-Faktor, Spritsparen vs. Zusatzstopp ab Runde 2 (inkl. konfigurierbarem Boxenstopp-Zeitverlust), dynamischer Sprit-Korridor, Pflichtstopp-Zähler und pace-basierte Reifenverschleiß-Schätzung für GT7.
- **Boxen-Erinnerungen:** Keine sinnlosen Boxenrufe in der letzten Runde; rechtzeitige Erinnerung im letzten Streckendrittel inkl. Pit-Limiter- & Boxenlinien-Hinweis.
- **Flaggen & Traffic-Radar:** Gelbe/Blaue Flagge, Full Course Yellow (FCY), Abstände inkl. Aufholrate (`s/Runde`) und **0-ms-Sofortwarnungen** (lokal vorgecached).
- **Vollautomatischer KI-Taktikberater (Plan A / B / C):** Aktualisiert 3 Rennstrategien freihändig nach Runde 2, im Boxenfenster, bei FCY, alle 5 Runden oder per **Lenkrad-Taste (`RequestStrategyUpdate`)**.

### 🎧 4. Prioritäts-Boxenfunk, Browser-Audio & Windows-Plugin-Audio
- **4-Stufen-Prioritäts-Funk-Queue (`PitRadioQueue`):** Kritische P1-Warnungen (Flaggen, *BOX NOW*) unterbrechen niedrigere Durchsagen; kein Verschlucken oder Überschneiden von Funksprüchen.
- **Cloud-LLM & TTS frei konfigurierbar:** Standardmäßig **Google Gemini** (`gemini-2.5-flash` / `gemini-3.8-flash` + `gemini-2.5-flash-preview-tts`), alternativ beliebige **OpenAI-kompatible Endpunkte** inkl. automatischem lokalem Windows-SAPI-Fallback bei TTS-Quota-Limits.
- **GT3-Boxenfunk-DSP:** Konstante Renningenieur-Stimme (`Charon` / `Kore` / frei wählbar) mit Bandpass-EQ, Kompression, Start-Chirp, Roger-Beep & Squelch.
- **Flexibles Audio-Routing:** Abspielbar direkt im **Browser / PWA** (Tablet, Handy, PC) **oder** schaltbar direkt über das **SimHub-Plugin auf Windows** (ideal für Docker / VR ohne offenen Browser).

### 📱 5. Responsive PWA, Multi-Fahrer-Endurance & Zugangsschutz
- **Installierbare PWA (Smartphone, Tablet & Desktop):** Eigenes Tacho-Icon, Network-First Service Worker, 4-Tab-Mobile-Navigation, Tablet-Drawer, **Bildschirm-wach-halten (Wake Lock)** und 6 Farbthemes (*Carbon Cyan*, *Scuderia Rosso*, *Papaya McLaren*, *British Racing Green*, *Midnight Telemetry*, *Pitwall Light*).
- **1-Tap Langstrecken-Fahrerwechsel & Umbenennung:** Schneller Stint-Wechsel am Lenkrad für mehrere Teamfahrer in einem Browser sowie sichere Umbenennung von Fahrerprofilen inkl. Session-Migration.
- **Simulator-Wechsler:** Schaltet das aktive Spiel in SimHub direkt aus dem Dashboard um – lokal über `SimHubWPF.exe` oder im Docker-Betrieb bidirektional per UDP über das SimHub-Plugin.
- **Beobachter- & Login-Modus:** Optionaler LAN-Schutz mit Fahrer-/Admin- und Beobachter-Konten (PBKDF2-SHA256-Hashes & persistente Bearer-Tokens).

### 🔌 6. Natives SimHub C#-Plugin (`simhub-plugin/`)
- **Zwei Modi direkt in SimHub umschaltbar:**
  - **Lokal:** Startet/stoppt das Python-Backend unsichtbar im Hintergrund (`pythonw.exe`, ohne offenes Konsolenfenster).
  - **Remote / Docker-Server:** Verbindet sich mit einem Homeserver/Docker-Container (kein lokales Python nötig!).
- **Bidirektional über UDP (`20777` ↔ `20778`):** Sendet Telemetrie, Lenkrad-Tasten & Live-Status (`simhub_status`) an den Server; empfängt Overlay-Properties (`LastLapTip`, `LastLapDelta`, `PitConfirmed`, `RadioMuted`), `switch_game`-Befehle und schaltbares **Windows-Boxenfunk-Audio**.
- **Lenkrad-Actions (`CoachBridgePlugin.*`):** `ToggleRadioMute`, `RequestStrategyUpdate`, `ConfirmPitStop` + SimHub-Event `PitRadioReceived`.

---

## 🏗️ Architektur

```mermaid
flowchart LR
    PS5["PlayStation 5<br/>(GT7 UDP 33739/33740)"] -- "Salsa20 60 Hz" --> BE
    BE -- "1:1 UDP Relay (33741, optional)" --> SH
    SIM["PC-Simulatoren<br/>(ACC / iRacing / LMU)"] --> SH["SimHub (Gaming-PC)<br/>+ C# Bridge Plugin"]
    SH -- "UDP 20777<br/>Telemetrie, Tasten, Status" --> BE["FastAPI Backend<br/>(Lokal oder Docker :8000)"]
    BE -- "UDP 20778<br/>Tipps, switch_game, Audio-URL" --> SH
    BE --> STORE["SQLite + Parquet<br/>(2m Raster in /data)"]
    BE --> ANALYSE["Sektor-, Kurven-, Geraden-<br/>& Race Strategy Engine"]
    ANALYSE --> AI["Gemini / OpenAI API<br/>(LLM + TTS + Car Garage)"]
    AI --> RADIO["Prioritäts-Queue &<br/>GT3 Boxenfunk DSP"]
    BE -- "REST + WebSockets + PWA" --> UI["React Dashboard (EN/DE)<br/>(PC / Tablet / Smartphone)"]
```

---

## 🚀 Installation & Betrieb

### Variante A: Docker-Container auf Homeserver / NAS (empfohlen für 24/7 & GT7)

Das `linux/amd64`-Image wird über GitHub Actions automatisch nach **GitHub Container Registry (`ghcr.io`)** gebaut. Alle Änderungen pro Version stehen in [CHANGELOG.md](CHANGELOG.md).

**Release-Kanäle (Docker-Tags):**
- **`:latest`** (Standard, empfohlen) – ausschließlich getestete, stabile Releases (`main`, Tags wie `v1.0.0`).
- **`:beta`** – Test- & Vorab-Builds direkt vom `dev`-Branch bzw. Pre-Release-Tags (`v1.0.0-alpha.x`, `v1.0.0-beta.x`).

1. **`docker-compose.yml` anlegen** (siehe [docker-compose.yml](docker-compose.yml)):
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
         - TZ=Europe/Berlin
       volumes:
         - ./data:/app/data
   ```
   *(Für die öffentliche GHCR-Registry ist kein `docker login` erforderlich. Nur bei privaten Forks ist ein GitHub PAT mit `read:packages` nötig.)*
2. **Starten:**
   ```bash
   docker compose pull && docker compose up -d
   ```
3. **Dashboard öffnen:** `http://<Homeserver-IP>:8000` (oder über deinen SSL Reverse Proxy mit **Websockets Support EIN** als installierbare PWA).
4. **Optional – SimHub auf dem Gaming-PC anbinden:**
   - Die ZIP-Datei des SimHub-Plugins aus den GitHub Releases laden (oder selbst mit `install_simhub_plugin.bat` als Administrator installieren – öffnet automatisch UDP-Port `20778` in der Windows-Firewall).
   - In SimHub → **AI Racing Coach**: **„Use Remote / Docker Server“** anhaken, Homeserver-IP eintragen und bei Bedarf **„Play Pit Radio audio directly via Windows“** aktivieren.

---

### Variante B: Lokale Windows-Installation (Gaming-PC)

#### Voraussetzungen
- **SimHub** (`C:\Program Files (x86)\SimHub\`, .NET Framework 4.8)
- **Python 3.12+** & **Node.js 20+**
- **Google Gemini API-Key** ([Google AI Studio](https://aistudio.google.com/)) oder ein OpenAI-kompatibler API-Key

#### Einrichtung
```powershell
git clone https://github.com/faade21/sim-racing-coach.git
cd sim-racing-coach

# Backend Virtual Environment & Pakete
python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

# Frontend bauen (wird anschließend direkt von FastAPI auf Port 8000 ausgeliefert)
npm install --prefix frontend
npm run build --prefix frontend
```

Optional `.env` aus `.env.example` kopieren (API-Key kann alternativ auch direkt im Dashboard unter *KI & Funk* gespeichert werden), danach **`install_simhub_plugin.bat`** als **Administrator** ausführen, SimHub neu starten und **„AI Racing Coach Bridge“** aktivieren.

> **Manueller Schnellstart ohne SimHub-Autostart:**
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\start_coach.ps1
> ```

---

## 🛠️ Entwicklung & Tests

```powershell
# Backend-Testsuite ausführen
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v

# Frontend Dev-Server (Hot Reload auf Port 5173 mit Proxy zu Port 8000)
npm run dev --prefix frontend

# Frontend Produktions-Build (für Auslieferung über FastAPI auf Port 8000)
npm run build --prefix frontend

# SimHub C#-Plugin nur kompilieren (ohne Installation)
powershell -ExecutionPolicy Bypass -File .\simhub-plugin\build_and_install.ps1
```

---

## 📁 Projektstruktur

```text
├── .github/workflows/        # Docker Build & Push (GHCR) + Release Assets
├── backend/                  # FastAPI Backend, Telemetrie-Ingest, Analyse, KI & Auth
│   ├── app/
│   │   ├── analysis/         # 2m-Resampling, Kurven/Geraden/Sektoren, Pit-Limiter & GT7-Katalog
│   │   ├── api/              # REST-, WebSocket-Endpunkte & PWA/SPA-Hosting
│   │   ├── coach/            # Gemini/OpenAI Debrief, GT3 Boxenfunk-TTS, Priority Queue, Car Garage
│   │   ├── ingest/           # SimHub UDP, Nativer GT7 Salsa20 UDP + 1:1 Relay, Lap-Slicer
│   │   ├── race/             # Live-Rennstrategie (Sprit/Reifen/Pflichtstopps/Flaggen) & Plan A/B/C
│   │   ├── storage/          # SQLite-Metadaten & Parquet-Traces
│   │   └── auth.py           # Fahrer-/Admin-Login, Beobachter-Modus & Multi-Driver-Stints
│   ├── tests/                # Pytest-Suite (End-to-End-, Strategie-, Telemetrie- & i18n-Tests)
│   └── run_silent.py         # Konsolenfreier Starter für das SimHub-Plugin
├── frontend/                 # React + TypeScript + Tailwind + ECharts PWA Dashboard (EN / DE)
│   ├── public/               # PWA Manifest, Service Worker & Tacho-Icons
│   └── src/
│       ├── i18n/             # Zentrale EN/DE-Übersetzungen & Browser-Spracherkennung
│       └── components/       # LiveBoard, TelemetryCharts, TrackMap2D, RaceModeView, SettingsModal, ...
├── simhub-plugin/            # Natives SimHub C#-Plugin (Lokal/Remote, Windows-Audio, WPF-UI)
├── Dockerfile                # Multi-Stage Docker-Image (Node 22 -> Python 3.12-slim)
├── docker-compose.yml        # Fertiges Homeserver-/NAS-Compose-Setup
├── .dockerignore             # Striktes Ausschließen von Secrets & Laufzeitdaten aus Images
├── install_simhub_plugin.bat # 1-Klick-Installer (als Admin) für SimHub-Plugin & Firewall
└── start_coach.ps1           # Manueller Entwicklungs-Starter
```

---

## 🔒 Datenschutz, Sicherheit & Rechtliche Hinweise

### Datenschutz & externe Dienste
- **Lokale Datenhaltung:** Alle Telemetrie-Aufzeichnungen, Rundenzeiten, SQLite-Datenbanken und Einstellungen bleiben ausschließlich lokal auf deinem PC bzw. Homeserver. Lokale Geheimnisse & Nutzerdaten (`.env`, `data/auth.json`, `data/ai_settings.json`, `data/gt7_udp_settings.json`, `data/coach.db`, Telemetrie-Parquets, Audio- & Bild-Cache) sind über `.gitignore` und `.dockerignore` strikt ausgeschlossen.
- **KI-Coaching & API-Kosten (optional):** Nur wenn du in den Einstellungen einen **eigenen API-Key** (Google Gemini oder OpenAI-kompatibler Endpunkt) hinterlegst, werden Runden- und Kurven-Zusammenfassungen zur Analyse, Sprachausgabe (TTS) oder optionalen Fahrzeugbild-Generierung an den gewählten Anbieter gesendet. Eventuelle API-Kosten entstehen direkt über deinen eigenen Account beim jeweiligen Anbieter.
- **Offizielle Streckendaten (optional zur Laufzeit):** Beim Öffnen realer Rennstrecken lädt das Backend optional öffentliche Kurven- & Sektordaten von [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (Lizenz: **CC BY-NC-SA 4.0**, *Lovely Sim Racing*) und cached sie lokal in `data/track_data/`. Diese Daten sind nicht Bestandteil des Git-Repositories oder des Docker-Images und dürfen gemäß CC BY-NC-SA 4.0 nur nicht-kommerziell genutzt werden.

### Betrieb & Sicherheit (LAN-Hinweis)
- Die Anwendung ist für den Betrieb im **eigenen lokalen Netzwerk (LAN)** ausgelegt. Stelle Port `8000` (und insbesondere die UDP-Ports `20777`, `20778`, `33740`) **nicht ungeschützt direkt ins öffentliche Internet**.
- Für den Zugriff im Heimnetz (z. B. über Tablet/Handy) schützt der integrierte **Beobachter- & Login-Modus** alle Einstellungen und kostenpflichtigen KI-Endpunkte über gehashte Passwörter (PBKDF2-SHA256) und Bearer-Tokens; für externen Zugriff nutze ein VPN (z. B. WireGuard/Tailscale) oder einen Reverse Proxy mit HTTPS und aktiviertem Login-Modus.

### Lizenz, Drittanbieter & Markenrecht
- **Projektlizenz:** **Apache License 2.0** — siehe [`LICENSE`](./LICENSE) und [`NOTICE`](./NOTICE). Die Software wird *„AS IS“* ohne Gewährleistung oder Haftung bereitgestellt.
- **Drittanbieter-Lizenzen & Datenquellen:** Vollständige Nachweise (inkl. MIT-Lizenztext für *gt7-datalogger* / *gt7info*, CC BY-NC-SA 4.0 für *Lovely Sim Racing* sowie Open-Source-Bibliotheken) stehen in [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) und [`backend/app/data/ATTRIBUTION.md`](./backend/app/data/ATTRIBUTION.md).
- **Keine fremden Binaries oder Spiele-Logos:** Dieses Repository und die Docker-Images enthalten keine SimHub-DLLs und keine urheberrechtlich geschützten Spiele-Logos.
- **Unabhängiges Community-Projekt:** Inoffizielle Community-Integration (inkl. passivem Auslesen lokaler GT7-UDP-Telemetrie) – nicht verbunden mit, unterstützt oder gesponsert von Sony Interactive Entertainment / Polyphony Digital, Kunos Simulazioni, iRacing.com Motorsport Simulations, Studio 397 oder SimHub. Alle genannten Produktnamen und Marken sind Eigentum ihrer jeweiligen Inhaber.
