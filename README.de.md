> 🇬🇧 [English README](README.md) | 🇩🇪 **Deutsch**

# 🏎️ AI Racing Sim Driver Coach & Live Pitwall Strategist

Dein persönlicher **KI-Renningenieur, Telemetrie-Analyst und Live-Pitwall-Stratege** für **Gran Turismo 7 (GT7)**, **Assetto Corsa Competizione (ACC)**, **iRacing** und **Le Mans Ultimate (LMU)** – wahlweise **lokal auf dem Windows Gaming-PC** oder **24/7 als Docker-Container auf einem Homeserver / NAS**, komplett auf **Deutsch & Englisch (`DE / EN`)**.

> **Warum dieses Projekt entstanden ist:**
> Ursprünglich als Hobby-Projekt für und mit meinem Sohn am heimischen Sim-Rig gestartet – zu 100 % per AI-Assisted Development (*„Vibe Coding“*) entstanden, aber im echten GT7- und SimHub-Einsatz auf Herz und Nieren getestet. Feedback, Ideen, Bug-Reports und Pull Requests sind herzlich willkommen!

![AI Racing Sim Coach — Analyse-Übersicht](docs/screenshots/analysis-overview.jpg)

---

## 🖼️ Einblicke in Dashboard & SimHub-Plugin

