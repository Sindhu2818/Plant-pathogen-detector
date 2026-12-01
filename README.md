# 🌱 PlantSense — BME688 + SCD30 Smart Farming & Pathogen Detection Dashboard

An **offline-first, multi-channel ThingSpeak + Machine Learning Smart Farming IoT system** built for early plant pathogen and microclimate anomaly detection.

An **ESP32** node samples a multi-sensor array (**BME688** 10-step temperature-modulated MOX electronic nose, **SCD30** NDIR CO₂/Temp/RH, **DS18B20** root probe, **BH1750** light sensor, **Capacitive Soil Moisture**, and **MQ-2** gas sensor). Live telemetry streams across **multiple 8-field ThingSpeak MQTT channels** while logging offline backups to **LittleFS** CSVs (`session_XXX.csv`).

---

## ✨ Key Capabilities

1. **Multi-Channel ThingSpeak Streaming (`src/services/thingspeak.ts`)**
   - Supports **3–4+ simultaneous ThingSpeak channels** (24–32 fields) to carry all BME688 `R0–R9` heater steps, SCD30 CO₂/Temp/RH, Soil, DS18B20, BH1750, and MQ-2 channels without field-count limits.
   - Automatically merges sequential channel publishes within a configurable `±8s` window into unified chronological readings.
   - Includes an in-app **ThingSpeak Channel Configuration** modal (plus `.env` defaults).

2. **Single-Canvas Multi-Sensor Overlay Chart (`src/components/HistoryChart.tsx`)**
   - **Multi-Select Sensor Dropdown (`SensorMultiSelect.tsx`)** with search, category groups, removable chips, and 1-click presets (*Climate + Soil*, *SCD30 CO₂ + Light*, *BME688 3-Temp Scan*, *All Temperatures*).
   - Plots 1, 2, 3, or more sensors together as color-coded curves on **one shared canvas** with **`Auto-Fit Axes`** (shared Y-axes for identical physical units, independent dynamic Y-axes for mixed units) and **`Normalized (0–100%)`** shape-comparison mode.
   - **Min-max envelope-preserving downsampling** keeps rendering smooth at 60 FPS across 20,000+ rows without clipping transient spikes.

3. **Schema-Flexible, Reboot-Safe CSV & Unified IndexedDB (`plantsense_v2`)**
   - Supports `Elapsed_s` (`session_006.csv` / `session_007.csv`), `Time_ms`, and calendar timestamps, automatically reconstructing monotonic timelines across ESP32 reboots.
   - Metadata-first IndexedDB architecture loads dataset lists instantaneously and streams rows in 750-row chunks.

4. **BME688 E-Nose + SCD30 Isolation Forest ML & Gemini Copilot (`ml/ml_pipeline/`)**
   - **Hardware-Aware Glitch Masking**: Detects and masks BME688 read-fault sentinels (`1421 Ω` bus glitches), `MQ2_Warm == 0` heater warm-up rows, and probe disconnects.
   - **191 Leak-Free Engineered Features**: Log-MOX resistances (`log10 R0..R9`), `100°C / 200°C / 320°C` chemical selectivity ratios, Tetens VPD, SCD30 CO₂-to-light assimilation ratio, and episode-safe `1m / 10m / 1h` rolling z-scores.
   - **Dashboard ML Health Panel & PlantSense AI Drawer**: Real-time `/api/ml/infer` scoring, vectorized `/api/ml/score-batch` dataset sparklines, 1-click baseline CSV ingestion + background retraining, and grounded **Gemini** pathology diagnosis & Q&A.

---

## 🚀 Running Locally

### 1. Start the React Dashboard
```bash
npm install
npm run dev
```
Open `http://localhost:5173`. Out of the box, the bundled `session_006.csv` (`17,764` healthy baseline readings) loads automatically.

### 2. Start the FastAPI ML & Gemini Server
```bash
pip install -r ml/requirements.txt
# Optional: enable live Gemini LLM pathology & chat
# $env:GEMINI_API_KEY="your_gemini_api_key"
cd ml/ml_pipeline
uvicorn server:app --reload --port 8000
```
Vite automatically proxies `/api/*` requests to `http://127.0.0.1:8000`.

### 3. Configure Live Multi-Channel ThingSpeak
Either copy `.env.example` to `.env` and fill in `VITE_THINGSPEAK_CH1_ID` .. `VITE_THINGSPEAK_CH4_ID` (and optional Read API Keys), or click **ThingSpeak** in the dashboard header to map channels and `field1`–`field8` interactively.
