---
description: Verbindliche Arbeitsweise für Zusammenarbeit, Freigaben, Rückmeldungen und Releases
---

# Arbeitsweise & Freigabe-Prozess

Diese Regeln gelten verbindlich für jede Zusammenarbeit in diesem Projekt (lokal und remote):

1. **Erst Vorschlag, dann Umsetzung**
   - Bei jedem neuen Feature, Bugfix, Refactoring oder UI-Umbau wird **zuerst ein kompakter, strukturierter Umsetzungsvorschlag** präsentiert (Ursache/Kontext, geplante Änderungen, betroffene Dateien/Komponenten, eventuelle Optionen).
   - Vor einer Freigabe werden **keine** Projektdateien geändert.

2. **Freigabe abwarten**
   - Erst nach ausdrücklicher Freigabe durch den Nutzer werden Dateien bearbeitet, Builds angestoßen und Tests ausgeführt.

3. **Ehrliche Rückmeldung & Testphase vor Release**
   - Nach Abschluss der Umsetzung erfolgt eine klare Rückmeldung inkl. Testergebnis und Build-Status.
   - Insbesondere wenn etwas nicht wie erwartet funktioniert hat, Kompromisse nötig waren oder noch Nachjustierungen sinnvoll sind, wird dies transparent hervorgehoben, damit der Nutzer in Ruhe prüfen und testen kann.

4. **Versionierung & Git Push nur nach expliziter Freigabe**
   - Es werden **niemals automatisch** Versionsnummern erhöht, Git-Tags erstellt, Commits finalisiert oder nach GitHub gepusht.
   - Versionierung, Commit, Tagging und `git push` erfolgen **erst**, nachdem der Nutzer die Änderungen geprüft und die Freigabe für Release/Push erteilt hat.

5. **Ausnahmen & Kommunikation**
   - Reine Verständnisfragen, Analysen oder reine Lese-Checks benötigen keine Vorab-Freigabe.
   - Wenn der Nutzer ausdrücklich „direkt umsetzen“ oder „direkt pushen“ anweist, darf direkt gehandelt werden.
   - Kommunikation auf **Deutsch**, prägnant und ohne unnötige Umbauten außerhalb des abgesprochenen Scopes.

---

# Verbindliches UI- & Farbsystem (Design-Konzept)

Bei allen künftigen UI-Erweiterungen und Anpassungen im Dashboard gilt diese klare, durchgängige visuelle Hierarchie:

1. **Sofort erkennbar: Button (klickbar) vs. Anzeige (nur lesen)**
   - **Primär-Buttons** (Hauptaktionen wie *Speichern*, *Anmelden*, *Pit Confirm aktiv*, *Jetzt aktualisieren*): Gefüllt in der Theme-Akzentfarbe (`bg-cyan-500 text-carbon-950 font-bold`).
   - **Sekundär-Buttons** (alle normalen Aktionen, Toggles, Menüs, Wechsler wie *Fahrer*, *Menü*, *Wechseln*, *Anhören*): Erhabene, neutrale Button-Optik (`bg-carbon-800 border border-carbon-600 text-slate-100 hover:border-cyan-400/70`).
   - **Reine Anzeigen & Messwerte** (Rundenzeiten, Position, Restzeit, Pit-Limit, KPI-Kacheln, Textboxen): Flach eingelassen (`bg-carbon-950 border border-carbon-800`), **ohne** Button-Optik oder falschen Klick-Look.

2. **Genau EINE Theme-Akzentfarbe (`cyan-*` / `--accent-*`) für Navigation & Auswahl**
   - Aktive Tabs (`Analyse` **und** `Rennen`!), aktive Filter-Pills, aktive Sessions/Runden und Fokus-Rahmen nutzen einheitlich die Theme-Akzentfarbe – keine beliebigen Sonderfarben pro Feature (insbesondere **kein** Sonder-Violett für KI-Elemente oder Import und **kein** Sonder-Amber für den Renn-Tab).

3. **Eindeutige Ampel-Semantik (nur für echten Zustand & Messwert-Wertung)**
   - **Grün (`emerald`):** Funktional i. O., verbunden/bereit (*SimHub bereit + Spiel*), Schalter **EIN**, Zeitgewinn (`-0.24s`), *Box bestätigt*, Gas-Pedal.
   - **Gelb/Amber (`amber`):** Hinweis, Warnung, Referenz (*Referenzrunde / PB-Vergleich*, *Gelbe Flagge*, *Boxenfenster bald*, *Kein Fahrer gewählt*, *Coasting*, *Ausreißer*).
   - **Rot (`rose`):** Fehler, kritisch, Verlust (*SimHub nicht bereit*, fehlender API-Key, *BOX NOW*, Zeitverlust `+0.48s`, *Bremse*, *Dreher/Abflug*, *Löschen*).

4. **Lila (`fuchsia`) exklusiv für Motorsport-Bestzeiten**
   - `fuchsia` wird ausschließlich für absolute Session-Best-Sektoren (**Purple Sectors**) und die theoretische Bestzeit verwendet – für nichts anderes.

---

# Release-Kanäle & Changelog (ab `v1.0.0-alpha`)

1. **Zwei-Spur-Modell (`dev` / `:beta` vs. `main` / `:latest`):**
   - Laufende Entwicklung & Tests erfolgen auf dem **`dev`-Branch** → GitHub Actions baut automatisch `ghcr.io/faade21/sim-racing-coach:beta` (ohne `:latest` anzufassen).
   - **Pre-Release-Tags** (`v1.0.0-alpha.x`, `v1.0.0-beta.x`, `v1.0.0-rc.x`) bauen `:vX.Y.Z-alpha.x` + `:beta` und erstellen ein GitHub Pre-Release inkl. SimHub-Plugin-ZIP.
   - **Stabile Releases** (`v1.0.0`, `v1.0.1`) werden erst nach Abnahme von `dev` nach **`main`** gemerged und getaggt → erst dann wird `:latest` für alle öffentlichen Nutzer aktualisiert.
2. **Englisches Changelog ([CHANGELOG.md](CHANGELOG.md)):**
   - Alle nutzerrelevanten Änderungen werden auf **Englisch** (Format *Keep a Changelog*) unter `## [Unreleased]` gepflegt und bei einem Release unter der jeweiligen Version festgeschrieben (die GitHub Action übernimmt diesen Abschnitt automatisch als Release-Notes).