| 5-Kanal-Telemetrie & KI-Renningenieur | Live-Pitwall & Taktikberater (Plan A / B / C) |
| :---: | :---: |
| ![Telemetrie & KI-Renningenieur](docs/screenshots/telemetry-ai-engineer.jpg) | ![Live-Rennmodus Pitwall](docs/screenshots/race-mode-pitwall.jpg) |
| **Basic-Einstellungen (GT7 Direkt-UDP)** | **Expertenmodus (Stimme, DSP & Modelle)** |
| ![Basic-Einstellungen](docs/screenshots/settings-basic.jpg) | ![Expertenmodus-Einstellungen](docs/screenshots/settings-expert.jpg) |
| **Schnell-Menü, Farbthemes & Sprache (`EN / DE`)** | **Natives SimHub C#-Bridge-Plugin** |
| ![Schnell-Menü & Farbthemes](docs/screenshots/quick-menu-themes.jpg) | ![SimHub C#-Bridge-Plugin](docs/screenshots/simhub-plugin.jpg) |

---

## 🎯 Kernprinzipien

- **Kein Zwischenreingequatsche im Training:** Im Coaching-Modus bleibt der Boxenfunk während der Runde komplett stumm und meldet sich erst **nach Zieldurchfahrt** mit maximal **1–2 Kurven mit dem größten Zeit-Hebel**.
- **Keine Fahrstil-Belehrungen im Rennen:** Im **Rennmodus (Pitwall)** konzentriert sich der Funk streng auf den Rennbetrieb – **Flaggen, Verkehr & Abstände, Sprit-Korridor, Boxenfenster, Pflichtstopps, Reifen** und einen **vollautomatischen KI-Taktikberater (Plan A / B / C)**.
- **Lokal & Privat:** Alle Telemetrie-Runden, Rundenzeiten, Einstellungen und Benutzerkonten bleiben ausschließlich auf deinem eigenen PC oder Homeserver.

---

## ✨ Features im Überblick

### 📡 Nativer GT7 PlayStation Direkt-UDP & SimHub-Bridge
- **Gran Turismo 7 Direkt-UDP:** Verbindet sich direkt mit deiner PlayStation 5 (`Salsa20`, 60 Hz) inkl. echtem Pause-/Lade-Flag, Lenkwinkel sowie ABS- & TCS-Signalen – läuft auch komplett ohne gestartetes SimHub.
- **Optionales 1:1 UDP-Relay:** Leitet jedes verschlüsselte Rohpaket unverändert an SimHub (Bass-Shaker / Dashes) weiter.
- **PC-Simulatoren über natives SimHub C#-Plugin:** Bidirektionale Anbindung für **ACC, iRacing, LMU** und GT7 inkl. Lenkrad-Tasten (`ToggleRadioMute`, `RequestStrategyUpdate`, `ConfirmPitStop`), Simulator-Wechsler und optionalem Windows-Boxenfunk-Audio.

### 📊 Telemetrie-, Sektoren- & Kurven-Analyse
- **Offizielle Kurvennamen & Sektoren:** Nutzt echte FIA-Kurvennummern, Kurvennamen, benannte Geraden und virtuelle Purple Sectors (sowie automatische 2D-Krümmungserkennung für Phantasiestrecken wie *Eiger Nordwand*).
- **5 gekoppelte Telemetrie-Kanäle & 2D-Streckenkarte:** Zeit-Delta, Geschwindigkeit, Gas/Bremse + ABS/TC-Markierungen, Gang/Drehzahl und Lenkwinkel mit Synchron-Zoom & Kurven-Fokus.
- **Referenz-Bibliothek & Teilen:** Speichere eigene Bestrunden mit Reifen-/Setup-Notizen oder importiere geteilte `.coachlap.json`-Runden (abgesichert per SHA-256-Prüfsumme & physikalischer Telemetrie-Prüfung).

### 🏁 Live-Rennmodus (Pitwall) & Echter GT3-Boxenfunk
- **Sprit- & Strategie-Rechner:** Selbstlernender Spritsparen-vs.-Zusatzstopp-Vergleich, dynamischer Sprit-Korridor, Pflichtstopp-Zähler, pace-basierte Reifenverschleiß-Schätzung (auch für GT7) und rechtzeitige Boxen-Erinnerungen.
- **Hands-Free KI-Taktikberater (Plan A / B / C):** Aktualisiert Rennstrategien vollautomatisch ab Runde 2, im Boxenfenster, bei FCY oder per Lenkrad-Taste.
- **4-Stufen-Prioritäts-Boxenfunk:** Kritische Warnungen (Flaggen, *BOX NOW*) unterbrechen niedrigere Meldungen; authentischer **GT3-Boxenfunk-DSP** mit Google Gemini oder OpenAI-kompatiblen APIs.

### 📱 Einfacher Start, PWA & Multi-Fahrer-Betrieb
- **Geführter First-Run Setup Wizard:** Richtet Fahrer-Konto, optionalen KI-Key und Lokal- vs. Docker/GT7-Modus in ca. 60 Sekunden ein.
- **Basic- & Expertenmodus in den Einstellungen:** Aufgeräumte Standard-Ansicht ab Werk; erweiterte Modelle, Endpunkte, Ports und Kataloge per globalem Schalter einblendbar.
- **Installierbare Responsive PWA:** Für PC, Tablet und Smartphone inkl. Bildschirm-wach-halten (Wake Lock), 6 Motorsport-Themes, Live-Sprachumschalter (`DE / EN`), 1-Tap Langstrecken-Fahrerwechsel sowie optionalem LAN-Login & Beobachter-Modus.

---

## 🚀 Schnellstart

### Variante A: Docker auf Homeserver / NAS (empfohlen für 24/7 & GT7)

Fertige `linux/amd64`-Images liegen automatisch in der GitHub Container Registry (`ghcr.io`):
- **`:beta`** *(aktuelle Public Alpha)* – neueste Vorab-Builds (`v1.0.0-alpha.x` / `dev`).
- **`:latest`** – stabile Releases (ab finalem `v1.0.0`).

1. `docker-compose.yml` anlegen (siehe [docker-compose.yml](docker-compose.yml)):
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
         - TZ=Europe/Berlin
       volumes:
         - ./data:/app/data
   ```
2. Container starten:
   ```bash
   docker compose pull && docker compose up -d
   ```
3. **`http://<Homeserver-IP>:8000`** öffnen – der **Setup-Assistent** führt dich direkt durch Konto-Anlage, optionalen KI-Key und GT7 PlayStation-IP.
4. *(Optional für PC-Sims oder SimHub-Shaker)* Das **SimHub-Plugin-ZIP** aus den [GitHub Releases](https://github.com/faade21/sim-racing-coach/releases) herunterladen, `install_simhub_plugin.bat` als Administrator ausführen und in SimHub → **AI Racing Coach** **„Use Remote / Docker Server“** aktivieren.

### Variante B: Lokal auf Windows Gaming-PC

**Voraussetzungen:** [SimHub](https://www.simhubdash.com/), Python 3.12+, Node.js 20+ sowie optional ein [Google Gemini](https://aistudio.google.com/) oder OpenAI-kompatibler API-Key.

```powershell
git clone https://github.com/faade21/sim-racing-coach.git
cd sim-racing-coach

python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt

npm install --prefix frontend
npm run build --prefix frontend
```

Danach **`install_simhub_plugin.bat`** als Administrator ausführen, SimHub neu starten, unter *Settings → Plugins* **„AI Racing Coach Bridge“** aktivieren und **`http://localhost:8000`** öffnen.

---

## 🔌 Netzwerk-Ports & Passwort-Wiederherstellung

| Port | Protokoll | Zweck |
| :--- | :--- | :--- |
| `8000` | TCP | Dashboard Web-UI, REST-API & WebSockets (PWA) |
| `20777` | UDP | Eingehende Telemetrie, Lenkrad-Tasten & Status vom SimHub-Plugin |
| `20778` | UDP | Ausgehende Tipps, `switch_game`-Befehle & Audio-URLs an SimHub |
| `33739` | UDP | Ausgehender GT7-Heartbeat an die PlayStation 5 |
| `33740` | UDP | Eingehende verschlüsselte GT7-Telemetrie von der PlayStation 5 |
| `33741` | UDP | Optionales 1:1 GT7-UDP-Relay-Ziel (z. B. SimHub GT7-Port) |

**Fahrer-/Admin-Passwort vergessen?** Sicher direkt über die Server-/PC-Shell zurücksetzen – ohne Sessions oder Runden zu verlieren:
```bash
# Docker / Homeserver
docker exec -it sim-racing-coach python -m app.reset_password <benutzername>

# Login-Schutz vorübergehend deaktivieren (Konten & Daten bleiben erhalten)
docker exec -it sim-racing-coach python -m app.reset_password --disable-auth
```

---

## 🤝 Mitwirken & Entwicklung

Du möchtest am Code mitarbeiten, die Test-Suite ausführen oder das SimHub-Plugin selbst kompilieren? Alle Infos zu Dev-Setup, Architektur, Projektstruktur und Release-Kanälen findest du in **[CONTRIBUTING.md](CONTRIBUTING.md)** sowie die Versionshistorie in **[CHANGELOG.md](CHANGELOG.md)**.

---

## 🔒 Datenschutz, Sicherheit & Rechtliche Hinweise

- **Lokale Datenhaltung:** Telemetrie-Traces, SQLite-Datenbanken und Einstellungen bleiben ausschließlich lokal auf deinem Gerät/Server.
- **Optionale KI-Nutzung:** Runden-Zusammenfassungen werden nur an einen KI-Anbieter gesendet, wenn du einen eigenen API-Key hinterlegst. Eventuelle API-Kosten entstehen direkt über deinen eigenen Account.
- **Sicherheit im Heimnetz:** Die Anwendung ist für das **lokale Netzwerk (LAN)** ausgelegt. Stelle Port `8000` oder die UDP-Ports **nicht ungeschützt ins Internet** – nutze für Fernzugriff ein VPN (z. B. WireGuard/Tailscale) oder einen HTTPS Reverse Proxy mit aktiviertem Login-Schutz.
- **Optionale Streckendaten:** Offizielle Kurven- & Sektordaten werden bei Bedarf von [Lovely-Sim-Racing/lovely-track-data](https://github.com/Lovely-Sim-Racing/lovely-track-data) (**CC BY-NC-SA 4.0**, nur nicht-kommerzielle Nutzung) geladen und lokal in `data/track_data/` gecacht.
- **Lizenz & Nachweise:** Lizenziert unter der **Apache License 2.0** ([`LICENSE`](./LICENSE), [`NOTICE`](./NOTICE)), bereitgestellt *„AS IS“* ohne Gewährleistung. Alle Drittanbieter-Lizenzen (inkl. MIT für *gt7-datalogger* / *gt7info*) stehen in [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) und [`backend/app/data/ATTRIBUTION.md`](./backend/app/data/ATTRIBUTION.md).
- **Unabhängiges Community-Projekt:** Nicht verbunden mit, unterstützt oder gesponsert von Sony Interactive Entertainment / Polyphony Digital, Kunos Simulazioni, iRacing.com Motorsport Simulations, Studio 397 oder SimHub. Alle Marken sind Eigentum ihrer jeweiligen Inhaber.
