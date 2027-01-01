# Third-Party Notices & Attributions

This project (`sim-racing-coach`) is licensed under the **Apache License 2.0** (see [`LICENSE`](./LICENSE)).
It uses or optionally loads the following third-party open-source data and libraries.

---

## 1. Bundled Data Files (`backend/app/data/`)

### gt7-datalogger (`gt7_cars.json`, `gt7_track_signatures.json`)
- **Source:** https://github.com/jbhoorasingh/gt7-datalogger
- **License:** MIT License

```text
MIT License

Copyright (c) gt7-datalogger contributors (jbhoorasingh)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### gt7info (GT7 Vehicle Metadata)
- **Source:** https://github.com/ddm999/gt7info
- **License:** MIT No Attribution (MIT-0)

---

## 2. Optional Runtime-Fetched Track Data (Not Bundled)

### Lovely-Sim-Racing / lovely-track-data
- **Source:** https://github.com/Lovely-Sim-Racing/lovely-track-data
- **License:** **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**
  (https://creativecommons.org/licenses/by-nc-sa/4.0/)
- **Attribution:** Official real-world track corner numbers, turn names, straights, and sector splits are provided by **Lovely Sim Racing**.
- **Separation Notice:** No files from `lovely-track-data` are committed to this repository or bundled into published Docker images. They are optionally fetched at runtime by the user's instance and cached locally under `data/track_data/`. Users intending commercial use must disable or replace this external track data source in accordance with CC BY-NC-SA 4.0.

### Piper Voice Models (`rhasspy/piper-voices`)
- **Source:** https://huggingface.co/rhasspy/piper-voices
- **Default Voices & Licenses:**
  - `de_DE-thorsten-medium` — **CC0 (Public Domain)**
  - `de_DE-kerstin-medium` — **CC0 (Public Domain)**
  - `en_US-joe-medium` — **CC0 (Public Domain)**
  - `en_US-kristin-medium` — **Public Domain**
- **Separation Notice:** No voice model files are committed to this repository or baked into published Docker images. They are downloaded at runtime on first startup or voice selection and stored in the user's local `data/models/tts/` volume. If you configure a custom Piper voice ID, please check that voice's individual `MODEL_CARD` license.

---

## 3. SimHub Plugin References (Not Bundled)

The SimHub C# plugin project (`simhub-plugin/SimRacingCoachPlugin.csproj`) links against SimHub assemblies (`SimHub.Plugins.dll`, `GameReaderCommon.dll`, `SimHub.Logging.dll`, `log4net.dll`) from the user's local SimHub installation using `<Private>False</Private>`. No SimHub binaries or game logos are included in this repository or in any release distribution.

---

## 4. Key Open-Source Software Dependencies

### Backend (Python)
- **FastAPI** — MIT License
- **Uvicorn** — BSD-3-Clause License
- **Pydantic / pydantic-settings** — MIT License
- **NumPy** — BSD-3-Clause License
- **SciPy** — BSD-3-Clause License
- **Pandas** — BSD-3-Clause License
- **PyArrow (Apache Arrow)** — Apache License 2.0
- **HTTPX** — BSD-3-Clause License
- **google-genai** — Apache License 2.0
- **python-dotenv** — BSD-3-Clause License
- **pytest** — MIT License
- **piper-tts** (bundles `espeak-ng`) — **GNU General Public License v3.0 or later (GPL-3.0-or-later)** (https://www.gnu.org/licenses/gpl-3.0.html)
- **onnxruntime** — MIT License
- **pathvalidate** — MIT License

> **Combined Distribution Notice (Docker Image / Bundled Runtime):** While the `sim-racing-coach` source code in this repository is licensed under the **Apache License 2.0**, published Docker images and runtime environments that include `piper-tts` / `espeak-ng` are distributed as a combined work under the terms of the **GPL-3.0-or-later** license. Full source code for `sim-racing-coach` is publicly available in this repository; users requiring a strictly Apache-2.0-only runtime may remove `piper-tts` from `backend/requirements.txt` and use an external HTTP TTS server instead.

### Frontend (TypeScript / React)
- **React / React DOM** — MIT License
- **Apache ECharts** — Apache License 2.0
- **Lucide React** — ISC License
- **Tailwind CSS** — MIT License
- **Vite** — MIT License
- **TypeScript** — Apache License 2.0

---

## 5. Trademarks

All product names, simulator titles, circuit names, vehicle brands, and trademarks mentioned in this project (including *Gran Turismo 7*, *PlayStation*, *Assetto Corsa Competizione*, *iRacing*, *Le Mans Ultimate*, *SimHub*, and *Google Gemini*) are the property of their respective owners and are used solely to describe compatibility.
