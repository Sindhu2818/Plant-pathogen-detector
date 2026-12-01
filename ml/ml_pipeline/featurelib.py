"""
Shared feature engineering for PlantSense (BME688 10-Step E-Nose + SCD30 + Soil)
================================================================================
Imported by `preprocess.py`, `features.py`, `train_anomaly.py`, and `inference.py`
so training and live/batch inference compute the exact same feature vector.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import (
    BME_MOX_COLS,
    BME_PRESSURE_MAX_VALID,
    BME_PRESSURE_MIN_VALID,
    BME_R_GLITCH_OHMS,
    BME_TEMP_MAX_VALID,
    BME_TEMP_MIN_VALID,
    BRIGHT_LUX,
    DARK_LUX,
    DS18B20_DISCONNECT_MAX,
    DS18B20_DISCONNECT_MIN,
    EPISODE_MAX_GAP_MS,
    LAG_STEPS,
    LUX_LOG_EPS,
    RAW_SENSOR_COLS,
    ROLLING_WINDOWS,
)
from ingest import ensure_time_ms, normalize_columns

# Bookkeeping & redundant raw columns excluded from model training
NON_FEATURE_COLS = {
    "Time_ms",
    "Elapsed_s",
    "Time_monotonic_ms",
    "Time_seconds",
    "Time_minutes",
    "Time_hours",
    "episode_id",
    "source_file",
    "row_in_source",
    "BME688_glitch_count",
    "BME688_reliable",
    "SGP30_reliable",
    "MQ2_Warm",
    "MQ2_Volt_V",
    "Soil_Raw_ADC",
    # Raw MOX resistances span 1e5..1e8 Ohms; we model their log10 & selectivity ratios instead
    *BME_MOX_COLS,
    "Date",
    "Time",
    "Timestamp",
}


def load_raw_csv(path) -> pd.DataFrame:
    """Load one ESP32 CSV, normalizing aliases and coercing numeric columns."""
    df = pd.read_csv(path)
    df = normalize_columns(df)
    df = ensure_time_ms(df)

    for col in RAW_SENSOR_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["Time_ms"] = pd.to_numeric(df["Time_ms"], errors="coerce")
    df = df.dropna(subset=["Time_ms"]).reset_index(drop=True)
    return df


def detect_episodes(
    df: pd.DataFrame,
    source: str = "live",
    start_id: int = 0,
    max_gap_ms: int = EPISODE_MAX_GAP_MS,
) -> tuple[pd.DataFrame, int]:
    """Split a capture into contiguous, monotonic episodes on reboots or >2 min gaps."""
    df = df.copy().reset_index(drop=True)
    if len(df) == 0:
        df["episode_id"] = pd.Series(dtype=int)
        df["source_file"] = pd.Series(dtype=str)
        df["row_in_source"] = pd.Series(dtype=int)
        return df, start_id

    t = df["Time_ms"].to_numpy(dtype=float)
    gap = np.diff(t, prepend=np.nan)
    reset = np.zeros(len(t), dtype=bool)
    reset[1:] = (t[1:] < t[:-1]) | (gap[1:] > max_gap_ms)
    reset[0] = True

    local_id = np.cumsum(reset) - 1
    df["episode_id"] = local_id + start_id
    df["source_file"] = source
    df["row_in_source"] = np.arange(len(df))

    n_episodes = int(local_id[-1]) + 1
    return df, start_id + n_episodes


def add_relative_time(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "episode_id" not in df.columns:
        df["episode_id"] = 0
    df["Time_seconds"] = (
        df.groupby("episode_id", sort=False)["Time_ms"].transform(
            lambda s: (s - s.iloc[0]) / 1000.0
        )
    )
    df["Time_minutes"] = df["Time_seconds"] / 60.0
    df["Time_hours"] = df["Time_minutes"] / 60.0
    return df


def mask_sensor_faults(df: pd.DataFrame, interpolate_glitches: bool = True) -> pd.DataFrame:
    """
    Mask hardware glitches measured in session_006 & session_007:
      1. BME688 I2C/heater read faults: R*_... <= 2000 Ohm (e.g. exact 1421 sentinel),
         Temp_C > 55 C, or Pressure_hPa outside [880, 1080] hPa.
      2. MQ-2 heater warm-up: MQ2_Warm == 0 (~first 3 minutes after boot).
      3. DS18B20 disconnect sentinels (-127 C / 85 C).
      4. Legacy SGP30 initialization (TVOC <= 0).
    Short 1-5 sample I2C glitches inside an episode are forward-filled so a single
    dropped heater step does not wipe out a 1-hour rolling window.
    """
    df = df.copy()
    if "episode_id" not in df.columns:
        df["episode_id"] = 0

    glitch_count = pd.Series(0, index=df.index, dtype=int)

    # 1. BME688 MOX channels
    present_mox = [c for c in BME_MOX_COLS if c in df.columns]
    for col in present_mox:
        bad = df[col].notna() & (df[col] <= BME_R_GLITCH_OHMS)
        glitch_count = glitch_count + bad.astype(int)
        df.loc[bad, col] = np.nan

    # BME688 Temp & Pressure corruptions
    if "Temp_C" in df.columns:
        bad_t = df["Temp_C"].notna() & (
            (df["Temp_C"] < BME_TEMP_MIN_VALID) | (df["Temp_C"] > BME_TEMP_MAX_VALID)
        )
        glitch_count = glitch_count + bad_t.astype(int)
        df.loc[bad_t, "Temp_C"] = np.nan

    if "Pressure_hPa" in df.columns:
        bad_p = df["Pressure_hPa"].notna() & (
            (df["Pressure_hPa"] < BME_PRESSURE_MIN_VALID)
            | (df["Pressure_hPa"] > BME_PRESSURE_MAX_VALID)
        )
        glitch_count = glitch_count + bad_p.astype(int)
        df.loc[bad_p, "Pressure_hPa"] = np.nan

    # A BME688 read glitch corrupts the WHOLE forced-mode sample (session_007 shows
    # plausible-looking but wrong Pressure/Hum/Temp alongside 1421 Ohm steps), so
    # if any BME688 channel in a row is flagged, distrust every BME688 channel in it.
    row_bad = glitch_count > 0
    if row_bad.any():
        bme_all = [c for c in [*present_mox, "Temp_C", "Hum_pct", "Pressure_hPa"] if c in df.columns]
        df.loc[row_bad, bme_all] = np.nan

    df["BME688_glitch_count"] = glitch_count
    df["BME688_reliable"] = (glitch_count == 0).astype(int)

    # 2. DS18B20 probe bounds
    if "DS18B20_C" in df.columns:
        bad_ds = df["DS18B20_C"].notna() & (
            (df["DS18B20_C"] < DS18B20_DISCONNECT_MIN)
            | (df["DS18B20_C"] > DS18B20_DISCONNECT_MAX)
        )
        df.loc[bad_ds, "DS18B20_C"] = np.nan

    # 3. MQ-2 warm-up flag
    if "MQ2_Warm" in df.columns and "MQ2_Raw_ADC" in df.columns:
        cold = df["MQ2_Warm"].fillna(1) <= 0
        df.loc[cold, "MQ2_Raw_ADC"] = np.nan

    # 4. Legacy SGP30
    if "SGP30_TVOC_ppb" in df.columns:
        dead_sgp = df["SGP30_TVOC_ppb"].isna() | (df["SGP30_TVOC_ppb"] <= 0)
        df["SGP30_reliable"] = (~dead_sgp).astype(int)
        df.loc[dead_sgp, "SGP30_TVOC_ppb"] = np.nan
        if "SGP30_eCO2_ppm" in df.columns:
            df.loc[dead_sgp, "SGP30_eCO2_ppm"] = np.nan

    # Interpolate brief bus glitches within each episode (up to 8 samples)
    if interpolate_glitches:
        heal_cols = [
            c
            for c in [*present_mox, "Temp_C", "Hum_pct", "Pressure_hPa", "DS18B20_C", "MQ2_Raw_ADC"]
            if c in df.columns
        ]
        for col in heal_cols:
            df[col] = df.groupby("episode_id", sort=False)[col].transform(
                lambda s: s.ffill(limit=8).bfill(limit=3)
            )

    return df


def episode_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for eid, g in df.groupby("episode_id", sort=True):
        dt = g["Time_ms"].diff().dropna()
        rows.append(
            {
                "episode_id": int(eid),
                "source_file": str(g["source_file"].iloc[0]) if "source_file" in g else "live",
                "n_rows": int(len(g)),
                "duration_min": round(float(g["Time_seconds"].iloc[-1]) / 60.0, 1)
                if "Time_seconds" in g and len(g)
                else 0.0,
                "median_dt_s": round(float(dt.median()) / 1000.0, 2) if len(dt) else np.nan,
                "bme688_clean_pct": round(100.0 * float(g["BME688_reliable"].mean()), 1)
                if "BME688_reliable" in g
                else 100.0,
            }
        )
    return pd.DataFrame(rows)


def _roll(df: pd.DataFrame, col: str, window: int, stat: str, min_periods: int) -> pd.Series:
    win = df.groupby("episode_id", sort=False)[col].rolling(window, min_periods=min_periods)
    rolled = getattr(win, stat)()
    return rolled.reset_index(level=0, drop=True).reindex(df.index)


def _group_diff(df: pd.DataFrame, col: str, periods: int) -> pd.Series:
    return df.groupby("episode_id", sort=False)[col].diff(periods)


def _group_lag(df: pd.DataFrame, col: str, periods: int) -> pd.Series:
    return df.groupby("episode_id", sort=False)[col].shift(periods)


def add_enose_and_physics_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute BME688 log-resistances, selectivity ratios, VPD, SCD30 CO2-light & soil ratios."""
    df = df.copy()
    new_cols: dict[str, pd.Series] = {}

    # 1. BME688 10-step MOX log10 resistances + temperature-plateau selectivity ratios
    for col in BME_MOX_COLS:
        if col in df.columns and df[col].notna().any():
            new_cols[f"log_{col}"] = np.log10(df[col].clip(lower=100.0))

    r100_keys = [f"log_{c}" for c in ("R1_100C", "R2_100C", "R3_100C") if f"log_{c}" in new_cols]
    r200_keys = [f"log_{c}" for c in ("R4_200C", "R5_200C", "R6_200C") if f"log_{c}" in new_cols]
    r320_keys = [
        f"log_{c}" for c in ("R0_320C", "R7_320C", "R8_320C", "R9_320C") if f"log_{c}" in new_cols
    ]

    if r100_keys:
        new_cols["enose_log_100C"] = pd.concat([new_cols[k] for k in r100_keys], axis=1).mean(axis=1)
    if r200_keys:
        new_cols["enose_log_200C"] = pd.concat([new_cols[k] for k in r200_keys], axis=1).mean(axis=1)
    if r320_keys:
        new_cols["enose_log_320C"] = pd.concat([new_cols[k] for k in r320_keys], axis=1).mean(axis=1)

    if "enose_log_100C" in new_cols and "enose_log_320C" in new_cols:
        # Chemical selectivity: log10(R_100C / R_320C) cancels baseline drift & isolates VOC reactivity
        new_cols["enose_selectivity_100_320"] = new_cols["enose_log_100C"] - new_cols["enose_log_320C"]
    if "enose_log_200C" in new_cols and "enose_log_320C" in new_cols:
        new_cols["enose_selectivity_200_320"] = new_cols["enose_log_200C"] - new_cols["enose_log_320C"]
    if "log_R9_320C" in new_cols and "log_R0_320C" in new_cols:
        new_cols["enose_recovery_320"] = new_cols["log_R9_320C"] - new_cols["log_R0_320C"]

    # 2. Microclimate & Vapour Pressure Deficit (prefer unheated SCD30 / DHT22 if present)
    t_series = None
    for cand in ("SCD30_Temp_C", "DHT22_Temperature_C", "Temp_C"):
        if cand in df.columns and df[cand].notna().any():
            t_series = df[cand]
            break

    rh_series = None
    for cand in ("SCD30_Hum_pct", "DHT22_Humidity_percent", "Hum_pct"):
        if cand in df.columns and df[cand].notna().any():
            rh_series = df[cand]
            break

    if t_series is not None and rh_series is not None:
        svp = 0.6108 * np.exp(17.27 * t_series / (t_series + 237.3))
        new_cols["VPD_kPa"] = svp * (1.0 - rh_series.clip(0, 100) / 100.0)

    if "Temp_C" in df.columns and "DS18B20_C" in df.columns:
        new_cols["bme_probe_temp_gap"] = df["Temp_C"] - df["DS18B20_C"]

    if "SCD30_Temp_C" in df.columns and "DS18B20_C" in df.columns and df["SCD30_Temp_C"].notna().any():
        new_cols["scd30_probe_temp_gap"] = df["SCD30_Temp_C"] - df["DS18B20_C"]

    # 3. Light & Photosynthesis (SCD30 CO2 vs BH1750 Lux)
    if "BH1750_Lux" in df.columns:
        lux = df["BH1750_Lux"].clip(lower=0.0)
        new_cols["log_lux"] = np.log10(lux + LUX_LOG_EPS)
        new_cols["is_dark"] = (lux < DARK_LUX).astype(int)
        new_cols["is_bright"] = (lux > BRIGHT_LUX).astype(int)

        if "SCD30_CO2_ppm" in df.columns and df["SCD30_CO2_ppm"].notna().any():
            new_cols["co2_per_log_lux"] = df["SCD30_CO2_ppm"] / (new_cols["log_lux"] + 1.0)

    # 4. Soil & MQ-2 ratios
    if "Soil_pct" in df.columns and rh_series is not None:
        new_cols["soil_air_rh_ratio"] = df["Soil_pct"] / rh_series.clip(lower=5.0)

    if "MQ2_Raw_ADC" in df.columns and t_series is not None:
        new_cols["mq2_per_temp"] = df["MQ2_Raw_ADC"] / t_series.clip(lower=5.0)

    if new_cols:
        df = pd.concat([df, pd.DataFrame(new_cols, index=df.index)], axis=1)
    return df


