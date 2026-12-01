"""
Phase 4: Gemini AI Diagnosis & Chatbot Integration (BME688 + SCD30)
===================================================================
Connects the Isolation Forest anomaly detector to Google Gemini for
plant pathology interpretation and interactive dashboard Q&A.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import AI_PROVIDER, GEMINI_API_KEY, GEMINI_MODEL


def _offline_chat_reply(question: str, extra_context: str = "") -> str:
    q = (question or "").lower()
    if any(w in q for w in ("bme", "r0", "r1", "enose", "resistance", "heater", "voc")):
        return (
            "The BME688 runs a 10-step temperature-modulated MOX scan across 100°C (R1–R3), "
            "200°C (R4–R6), and 320°C (R0, R7–R9). Log-ratios between 100°C and 320°C steps "
            "act as an electronic-nose selectivity fingerprint for plant VOCs while cancelling "
            "humidity/temperature baseline drift. Note: exact ~1,421 Ω readings indicate an I2C/bus "
            "read glitch and are automatically masked by the ML pipeline.\n"
            + (f"\nLive context:\n{extra_context}" if extra_context else "")
        )
    if any(w in q for w in ("scd30", "co2", "photosyn", "vpd")):
        return (
            "SCD30 provides true NDIR optical CO₂ (ppm) plus unheated ambient temperature and "
            "humidity, avoiding the +10°C self-heating bias of BME688's MOX heater plate. Watch "
            "for CO₂ drawdown when BH1750 light rises (healthy photosynthesis) and keep VPD in "
            "the 0.6–1.4 kPa comfort band.\n"
            + (f"\nLive context:\n{extra_context}" if extra_context else "")
        )
    if any(w in q for w in ("score", "anomal", "alert", "health", "soil", "water")):
        return (
            "Isolation Forest scores above 0 match the healthy baseline (session_006.csv); more "
            "negative scores indicate unusual multi-sensor combinations (such as sudden watering "
            "transitions, sustained VOC shifts, or microclimate stress). Single-sample dips are "
            "usually environmental transients — watch for sustained orange/red trends over 5+ minutes.\n"
            + (f"\nLive context:\n{extra_context}" if extra_context else "")
        )
    return (
        "PlantSense Assistant is running in offline-knowledge mode (set `GEMINI_API_KEY` before "
        "starting `uvicorn server:app` to enable live Gemini LLM responses). I can still explain "
        "anomaly scores, BME688 10-step heater profiles, SCD30 CO₂/VPD, and soil transitions.\n"
        + (f"\nLive context:\n{extra_context}" if extra_context else "")
    )


CHAT_SYSTEM_PROMPT = """You are PlantSense Assistant, a concise plant-pathology and agricultural IoT copilot for an ESP32 Smart Farming dashboard.

Hardware & ML stack you monitor:
- SCD30: True NDIR CO2 (ppm), unheated ambient air temperature (°C), and relative humidity (%).
- BME688: Barometric pressure (hPa), die temperature (°C, ~8-12°C warmer than room air due to internal MOX heater), RH (%), and 10-step MOX gas resistance profile: R1-R3 at 100°C (~20-80 MOhm), R4-R6 at 200°C (~1.5-5 MOhm), and R0, R7-R9 at 320°C (~200-550 kOhm).
- DS18B20: Root/soil probe temperature (°C).
- Capacitive Soil Sensor: Calibrated Soil Moisture (%) and raw ADC.
- BH1750: Ambient light intensity (lux).
- MQ-2: Combustible gas / smoke ADC & voltage (with MQ2_Warm heater readiness flag).
- ML Model: Unsupervised 300-tree Isolation Forest trained on healthy baseline episodes using log10 MOX resistances, 100C/200C/320C chemical selectivity ratios, VPD, CO2-light ratio, and 1m/10m/1h rolling z-scores. Positive score = normal; negative = anomalous.
- Known hardware artifact: BME688 R values near 1421 Ohm with Temp > 55°C or Pressure < 880 hPa are I2C read glitches, not plant disease.

Keep answers concise, practical, and grounded in the provided live dashboard numbers. Never invent readings."""


SYSTEM_PROMPT = """You are an expert plant pathologist and agricultural e-nose IoT specialist analyzing multi-sensor telemetry from PlantSense.

SENSORS:
- SCD30: True NDIR CO2 (ppm), ambient temperature (°C), ambient humidity (%)
- BME688: Pressure (hPa), heated die Temp (°C), RH (%), and 10-step MOX gas resistances R0_320C, R1-R3_100C, R4-R6_200C, R7-R9_320C (Ohms)
- DS18B20: Soil/root probe temperature (°C)
- Soil sensor: Calibrated Soil_pct (%)
- BH1750: Light (lux)
- MQ-2: Gas sensor (ADC)

