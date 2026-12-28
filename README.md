# 🏎️ AI Racing Sim Driver Coach (SimHub + Gemini)

Ein simulatorunabhängiger **KI-Renningenieur, Telemetrie-Analyst und Live-Pitwall-Stratege** für **Assetto Corsa Competizione (ACC)**, **iRacing**, **Le Mans Ultimate (LMU)** und **Gran Turismo 7 (GT7)** auf Basis von **SimHub**.

> **Kernprinzipien:**
> - **Kein Zwischenreingequatsche im Training:** Im Coaching-Modus meldet sich der Boxenfunk ausschließlich **nach Zieldurchfahrt** mit maximal **1–2 Kurven mit dem größten Zeit-Hebel**.
> - **Keine Fahrstil-Tipps im Rennen:** Im **Rennmodus (Pitwall)** fokussiert sich der Funk auf **Flaggen, Verkehr/Abstände, Sprit, Boxenfenster, Reifen** und einen **vollautomatischen KI-Taktikberater (Plan A / B / C)**.
> - **Alles aus einem Guss:** Das native SimHub C#-Plugin steuert das Backend direkt aus SimHub heraus – ohne offene Konsolenfenster.

---

## ✨ Features im Überblick

### 📊 1. Telemetrie- & Kurven-Analyse-Dashboard
- **Deterministische 2-Meter-Distanzanalyse & Live-Follow:** Jede Runde wird auf ein exaktes 2-m-Distanzraster resampled (inkl. 3D-Koordinaten-Fallback für Gran Turismo 7) und lokal in **SQLite + Apache Parquet** gespeichert. Mit **Live-Follow** springt die Analyse nach jeder beendeten Runde automatisch während der Fahrt weiter.
- **Gran Turismo 7 Auto- & Streckenerkennung:** Eingebundene GT7-Datenbank (**584 Fahrzeuge** + **87 Strecken-Koordinatensignaturen**, basierend auf *gt7-datalogger* / MIT) erkennt GT7-Fahrzeugnummern (z. B. `3600` → *Porsche 911 GT3 R (992) '22*) und GT7-Strecken (z. B. *Autodromo Nazionale Monza* inkl. Kurvennamen) automatisch aus der 3D-Telemetrie.
- **Automatische Kurvenerkennung & Fehler-Engine:** Erkennt automatisch Anbremszone, Apex und Exit und berechnet Bremspunkt-Versatz (m), Coasting-Dauer (s), Trail-Braking-Score, Apex-/Exit-Speed, ABS-/TC-Eingriffe sowie Reifentemperatur-Trends.
- **PB-Selbstcheck:** Auch deine schnellste Runde wird analysiert – auf absolute Technik-Hebel (Coasting, Trail-Braking, ABS/TC).
- **Synchronisierte Telemetrie-Graphen:** 4 gekoppelte Kanäle (Zeit-Delta, Speed, Gas/Bremse + ABS/TC, Gang/Lenkwinkel) mit Zoom & Kurven-Fokus sowie interaktiver **2D-Streckenkarte**.
- **Flexibles Layout & 6 Farbdesigns:** Einklappbare Einzel-Panels, seitliche Schiebe-Leisten, Runden-Stepper + Pfeiltasten-Navigation (`←` / `→`), **10-Hz Live-Board** und 6 wählbare Themes (inkl. *Pitwall Light*).
- **Runden teilen (`.coachlap.json`):** Exportiere schnelle Runden und lade fremde Referenzrunden direkt zum Telemetrie-Vergleich.
- **KI-Fahrzeug-Garage:** Generiert auf Wunsch pro Fahrzeugmodell genau **einmalig** ein Showroom-Bild und cached es lokal unter `data/car_images/`.

### 🏁 2. Live-Rennmodus (Pitwall & Hands-Free KI-Taktikberater)
- **Live-Sprit- & Boxenfenster-Rechner:** Verbrauch pro Runde, verbleibende Runden/Zeit (automatisch aus SimHub oder manuell überschreibbar), exakte Nachtankmenge inkl. Reserve und Boxenfenster-Status (`OK`, `PIT WINDOW`, `BOX NOW`).
- **Reifen- & Druck-Monitor:** Live-Temperaturen, Ziel-PSI-Abweichung und Verschleiß-Empfehlung für den Boxenstopp.
- **Flaggen & Traffic-Radar:** Echtzeit-Anzeige für Gelbe/Blaue Flagge, Full Course Yellow (FCY), Vordermann-/Hintermann-Abstände inkl. Aufholrate (`s/Runde`) und **0-ms-Sofortwarnungen** bei akuten Flaggen (lokal vorgecached).
- **Vollautomatischer KI-Taktikberater (Plan A / B / C):** Aktualisiert 3 konkrete Rennstrategien (z. B. *Standard / Undercut / Overcut / FCY-Stopp*) komplett **ohne Klicks am Monitor**:
  - automatisch nach **Runde 2** (Basis-Strategie),
  - bei **Boxenfenster ≤ 4 Runden**,
  - sofort bei **Full Course Yellow / Safety Car**,
  - alle **5 Runden** zur Neubewertung,
  - oder jederzeit per **Lenkrad-Taste (`RequestStrategyUpdate`)**.

### 🎧 3. Authentischer Boxenfunk & Konfigurierbare KI
- **Cloud-LLM & TTS frei konfigurierbar:** Standardmäßig **Google Gemini** (`gemini-3.5-flash-lite` + `gemini-2.5-flash-preview-tts`), alternativ beliebige **OpenAI-kompatible Endpunkte** (Token, URL, Modell).
- **Konstante Renningenieur-Stimme:** Wahl zwischen weiblicher und männlicher Stimme (z. B. `Kore` / `Charon`) mit **GT3-Boxenfunk-DSP** (Bandpass-EQ, sanfte Kompression, Start-Chirp, Roger-Beep & Squelch).

### 👥 4. LAN-Zugriff & Beobachter- / Login-Modus
- **Schaltbarer LAN-Zugriff im SimHub-Plugin:** Dashboard per Smartphone, Tablet oder Zweit-PC im lokalen Netzwerk öffnen (`http://<PC-IP>:8000`).
- **Beobachter- & Fahrer-Login (`Zugang & Beobachter`):**
  - **Standard (aus):** Direkt ohne Login loslegen.
  - **Aktiviert + Öffentlicher Beobachter:** Freunde/Spotter im LAN sehen Live-Telemetrie, Pitwall und Analysen im **Nur-Lesen-Modus** (keine Einstellungsänderungen, kein Löschen, keine kostenpflichtigen KI-Aufrufe).
  - **Aktiviert + Geschlossen:** Login für alle erforderlich – inkl. anlegbarer **Fahrer-** und **Beobachter-Konten** (gesalzene PBKDF2-SHA256-Hashes in `data/auth.json`).

### 🔌 5. Natives SimHub C#-Plugin (`simhub-plugin/`)
- Läuft direkt als SimHub-Plugin (**„AI Racing Coach Bridge“**) mit eigener **WPF-Steuerungsoberfläche** in SimHub:
  - Backend starten / stoppen / neu starten (unsichtbar über `pythonw.exe` ohne offene Konsole und ohne Handle-Vererbung auf Spiel-UDP-Ports).
  - LAN-Zugriff umschalten + Klick-Link direkt ins Dashboard.
  - 30-Hz UDP-Telemetrie-Bridge (`127.0.0.1:20777`) & Rückkanal (`20778`) für SimHub-Overlay-Properties (`AICoach.LastLapTip`, `AICoach.LastLapDelta`, `AICoach.PitAdvice`, …).
  - **Auf das Lenkrad mappbare SimHub-Actions** (*Steuerungen → Neues Mapping → Ziel: `CoachBridgePlugin.*`*):
    - `ToggleRadioMute` – Boxenfunk stumm-/einschalten (inkl. Sofort-Push im Standby/Menü)
    - `RequestStrategyUpdate` – Sofortiges KI-Strategie-Update (Plan A/B/C) anfordern
    - `ConfirmPitStop` – **Pit Confirm („Box diese Runde“)** mit gesprochener Boxenstopp-Checkliste, Pitwall-Banner, Zweitdruck = *Stay Out* & Auto-Reset nach Boxenausfahrt
  - **SimHub-Ereignis** (*Ereignisse*, z. B. für Lenkrad-LEDs / ShakeIt): `PitRadioReceived` (Status-Properties für Dash/LEDs: `PitConfirmed`, `RadioMuted`)

---

## 🏗️ Architektur

```mermaid
flowchart LR
    SIM["Simulatoren<br/>(ACC / iRacing / LMU / GT7)"] --> SH["SimHub<br/>+ C# Bridge Plugin"]
    SH -- "UDP 30 Hz (Port 20777)" --> BE["FastAPI Backend<br/>(Port 8000)"]
    BE -- "UDP Feedback (Port 20778)" --> SH
    BE --> STORE["SQLite + Parquet<br/>(2m Distanzraster)"]
    BE --> ANALYSE["Kurven- & Delta-Engine<br/>+ Race Strategy Engine"]
    ANALYSE --> AI["Gemini / OpenAI API<br/>(LLM + TTS + Car Garage)"]
    AI --> RADIO["GT3 Boxenfunk DSP<br/>& Audio-Ausgabe"]
    BE -- "REST + WebSockets + SPA" --> UI["React Dashboard<br/>(Analyse & Pitwall)"]
```

---

## 🚀 Installation & Schnellstart

### Voraussetzungen (Windows)
- **SimHub** (Standardpfad `C:\Program Files (x86)\SimHub\`, .NET Framework 4.8)
- **Python 3.12+**
- **Node.js 20+** (zum Bauen des React-Dashboards)
- **Google Gemini API-Key** (aus [Google AI Studio](https://aistudio.google.com/)) – oder ein OpenAI-kompatibler API-Key

### 1. Repository klonen & Abhängigkeiten installieren
```powershell
git clone https://github.com/faade21/sim-racing-coach.git
cd sim-racing-coach

# Backend Virtual Environment & Pakete
python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

# Frontend bauen (wird anschließend direkt vom Backend auf Port 8000 ausgeliefert)
npm install --prefix frontend
npm run build --prefix frontend
```

### 2. Optional: `.env` vorbereiten
```powershell
Copy-Item .env.example .env
```
Du kannst deinen Gemini API-Key entweder in `.env` eintragen oder später komfortabel direkt im Dashboard unter **„KI & Funk einrichten“** speichern.

### 3. SimHub C#-Plugin kompilieren & installieren
Führe **`install_simhub_plugin.bat`** als **Administrator** aus (oder via PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File .\simhub-plugin\build_and_install.ps1 -Install
```
Danach:
1. **SimHub neu starten** und unter **Settings → Plugins** das Plugin **„AI Racing Coach Bridge“** aktivieren.
2. Im Plugin-Tab auf **„Backend starten“** und **„Dashboard öffnen“** klicken → öffnet `http://127.0.0.1:8000` (inkl. Demo-Session zum sofortigen Testen).

> **Alternative ohne SimHub-Autostart:** Du kannst Backend & Dashboard auch direkt per PowerShell starten:
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\start_coach.ps1
> ```

---

## 🛠️ Entwicklung & Tests

```powershell
# Backend-Tests ausführen (8 End-to-End & Unit-Tests)
Push-Location backend
.\.venv\Scripts\pytest.exe -v
Pop-Location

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
├── backend/                  # FastAPI Backend, Telemetrie-Ingest, Analyse, KI & Auth
│   ├── app/
│   │   ├── analysis/         # 2m-Resampling, Kurvenerkennung, Delta- & Fehler-Engine
│   │   ├── api/              # REST- & WebSocket-Endpunkte + SPA-Hosting
│   │   ├── coach/            # Gemini/OpenAI Debrief, GT3 Boxenfunk-TTS, Car Garage
│   │   ├── ingest/           # UDP-Receiver, Lap-Slicer (inkl. GT7-Fallback), Demo-Generator
│   │   ├── race/             # Live-Rennstrategie (Sprit/Reifen/Flaggen) & Plan A/B/C Berater
│   │   ├── storage/          # SQLite-Metadaten & Parquet-Traces
│   │   └── auth.py           # Fahrer-/Admin-Login & Read-Only Beobachter-Modus
│   ├── tests/                # Pytest-Suite
│   └── run_silent.py         # Konsolenfreier Starter für das SimHub-Plugin
├── frontend/                 # React + TypeScript + Tailwind + ECharts Dashboard
│   └── src/components/       # LiveBoard, TelemetryCharts, TrackMap2D, RaceModeView, SettingsModal, LoginModal
├── simhub-plugin/            # Natives SimHub C#-Plugin inkl. WPF-Steuerung & Build-Skript
├── install_simhub_plugin.bat # 1-Klick-Installer (als Admin) für das SimHub-Plugin
├── start_coach.ps1           # Manueller Schnellstart
└── .env.example              # Konfigurationsvorlage
```

---

## 🔒 Datenschutz & Sicherheit
- Lokale Geheimnisse & Nutzerdaten (`.env`, `data/auth.json`, `data/ai_settings.json`, `data/coach.db`, Telemetrie-Parquets, Audio- & Fahrzeugbild-Cache) sind vollständig über `.gitignore` ausgeschlossen und werden niemals ins Repository committed.
- Im LAN-Betrieb schützt der optionale **Beobachter- & Login-Modus** alle Einstellungen und kostenpflichtigen KI-Endpunkte über gehashte Passwörter (PBKDF2-SHA256) und Bearer-Tokens.
