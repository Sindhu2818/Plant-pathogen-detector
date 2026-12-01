"""
Configuration for the PlantSense Smart Farming ML Pipeline (BME688 + SCD30)
===========================================================================
Centralized paths, sensor column definitions, hardware glitch bounds,
rolling feature windows, Isolation Forest hyperparameters, and Gemini settings.
"""
import os
from pathlib import Path

# ─── Paths ───────────────────────────────────────────────────────
ML_DIR = Path(__file__).resolve().parent
BASE_DIR = ML_DIR.parent
REPO_ROOT = BASE_DIR.parent

BASELINE_DIR = BASE_DIR / "data" / "baseline"
PUBLIC_DIR = REPO_ROOT / "public"
MODEL_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data"
REPORT_DIR = BASE_DIR / "reports"
INCOMING_DIR = DATA_DIR / "incoming"

# Baseline healthy captures (BME688 + Soil + DS18B20 + BH1750 + MQ-2, plus future SCD30 sessions)
DEFAULT_BASELINE_CSV = BASELINE_DIR / "session_006.csv"
PUBLIC_FALLBACK_CSV = PUBLIC_DIR / "session_006.csv"

CLEANED_CSV = DATA_DIR / "cleaned_healthy_baseline.csv"
EPISODE_CSV = DATA_DIR / "episodes.csv"
FEATURES_CSV = DATA_DIR / "featured_healthy_baseline.csv"
QUALITY_REPORT_JSON = REPORT_DIR / "data_quality_report.json"
TRAINING_REPORT_JSON = REPORT_DIR / "training_report.json"

ISOLATION_FOREST_MODEL = MODEL_DIR / "isolation_forest.pkl"
SCALER_FILE = MODEL_DIR / "scaler.pkl"
FEATURE_COLS_FILE = MODEL_DIR / "feature_columns.pkl"
TRAINING_STATS_FILE = MODEL_DIR / "training_stats.pkl"
AUTOENCODER_MODEL = MODEL_DIR / "autoencoder.keras"

# ─── Sensor Columns (BME688 + SCD30 + Soil + DS18B20 + BH1750 + MQ-2) ───
BME_MOX_COLS = [
    "R0_320C",
    "R1_100C",
    "R2_100C",
    "R3_100C",
    "R4_200C",
    "R5_200C",
    "R6_200C",
    "R7_320C",
    "R8_320C",
    "R9_320C",
]

BME_ENV_COLS = ["Temp_C", "Hum_pct", "Pressure_hPa"]
SCD30_COLS = ["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct"]
SOIL_LIGHT_COLS = ["Soil_pct", "Soil_Raw_ADC", "DS18B20_C", "BH1750_Lux"]
MQ2_COLS = ["MQ2_Raw_ADC", "MQ2_Volt_V", "MQ2_Warm"]
LEGACY_COLS = [
    "DHT22_Temperature_C",
    "DHT22_Humidity_percent",
    "SGP30_TVOC_ppb",
    "SGP30_eCO2_ppm",
]

RAW_SENSOR_COLS = [
    *SCD30_COLS,
    *BME_ENV_COLS,
    *BME_MOX_COLS,
    *SOIL_LIGHT_COLS,
    *MQ2_COLS,
    *LEGACY_COLS,
]

# ─── Hardware Fault / Warm-Up Bounds (Measured on session_006 & session_007) ───
# In session_007.csv, BME688 I2C/heater read glitches output exact 1421 Ohm
# alongside corrupted Temp_C (>55 C) or Pressure_hPa (<880 hPa).
BME_R_GLITCH_OHMS = 2000.0
BME_TEMP_MIN_VALID = 0.0
BME_TEMP_MAX_VALID = 55.0
BME_PRESSURE_MIN_VALID = 880.0
BME_PRESSURE_MAX_VALID = 1080.0
DS18B20_DISCONNECT_MIN = -40.0
DS18B20_DISCONNECT_MAX = 80.0

# ─── Episode & Window Configuration (~10.5s sampling interval) ──
EPISODE_MAX_GAP_MS = 120_000   # >2 min gap starts a new episode
MIN_EPISODE_ROWS = 30          # minimum rows for baseline episodes

# 6 / 60 / 360 samples ~= 1 min / 10 min / 1 hour
ROLLING_WINDOWS = [6, 60, 360]
LAG_STEPS = [6, 60]

DARK_LUX = 5.0
BRIGHT_LUX = 1000.0
LUX_LOG_EPS = 1.0

# ─── Model Hyperparameters ──────────────────────────────────────
IF_N_ESTIMATORS = 300
IF_MAX_FEATURES = 0.7
IF_RANDOM_STATE = 42
IF_CONTAMINATION = 0.02

AE_ENCODING_DIM = 16
AE_EPOCHS = 80
AE_BATCH_SIZE = 128
AE_VALIDATION_SPLIT = 0.15
AE_ANOMALY_SIGMA = 3.0

# Fallback alert thresholds on Isolation Forest decision_function score
# (overridden dynamically using p5 / p1 quantiles from training_stats when loaded)
ALERT_YELLOW = -0.01
ALERT_ORANGE = -0.06
ALERT_RED = -0.13

# ─── Gemini AI API Configuration ────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")
AI_PROVIDER = os.environ.get("AI_PROVIDER", "gemini")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")

ESP32_PORT = os.environ.get("ESP32_PORT", "COM16")
ESP32_BAUD = 115200

for _d in (MODEL_DIR, DATA_DIR, REPORT_DIR, INCOMING_DIR, BASELINE_DIR):
    _d.mkdir(parents=True, exist_ok=True)