INTERPRETATION GUIDELINES:
- Distinguish genuine physiological/pathogen stress (gradual VOC selectivity shifts across 100C vs 320C MOX steps, root-zone fever, abnormal CO2/VPD, sustained overwatering/root hypoxia) from benign events (fresh watering jump in Soil_pct, room airflow, hand sanitiser spike, or BME688 1421 Ohm I2C read glitches).

Respond ONLY with valid JSON matching this schema:
{
  "severity": "normal|low|medium|high|critical",
  "is_likely_artifact": true,
  "diagnosis": "Concise 1-2 sentence summary",
  "possible_causes": ["cause 1", "cause 2"],
  "recommended_actions": ["action 1", "action 2"],
  "confidence": 0.85,
  "reasoning": "Brief technical explanation citing sensors/features",
  "monitor_sensors": ["sensor 1", "sensor 2"]
}"""


def build_diagnosis_prompt(
    sensor_data: dict,
    anomaly_score: float,
    top_contributing_features: list[str],
    recent_history: str = "",
    bme_reliable: bool = True,
) -> str:
    note = ""
    if not bme_reliable:
        note = "\n[NOTE] Recent BME688 bus read glitches (e.g. ~1421 Ohm sentinel) were detected and masked."

    key_fields = [
        ("SCD30_CO2_ppm", "ppm"),
        ("SCD30_Temp_C", "°C"),
        ("SCD30_Hum_pct", "%"),
        ("Temp_C", "°C (BME die)"),
        ("Hum_pct", "%"),
        ("Pressure_hPa", "hPa"),
        ("DS18B20_C", "°C (Probe)"),
        ("Soil_pct", "%"),
        ("BH1750_Lux", "lux"),
        ("R0_320C", "Ω"),
        ("R1_100C", "Ω"),
        ("R4_200C", "Ω"),
        ("MQ2_Raw_ADC", "ADC"),
    ]
    rows_md = "\n".join(
        f"| {col} | {sensor_data.get(col, 'N/A')} | {unit} |"
        for col, unit in key_fields
        if sensor_data.get(col) is not None
    )

    feats_md = "\n".join(f"  - {f}" for f in top_contributing_features[:10]) or "  - None"

    return f"""## PlantSense Anomaly Report ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
{note}

### Active Sensor Snapshot
| Channel | Value | Unit |
|---|---|---|
{rows_md}

### Isolation Forest Output
- **Anomaly Score**: {anomaly_score:.4f} (healthy baseline > 0.0; more negative = more anomalous)
- **Top Deviating Engineered Features**:
{feats_md}

### Recent Score Trend
{recent_history or 'Single-snapshot evaluation.'}