ROLLING_CANDIDATES = [
    "SCD30_CO2_ppm",
    "SCD30_Temp_C",
    "SCD30_Hum_pct",
    "Temp_C",
    "Hum_pct",
    "Pressure_hPa",
    "DS18B20_C",
    "Soil_pct",
    "log_lux",
    "MQ2_Raw_ADC",
    "enose_log_100C",
    "enose_log_200C",
    "enose_log_320C",
    "enose_selectivity_100_320",
    "VPD_kPa",
    # Legacy fallbacks if old dataset is loaded
    "DHT22_Temperature_C",
    "DHT22_Humidity_percent",
    "SGP30_TVOC_ppb",
]

LAG_CANDIDATES = [
    "SCD30_CO2_ppm",
    "Temp_C",
    "Hum_pct",
    "Pressure_hPa",
    "Soil_pct",
    "enose_log_100C",
    "enose_log_320C",
    "MQ2_Raw_ADC",
]


def add_rolling_and_lag_features(df: pd.DataFrame) -> pd.DataFrame:
    if "episode_id" not in df.columns:
        df = df.copy()
        df["episode_id"] = 0

    new_cols: dict[str, pd.Series] = {}

    for col in ROLLING_CANDIDATES:
        if col not in df.columns or not df[col].notna().any():
            continue
        series = df[col]
        for w in ROLLING_WINDOWS:
            prefix = f"{col}_w{w}"
            mean = _roll(df, col, w, "mean", min_periods=2)
            std = _roll(df, col, w, "std", min_periods=3)
            std_floor = std.fillna(0.0).clip(lower=1e-5)

            new_cols[f"{prefix}_mean"] = mean
            new_cols[f"{prefix}_std"] = std
            new_cols[f"{prefix}_delta"] = _group_diff(df, col, w)
            new_cols[f"{prefix}_z"] = ((series - mean) / std_floor).clip(-10.0, 10.0)

    for col in LAG_CANDIDATES:
        if col not in df.columns or not df[col].notna().any():
            continue
        for lag in LAG_STEPS:
            lagged = _group_lag(df, col, lag)
            new_cols[f"{col}_delta_lag{lag}"] = df[col] - lagged

    # Transient spike flags
    for col in ("BH1750_Lux", "Soil_pct", "MQ2_Raw_ADC", "enose_log_320C", "SCD30_CO2_ppm"):
        if col not in df.columns or not df[col].notna().any():
            continue
        med = _roll(df, col, 5, "median", min_periods=1)
        std = _roll(df, col, 60, "std", min_periods=5).fillna(0.0).clip(lower=1e-5)
        new_cols[f"{col}_spike"] = ((df[col] - med).abs() > 3.0 * std).astype(int)

    if not new_cols:
        return df
    return pd.concat([df, pd.DataFrame(new_cols, index=df.index)], axis=1)


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Run the complete shared feature engineering stack."""
    df = add_enose_and_physics_features(df)
    df = add_rolling_and_lag_features(df)
    return df


def model_feature_columns(df: pd.DataFrame, max_nan_ratio: float = 0.30) -> list[str]:
    """Select clean numeric signal features with <30% missing values and zero bookkeeping leakage."""
    cols: list[str] = []
    n_rows = max(1, len(df))
    for c in df.columns:
        if c in NON_FEATURE_COLS:
            continue
        if not pd.api.types.is_numeric_dtype(df[c]):
            continue
        nan_ratio = float(df[c].isna().sum()) / n_rows
        if nan_ratio <= max_nan_ratio and df[c].nunique(dropna=True) > 1:
            cols.append(c)
    return cols
