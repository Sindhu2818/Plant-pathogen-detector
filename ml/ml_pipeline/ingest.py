"""Normalize dashboard CSVs / JSON rows into canonical PlantSense ML columns."""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config import INCOMING_DIR, RAW_SENSOR_COLS

ALIAS_TO_CANONICAL = {
    # Time
    "timems": "Time_ms",
    "millis": "Time_ms",
    "elapsedms": "Time_ms",
    "elapseds": "Elapsed_s",
    "elapsedsec": "Elapsed_s",
    "seconds": "Elapsed_s",
    # SCD30
    "scd30co2": "SCD30_CO2_ppm",
    "scd30co2ppm": "SCD30_CO2_ppm",
    "co2ppm": "SCD30_CO2_ppm",
    "ndirco2ppm": "SCD30_CO2_ppm",
    "scd30temperature": "SCD30_Temp_C",
    "scd30tempc": "SCD30_Temp_C",
    "scd30temp": "SCD30_Temp_C",
    "scd30humidity": "SCD30_Hum_pct",
    "scd30humpct": "SCD30_Hum_pct",
    "scd30rh": "SCD30_Hum_pct",
    # BME688 Env
    "bmetemp": "Temp_C",
    "tempc": "Temp_C",
    "bme688tempc": "Temp_C",
    "bmehumidity": "Hum_pct",
    "humpct": "Hum_pct",
    "bme688humpct": "Hum_pct",
    "pressure": "Pressure_hPa",
    "pressurehpa": "Pressure_hPa",
    "bme688pressurehpa": "Pressure_hPa",
    # BME688 10-step MOX
    "r0320c": "R0_320C",
    "r1100c": "R1_100C",
    "r2100c": "R2_100C",
    "r3100c": "R3_100C",
    "r4200c": "R4_200C",
    "r5200c": "R5_200C",
    "r6200c": "R6_200C",
    "r7320c": "R7_320C",
    "r8320c": "R8_320C",
    "r9320c": "R9_320C",
    # Soil, Probe, Light
    "soilmoisture": "Soil_pct",
    "soilpct": "Soil_pct",
    "soilmoisturepercent": "Soil_pct",
    "soilraw": "Soil_Raw_ADC",
    "soilrawadc": "Soil_Raw_ADC",
    "ds18b20temperature": "DS18B20_C",
    "ds18b20c": "DS18B20_C",
    "ds18b20temperaturec": "DS18B20_C",
    "ambientlight": "BH1750_Lux",
    "bh1750lux": "BH1750_Lux",
    "lux": "BH1750_Lux",
    # MQ-2
    "mq2gas": "MQ2_Raw_ADC",
    "mq2rawadc": "MQ2_Raw_ADC",
    "mq2raw": "MQ2_Raw_ADC",
    "mq2voltage": "MQ2_Volt_V",
    "mq2voltv": "MQ2_Volt_V",
    "mq2adcvoltage": "MQ2_Volt_V",
    "mq2warm": "MQ2_Warm",
    # Legacy DHT22 / SGP30
    "temperature": "DHT22_Temperature_C",
    "dht22temperaturec": "DHT22_Temperature_C",
    "humidity": "DHT22_Humidity_percent",
    "dht22humiditypercent": "DHT22_Humidity_percent",
    "tvoc": "SGP30_TVOC_ppb",
    "sgp30tvocppb": "SGP30_TVOC_ppb",
    "co2": "SGP30_eCO2_ppm",
    "sgp30eco2ppm": "SGP30_eCO2_ppm",
}


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    mapping = {}
    seen_targets = set()
    for col in df.columns:
        clean = col.strip()
        key = _norm_key(clean)
        target = None
        if clean in RAW_SENSOR_COLS or clean in ("Time_ms", "Elapsed_s"):
            target = clean
        elif key in ALIAS_TO_CANONICAL:
            target = ALIAS_TO_CANONICAL[key]
        if target and target not in seen_targets:
            mapping[col] = target
            seen_targets.add(target)
    return df.rename(columns=mapping)


def ensure_time_ms(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "Time_ms" in df.columns and pd.to_numeric(df["Time_ms"], errors="coerce").notna().any():
        df["Time_ms"] = pd.to_numeric(df["Time_ms"], errors="coerce")
        return df

    if "Elapsed_s" in df.columns and pd.to_numeric(df["Elapsed_s"], errors="coerce").notna().any():
        df["Time_ms"] = pd.to_numeric(df["Elapsed_s"], errors="coerce") * 1000.0
        return df

    for candidate in ("timestamp", "Timestamp", "createdAt", "created_at"):
        if candidate in df.columns:
            ts = pd.to_datetime(df[candidate], errors="coerce", utc=True)
            if ts.notna().any():
                origin = ts.dropna().iloc[0]
                df["Time_ms"] = (ts - origin).dt.total_seconds() * 1000.0
                return df

    df["Time_ms"] = (df.index.astype(int) * 10_000).astype(float)
    return df


def finalize_training_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = normalize_columns(df.copy())
    df = ensure_time_ms(df)

    present_sensor_cols = []
    for col in RAW_SENSOR_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
            if df[col].notna().any():
                present_sensor_cols.append(col)

    df["Time_ms"] = pd.to_numeric(df["Time_ms"], errors="coerce")
    df = df.dropna(subset=["Time_ms"]).reset_index(drop=True)
    return df[["Time_ms", *present_sensor_cols]]


def dataframe_from_csv_bytes(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw))
    return finalize_training_frame(df)


def dataframe_from_rows(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    return finalize_training_frame(df)


def save_incoming(df: pd.DataFrame, source_name: str) -> Path:
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", source_name)[:80] or "dataset"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = INCOMING_DIR / f"{stamp}_{safe}.csv"
    df.to_csv(path, index=False)
    return path