Return ONLY valid JSON matching the required schema."""


def _heuristic_offline_diagnosis(
    sensor_data: dict,
    anomaly_score: float,
    top_features: list[str],
    bme_reliable: bool,
) -> dict:
    """Deterministic fallback diagnosis when GEMINI_API_KEY is not configured."""
    feats_joined = " ".join(top_features)
    soil = sensor_data.get("Soil_pct")

    if not bme_reliable:
        return {
            "severity": "low",
            "is_likely_artifact": True,
            "diagnosis": "Intermittent BME688 I2C/heater read glitches detected alongside telemetry shift.",
            "possible_causes": [
                "BME688 heater step read-out timing / I2C bus noise (1421 Ω sentinel)",
                "Recent watering or rapid humidity change",
            ],
            "recommended_actions": [
                "Check I2C wiring/pull-ups on GPIO 21/22 if glitches persist",
                "Monitor R0–R9 and Soil_pct stability over the next 10 minutes",
            ],
            "confidence": 0.78,
            "reasoning": f"Score {anomaly_score:.3f}; top deviations: {', '.join(top_features[:4])}.",
            "monitor_sensors": ["R0_320C", "R1_100C", "Pressure_hPa", "Soil_pct"],
        }

    if "Soil_pct" in feats_joined or (isinstance(soil, (int, float)) and soil > 50):
        return {
            "severity": "low" if anomaly_score > -0.12 else "medium",
            "is_likely_artifact": True,
            "diagnosis": "Significant soil moisture regime shift compared to dry baseline (likely watering event).",
            "possible_causes": [
                "Recent irrigation / watering increasing Soil_pct",
                "Root-zone thermal cooling & local humidity shift following watering",
            ],
            "recommended_actions": [
                "Ensure pot drainage is clear to avoid root hypoxia",
                "Add watered healthy captures to the ML baseline if this moisture level is desired",
            ],
            "confidence": 0.82,
            "reasoning": f"Score {anomaly_score:.3f} driven primarily by soil/microclimate shift ({', '.join(top_features[:3])}).",
            "monitor_sensors": ["Soil_pct", "DS18B20_C", "enose_selectivity_100_320"],
        }

    severity = "normal"
    if anomaly_score < -0.13:
        severity = "high"
    elif anomaly_score < -0.06:
        severity = "medium"
    elif anomaly_score < 0:
        severity = "low"

    return {
        "severity": severity,
        "is_likely_artifact": anomaly_score > -0.08,
        "diagnosis": (
            "Telemetry matches healthy baseline."
            if severity == "normal"
            else "Multi-sensor deviation from healthy baseline detected (offline rule evaluation; set GEMINI_API_KEY for full AI pathology)."
        ),
        "possible_causes": [
            "Ambient microclimate or VOC shift across BME688 heater steps",
            "Room airflow, lighting transition, or early plant stress",
        ],
        "recommended_actions": [
            "Inspect top deviating features on the Multi-Sensor Overlay Chart",
            "Set GEMINI_API_KEY on the FastAPI server for deep Gemini pathology reasoning",
        ],
        "confidence": 0.7,
        "reasoning": f"Isolation Forest score {anomaly_score:.4f}; top features: {', '.join(top_features[:4])}.",
        "monitor_sensors": ["Temp_C", "Hum_pct", "R1_100C", "R0_320C", "SCD30_CO2_ppm"],
    }


class PlantDiagnosisAI:
    def __init__(self, provider: str | None = None):
        self.provider = provider or AI_PROVIDER
        self.model = None
        if self.provider == "gemini":
            self._init_gemini()

    def _init_gemini(self) -> None:
        if not GEMINI_API_KEY:
            self.model = None
            return
        try:
            import google.generativeai as genai

            genai.configure(api_key=GEMINI_API_KEY)
            self.model = genai.GenerativeModel(
                GEMINI_MODEL,
                system_instruction=SYSTEM_PROMPT,
            )
        except Exception as exc:
            print(f"[!] Gemini init warning: {exc}")
            self.model = None

    @property
    def gemini_ready(self) -> bool:
        return self.model is not None

    def diagnose(
        self,
        sensor_data: dict,
        anomaly_score: float,
        top_features: list[str],
        recent_history: str = "",
        bme_reliable: bool = True,
    ) -> dict:
        if self.model is None:
            return _heuristic_offline_diagnosis(
                sensor_data, anomaly_score, top_features, bme_reliable
            )

        prompt = build_diagnosis_prompt(
            sensor_data, anomaly_score, top_features, recent_history, bme_reliable
        )
        try:
            response = self.model.generate_content(prompt)
            return self._parse_json(response.text)
        except Exception as exc:
            fallback = _heuristic_offline_diagnosis(
                sensor_data, anomaly_score, top_features, bme_reliable
            )
            fallback["ai_warning"] = str(exc)
            return fallback

    def chat(self, messages: list[dict], extra_context: str = "") -> str:
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))
                break

        if self.model is None:
            return _offline_chat_reply(last_user, extra_context)

        system = CHAT_SYSTEM_PROMPT
        if extra_context:
            system += f"\n\nCurrent live dashboard snapshot:\n{extra_context}"

        convo_lines = []
        for m in messages[-12:]:
            role = m.get("role", "user")
            if role in ("user", "assistant"):
                convo_lines.append(f"{role}: {str(m.get('content', ''))[:3500]}")

        try:
            import google.generativeai as genai

            chat_model = genai.GenerativeModel(GEMINI_MODEL, system_instruction=system)
            resp = chat_model.generate_content("\n\n".join(convo_lines))
            return (resp.text or "").strip()
        except Exception as exc:
            return f"(Gemini API error: {exc})\n\n" + _offline_chat_reply(last_user, extra_context)

    @staticmethod
    def _parse_json(text: str) -> dict:
        clean = (text or "").strip()
        if clean.startswith("```"):
            lines = clean.splitlines()
            clean = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
        try:
            return json.loads(clean)
        except json.JSONDecodeError:
            return {
                "severity": "low",
                "is_likely_artifact": False,
                "diagnosis": clean[:400],
                "possible_causes": [],
                "recommended_actions": [],
                "confidence": 0.5,
                "reasoning": "Raw non-JSON response returned by LLM.",
                "monitor_sensors": [],
            }
