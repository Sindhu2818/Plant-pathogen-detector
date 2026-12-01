"""
Spike & Event Root-Cause Analyzer for PlantSense (Live + Uploaded Datasets)
==========================================================================
Detects sudden spikes, step shifts, hardware glitches, and multi-sensor ML
anomalies across BME688 (10-step E-Nose + Env), SCD30, Soil, DS18B20, BH1750,
and MQ-2 telemetry, and explains WHY each spike happened using:
  1. Trained Isolation Forest + engineered feature deviations (`featurelib.py`)
  2. Optional Supervised Multi-Condition Classifier (`condition_classifier.pkl`)
     once labeled datasets (e.g. normal, salt_water, drought, pathogen) are trained
  3. Domain-grounded e-nose / microclimate signature attribution
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (
    BME_MOX_COLS,
    BME_PRESSURE_MAX_VALID,
    BME_PRESSURE_MIN_VALID,
    BME_R_GLITCH_OHMS,
    BME_TEMP_MAX_VALID,
    FEATURE_COLS_FILE,
    ISOLATION_FOREST_MODEL,
    MODEL_DIR,
    RAW_SENSOR_COLS,
    SCALER_FILE,
    TRAINING_STATS_FILE,
)
from featurelib import (
    add_relative_time,
    build_features,
    detect_episodes,
    mask_sensor_faults,
)
from ingest import ensure_time_ms, normalize_columns

CONDITION_MODEL_FILE = MODEL_DIR / "condition_classifier.pkl"

# Mapping canonical ML column -> frontend SensorKey & human label/unit
CANONICAL_TO_UI: dict[str, dict[str, str]] = {
    "SCD30_CO2_ppm": {"key": "scd30Co2", "label": "SCD30 CO₂", "unit": "ppm"},
    "SCD30_Temp_C": {"key": "scd30Temperature", "label": "SCD30 Temp", "unit": "°C"},
    "SCD30_Hum_pct": {"key": "scd30Humidity", "label": "SCD30 Humidity", "unit": "%"},
    "Temp_C": {"key": "bmeTemp", "label": "BME688 Temp", "unit": "°C"},
    "Hum_pct": {"key": "bmeHumidity", "label": "BME688 Humidity", "unit": "%"},
    "Pressure_hPa": {"key": "pressure", "label": "Pressure", "unit": "hPa"},
    "Soil_pct": {"key": "soilMoisture", "label": "Soil Moisture", "unit": "%"},
    "DS18B20_C": {"key": "ds18b20Temperature", "label": "Probe Temp", "unit": "°C"},
    "BH1750_Lux": {"key": "ambientLight", "label": "Ambient Light", "unit": "lux"},
    "MQ2_Raw_ADC": {"key": "mq2Gas", "label": "MQ-2 Gas", "unit": "ADC"},
    "R0_320C": {"key": "r0_320c", "label": "BME688 R0 (320°C)", "unit": "Ω"},
    "R1_100C": {"key": "r1_100c", "label": "BME688 R1 (100°C)", "unit": "Ω"},
    "R4_200C": {"key": "r4_200c", "label": "BME688 R4 (200°C)", "unit": "Ω"},
    "R7_320C": {"key": "r7_320c", "label": "BME688 R7 (320°C)", "unit": "Ω"},
    "DHT22_Temperature_C": {"key": "temperature", "label": "DHT22 Temp", "unit": "°C"},
    "DHT22_Humidity_percent": {"key": "humidity", "label": "DHT22 Humidity", "unit": "%"},
    "SGP30_TVOC_ppb": {"key": "tvoc", "label": "SGP30 TVOC", "unit": "ppb"},
}

WATCH_COLS = [
    "SCD30_CO2_ppm",
    "SCD30_Temp_C",
    "SCD30_Hum_pct",
    "Temp_C",
    "Hum_pct",
    "Pressure_hPa",
    "Soil_pct",
    "DS18B20_C",
    "BH1750_Lux",
    "MQ2_Raw_ADC",
    "R0_320C",
    "R1_100C",
    "R4_200C",
    "DHT22_Temperature_C",
    "DHT22_Humidity_percent",
    "SGP30_TVOC_ppb",
]

# Minimum physically meaningful jump per column so flat-line micro-noise never triggers fake spikes
MIN_ABS_DELTA: dict[str, float] = {
    "SCD30_CO2_ppm": 80.0,
    "SCD30_Temp_C": 1.2,
    "SCD30_Hum_pct": 5.0,
    "Temp_C": 1.5,
    "Hum_pct": 4.5,
    "Pressure_hPa": 1.8,
    "Soil_pct": 6.0,
    "DS18B20_C": 0.8,
    "BH1750_Lux": 120.0,
    "MQ2_Raw_ADC": 35.0,
    "R0_320C": 55_000.0,
    "R1_100C": 9_000_000.0,
    "R4_200C": 450_000.0,
    "DHT22_Temperature_C": 1.2,
    "DHT22_Humidity_percent": 5.0,
    "SGP30_TVOC_ppb": 90.0,
}


def _fmt_val(col: str, val: float) -> str:
    meta = CANONICAL_TO_UI.get(col, {"unit": ""})
    unit = meta["unit"]
    if unit == "Ω":
        if abs(val) >= 1_000_000:
            return f"{val / 1_000_000:.2f} MΩ"
        if abs(val) >= 1_000:
            return f"{val / 1_000:.1f} kΩ"
        return f"{val:.0f} Ω"
    if abs(val) >= 100:
        return f"{val:.1f} {unit}".strip()
    return f"{val:.2f} {unit}".strip()


class SpikeAnalyzer:
    """Hybrid unsupervised + supervised spike detector & root-cause explainer."""

    def __init__(self):
        self.if_model = joblib.load(ISOLATION_FOREST_MODEL) if ISOLATION_FOREST_MODEL.exists() else None
        self.scaler = joblib.load(SCALER_FILE) if SCALER_FILE.exists() else None
        self.feature_cols: list[str] = joblib.load(FEATURE_COLS_FILE) if FEATURE_COLS_FILE.exists() else []
        self.stats: dict = joblib.load(TRAINING_STATS_FILE) if TRAINING_STATS_FILE.exists() else {}
        self.cond_bundle: dict | None = (
            joblib.load(CONDITION_MODEL_FILE) if CONDITION_MODEL_FILE.exists() else None
        )

        cuts = self.stats.get("alert_thresholds") or {}
        self.yellow_cut = float(cuts.get("yellow", 0.0))
        self.orange_cut = float(cuts.get("orange", -0.05))
        self.red_cut = float(cuts.get("red", -0.10))

        self.scaler_means = (
            np.asarray(self.scaler.mean_, dtype=float) if self.scaler is not None else np.array([])
        )
        self.scaler_stds = (
            np.maximum(np.asarray(self.scaler.scale_, dtype=float), 1e-8)
            if self.scaler is not None
            else np.array([])
        )

    def reload(self) -> None:
        self.__init__()

    def _predict_supervised_condition(self, feat_df: pd.DataFrame, row_idx: int) -> tuple[str | None, float]:
        """If labeled multi-condition model (normal, salt_water, etc.) is trained, classify the spike."""
        if not self.cond_bundle:
            return None, 0.0
        try:
            clf = self.cond_bundle["model"]
            c_scaler = self.cond_bundle["scaler"]
            c_cols: list[str] = self.cond_bundle["feature_cols"]
            classes: list[str] = list(clf.classes_)

            vec = np.zeros((1, len(c_cols)), dtype=float)
            means = np.asarray(c_scaler.mean_, dtype=float)
            row = feat_df.iloc[row_idx]
            for i, c in enumerate(c_cols):
                val = row.get(c, np.nan)
                vec[0, i] = float(val) if pd.notna(val) and np.isfinite(val) else float(means[i])

            probs = clf.predict_proba(c_scaler.transform(vec))[0]
            best_i = int(np.argmax(probs))
            label = str(classes[best_i])
            conf = float(probs[best_i])
            if label.lower() in ("normal", "healthy", "baseline") and conf < 0.85:
                # Look at top non-normal class if spike was already detected
                non_norm = [
                    (classes[j], float(probs[j]))
                    for j in range(len(classes))
                    if classes[j].lower() not in ("normal", "healthy", "baseline")
                ]
                if non_norm:
                    non_norm.sort(key=lambda x: x[1], reverse=True)
                    if non_norm[0][1] >= 0.30:
                        return non_norm[0][0], round(non_norm[0][1], 2)
            return label, round(conf, 2)
        except Exception:
            return None, 0.0

    def _explain_event(
        self,
        triggered_sensors: list[dict[str, Any]],
        if_score: float,
        glitched: bool,
        supervised_label: str | None,
        supervised_conf: float,
        row_clean: pd.Series,
    ) -> dict[str, Any]:
        """Synthesize ML score + multi-sensor directionality into a clear root-cause explanation."""
        by_col = {s["col"]: s for s in triggered_sensors}

        # 0. Supervised condition match (when user trains normal / salt_water / stress CSVs)
        sup_prefix = ""
        if supervised_label and supervised_label.lower() not in ("normal", "healthy", "baseline"):
            pretty_lbl = supervised_label.replace("_", " ").title()
            sup_prefix = f"[ML Classifier: {pretty_lbl} ({int(supervised_conf * 100)}% match)] "

        # 1. Hardware I2C / heater read-fault artifact
        if glitched and not triggered_sensors:
            return {
                "category": "Sensor / Bus Glitch",
                "severity": "warning",
                "headline": "BME688 I2C / Heater Read-Out Glitch",
                "reason": (
                    sup_prefix
                    + "One or more BME688 heater steps returned the ~1,421 Ω underflow sentinel "
                    "alongside corrupted die temperature/pressure. Masked automatically — hardware bus timing noise, not plant stress."
                ),
                "action": "Check I2C SDA/SCL wiring and pull-up resistors on GPIO 21/22 if frequent.",
            }

        # 2. Soil moisture surge / drop (Irrigation vs Salt-Water / Ionic Conductivity Shift)
        if "Soil_pct" in by_col:
            s_info = by_col["Soil_pct"]
            delta = s_info["peak"] - s_info["baseline"]
            voc_shift = any(c in by_col for c in ("R0_320C", "R1_100C", "R4_200C"))
            probe_delta = (
                by_col["DS18B20_C"]["peak"] - by_col["DS18B20_C"]["baseline"]
                if "DS18B20_C" in by_col
                else 0.0
            )
            if delta > 0:
                if voc_shift and if_score < self.red_cut:
                    return {
                        "category": "Soil + VOC Stress Shift",
                        "severity": "critical",
                        "headline": f"Rapid Soil Surge ({s_info['baseline_fmt']} → {s_info['peak_fmt']}) with E-Nose VOC Shift",
                        "reason": (
                            sup_prefix
                            + f"Soil moisture jumped +{delta:.1f}% while BME688 MOX gas resistances shifted simultaneously "
                            f"(IF score {if_score:+.3f}). Simultaneous dielectric/conductivity jump + plant VOC change can indicate "
                            "saline/ionic water stress or root-zone shock rather than routine watering."
                        ),
                        "action": "Verify irrigation water EC/salinity and monitor leaf turgor & R1/R0 selectivity over the next hour.",
                    }
                return {
                    "category": "Watering / Soil Shift",
                    "severity": "info" if if_score >= self.orange_cut else "warning",
                    "headline": f"Soil Moisture Jump ({s_info['baseline_fmt']} → {s_info['peak_fmt']})",
                    "reason": (
                        sup_prefix
                        + f"Calibrated soil sensor rose +{delta:.1f}% above recent baseline"
                        + (f" with {probe_delta:+.2f}°C root-probe thermal shift" if abs(probe_delta) >= 0.4 else "")
                        + ". Consistent with a watering / irrigation event or dielectric shift in the root zone."
                    ),
                    "action": "Confirm pot drainage so roots do not become hypoxic.",
                }
            else:
                return {
                    "category": "Rapid Soil Dry-Down / Probe Shift",
                    "severity": "warning",
                    "headline": f"Sudden Soil Moisture Drop ({s_info['baseline_fmt']} → {s_info['peak_fmt']})",
                    "reason": (
                        sup_prefix
                        + f"Soil reading dropped {delta:.1f}% abruptly — usually caused by capacitive probe air-gap disturbance or rapid root-zone dry-down."
                    ),
                    "action": "Check that the capacitive soil probe sits firmly in contact with soil.",
                }

        # 3. BME688 E-Nose VOC / Gas Surge (MOX resistance DROP = reducing VOC presence!)
        mox_hits = [by_col[c] for c in ("R0_320C", "R1_100C", "R4_200C") if c in by_col]
        if mox_hits or "SGP30_TVOC_ppb" in by_col or "MQ2_Raw_ADC" in by_col:
            mq_hit = by_col.get("MQ2_Raw_ADC")
            if mq_hit and mq_hit["peak"] > mq_hit["baseline"]:
                return {
                    "category": "Combustible Gas / Smoke Spike",
                    "severity": "critical" if mq_hit["z_score"] > 5 else "warning",
                    "headline": f"MQ-2 Gas Surge ({mq_hit['baseline_fmt']} → {mq_hit['peak_fmt']})",
                    "reason": (
                        sup_prefix
                        + "Sudden increase on MQ-2 alongside MOX response — typically triggered by nearby alcohol/sanitiser vapour, smoke, or volatile chemicals."
                    ),
                    "action": "Check room air for external vapours; transient spikes that clear within 5–10 min are external artifacts.",
                }

            if mox_hits:
                top_mox = max(mox_hits, key=lambda x: abs(x["z_score"]))
                dropped = top_mox["peak"] < top_mox["baseline"]
                return {
                    "category": "BME688 E-Nose VOC Event",
                    "severity": "critical" if if_score < self.red_cut else "warning",
                    "headline": (
                        f"VOC Surge — {top_mox['label']} Dropped ({top_mox['baseline_fmt']} → {top_mox['peak_fmt']})"
                        if dropped
                        else f"E-Nose Baseline Shift — {top_mox['label']} ({top_mox['baseline_fmt']} → {top_mox['peak_fmt']})"
                    ),
                    "reason": (
                        sup_prefix
                        + (
                            "BME688 metal-oxide resistance dropped sharply, indicating increased volatile organic compounds (VOCs) oxidizing on the heated plate. "
                            "Short dips (<10 min) point to room vapours; sustained selectivity drift across 100°C vs 320°C steps points to plant stress volatiles."
                            if dropped
                            else "Rapid upward shift in MOX resistance driven by fresh air ventilation or local humidity drop."
                        )
                    ),
                    "action": "Compare R1 (100°C) vs R0 (320°C) on the chart to see if the VOC shift is sustained.",
                }

        # 4. Light spike / transition
        if "BH1750_Lux" in by_col:
            l_info = by_col["BH1750_Lux"]
            rising = l_info["peak"] > l_info["baseline"]
            return {
                "category": "Lighting Transition",
                "severity": "info",
                "headline": f"Sudden Light {'Spike' if rising else 'Drop'} ({l_info['baseline_fmt']} → {l_info['peak_fmt']})",
                "reason": (
                    sup_prefix
                    + f"Ambient light {'jumped' if rising else 'dropped'} rapidly — caused by grow-light/room-switch toggle or direct sunbeam."
                ),
                "action": "Expect slight leaf temperature and SCD30 CO₂ uptake changes following sharp light steps.",
            }

        # 5. SCD30 CO2 spike
        if "SCD30_CO2_ppm" in by_col:
            c_info = by_col["SCD30_CO2_ppm"]
            rising = c_info["peak"] > c_info["baseline"]
            return {
                "category": "CO₂ / Respiration Spike",
                "severity": "warning" if rising else "info",
                "headline": f"SCD30 CO₂ {'Spike' if rising else 'Drawdown'} ({c_info['baseline_fmt']} → {c_info['peak_fmt']})",
                "reason": (
                    sup_prefix
                    + (
                        "Sharp CO₂ rise — often human breath near the enclosure, poor ventilation, or elevated root/microbial respiration."
                        if rising
                        else "Rapid CO₂ drawdown — fresh air exchange or active photosynthetic assimilation under light."
                    )
                ),
                "action": "Cross-check with BH1750 Light and enclosure airflow.",
            }

        # 6. Temperature / Humidity / VPD microclimate shock
        if any(c in by_col for c in ("Temp_C", "SCD30_Temp_C", "DS18B20_C", "Hum_pct", "SCD30_Hum_pct")):
            top_s = triggered_sensors[0]
            return {
                "category": "Microclimate Spike",
                "severity": "warning" if if_score < self.orange_cut else "info",
                "headline": f"{top_s['label']} Shift ({top_s['baseline_fmt']} → {top_s['peak_fmt']})",
                "reason": (
                    sup_prefix
                    + f"Rapid microclimate deviation on {top_s['label']} (z={top_s['z_score']:+.1f}σ, IF score {if_score:+.3f}), "
                    "shifting Vapour Pressure Deficit (VPD) away from the plant's recent equilibrium."
                ),
                "action": "Check for AC/fan drafts, window openings, or heat sources near the rig.",
            }

        # 7. Multi-sensor Isolation Forest anomaly
        return {
            "category": "Multi-Sensor ML Anomaly",
            "severity": "critical" if if_score < self.red_cut else "warning",
            "headline": f"Combined Multi-Sensor Deviation (IF Score {if_score:+.3f})",
            "reason": (
                sup_prefix
                + "Individual channels stayed near nominal bounds, but their joint correlation pattern "
                f"deviated from the 300-tree Isolation Forest healthy baseline (score {if_score:+.3f})."
            ),
            "action": "Overlay Temperature, Humidity, Soil %, and R0/R1 on the chart to inspect correlated drift.",
        }

    def analyze_dataset(self, rows: list[dict[str, Any]], max_events: int = 40) -> dict[str, Any]:
        """Scan an entire uploaded/stored dataset and explain every spike event."""
        if not rows:
            return {"status": "ok", "total_rows": 0, "events": [], "condition_model_active": bool(self.cond_bundle)}

        raw_df = pd.DataFrame(rows)
        df = normalize_columns(raw_df.copy())
        df = ensure_time_ms(df)
        for col in RAW_SENSOR_COLS:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # Split baseline episodes ONLY on ESP32 reboot rollbacks or >1h offline gaps so
        # brief 2-5 min sampling pauses (as in session_007 or ThingSpeak reconnects) still
        # compare new readings against the causal preceding baseline!
        df, _ = detect_episodes(df, source="dataset", max_gap_ms=3_600_000)

        # Detect raw BME688 read-glitch rows BEFORE interpolation so we can report them cleanly
        raw_glitch = pd.Series(False, index=df.index)
        for col in BME_MOX_COLS:
            if col in df.columns:
                raw_glitch |= df[col].notna() & (df[col] <= BME_R_GLITCH_OHMS)
        if "Temp_C" in df.columns:
            raw_glitch |= df["Temp_C"].notna() & (df["Temp_C"] > BME_TEMP_MAX_VALID)
        if "Pressure_hPa" in df.columns:
            raw_glitch |= df["Pressure_hPa"].notna() & (
                (df["Pressure_hPa"] < BME_PRESSURE_MIN_VALID)
                | (df["Pressure_hPa"] > BME_PRESSURE_MAX_VALID)
            )

        clean_df = mask_sensor_faults(df, interpolate_glitches=True)
        clean_df = add_relative_time(clean_df)
        feat_df = build_features(clean_df)

        # Compute Isolation Forest scores across all rows
        n = len(clean_df)
        if self.if_model is not None and self.scaler is not None and len(self.feature_cols) > 0:
            mat = np.empty((n, len(self.feature_cols)), dtype=float)
            for i, col in enumerate(self.feature_cols):
                m_val = float(self.scaler_means[i])
                if col in feat_df.columns:
                    v = pd.to_numeric(feat_df[col], errors="coerce").to_numpy(dtype=float, copy=True)
                    mat[:, i] = np.where(np.isfinite(v), v, m_val)
                else:
                    mat[:, i] = m_val
            if_scores = self.if_model.decision_function(self.scaler.transform(mat))
        else:
            if_scores = np.full(n, 0.08, dtype=float)

        # Per-sensor rolling median & robust MAD z-score (window=30 samples ~= 5 min)
        present_watch = [
            c for c in WATCH_COLS if c in clean_df.columns and clean_df[c].notna().sum() >= 6
        ]
        baselines: dict[str, np.ndarray] = {}
        z_matrix: dict[str, np.ndarray] = {}
        vals_map: dict[str, np.ndarray] = {}

        for col in present_watch:
            s = clean_df[col]
            # Strictly causal preceding baseline (never .bfill() future jumps into the past!)
            med = clean_df.groupby("episode_id", sort=False)[col].transform(
                lambda x: x.shift(1).rolling(25, min_periods=1).median().ffill()
            )
            med = med.fillna(s)

            mad = (
                (s - med)
                .abs()
                .groupby(clean_df["episode_id"], sort=False)
                .transform(lambda x: x.shift(1).rolling(40, min_periods=3).median().ffill())
                .fillna(0.0)
            )
            global_iqr_std = float((s.quantile(0.75) - s.quantile(0.25)) / 1.349) if len(s) > 10 else 1.0
            # Floor sigma using pre-step noise, avoiding inflation when a dataset has a huge regime step
            robust_sigma = np.maximum(mad.to_numpy(dtype=float) * 1.4826, max(MIN_ABS_DELTA.get(col, 1.0) * 0.22, 1e-4))

            v_arr = s.to_numpy(dtype=float)
            b_arr = med.to_numpy(dtype=float)
            diff = v_arr - b_arr
            min_jump = MIN_ABS_DELTA.get(col, 1.0)

            z = np.where(np.abs(diff) >= min_jump, diff / robust_sigma, 0.0)
            z = np.where(np.isfinite(z), np.clip(z, -99.0, 99.0), 0.0)

            vals_map[col] = v_arr
            baselines[col] = b_arr
            z_matrix[col] = z

        # Flag anomalous / spiking rows
        row_flagged = np.zeros(n, dtype=bool)
        for col in present_watch:
            row_flagged |= np.abs(z_matrix[col]) >= 3.5
        row_flagged |= if_scores < self.orange_cut

        # Group contiguous / nearby flagged rows (merge gap <= 6 samples ~= 1 min) into distinct events
        events: list[dict[str, Any]] = []
        idx_list = np.flatnonzero(row_flagged)

        segments: list[tuple[int, int]] = []
        if len(idx_list) > 0:
            seg_start = int(idx_list[0])
            seg_end = int(idx_list[0])
            for idx in idx_list[1:]:
                idx_i = int(idx)
                if idx_i - seg_end <= 6:
                    seg_end = idx_i
                else:
                    segments.append((seg_start, seg_end))
                    seg_start = idx_i
                    seg_end = idx_i
            segments.append((seg_start, seg_end))

        time_ms_arr = clean_df["Time_ms"].to_numpy(dtype=float)

        for seg_idx, (s_i, e_i) in enumerate(segments):
            # Peak index = worst combined z-score / IF drop in segment
            worst_i = s_i
            worst_mag = -1.0
            for k in range(s_i, e_i + 1):
                max_z = max(( abs(float(z_matrix[c][k])) for c in present_watch ), default=0.0)
                mag = max_z + max(0.0, -float(if_scores[k]) * 30.0)
                if mag > worst_mag:
                    worst_mag = mag
                    worst_i = k

            triggered: list[dict[str, Any]] = []
            for col in present_watch:
                seg_z = z_matrix[col][s_i : e_i + 1]
                local_peak_rel = int(np.argmax(np.abs(seg_z)))
                k_peak = s_i + local_peak_rel
                z_val = float(z_matrix[col][k_peak])
                if abs(z_val) >= 3.2 and np.isfinite(vals_map[col][k_peak]) and np.isfinite(baselines[col][k_peak]):
                    meta = CANONICAL_TO_UI.get(col, {"key": col, "label": col, "unit": ""})
                    pk = float(vals_map[col][k_peak])
                    bl = float(baselines[col][k_peak])
                    triggered.append(
                        {
                            "col": col,
                            "sensorKey": meta["key"],
                            "label": meta["label"],
                            "unit": meta["unit"],
                            "baseline": round(bl, 3),
                            "peak": round(pk, 3),
                            "baseline_fmt": _fmt_val(col, bl),
                            "peak_fmt": _fmt_val(col, pk),
                            "z_score": round(z_val, 1),
                        }
                    )

            triggered.sort(key=lambda x: abs(x["z_score"]), reverse=True)
            seg_glitched = bool(raw_glitch.iloc[s_i : e_i + 1].any())
            seg_if_score = float(np.min(if_scores[s_i : e_i + 1]))

            sup_label, sup_conf = self._predict_supervised_condition(feat_df, worst_i)
            explanation = self._explain_event(
                triggered[:5],
                seg_if_score,
                seg_glitched,
                sup_label,
                sup_conf,
                clean_df.iloc[worst_i],
            )

            start_ms = float(time_ms_arr[s_i])
            peak_ms = float(time_ms_arr[worst_i])
            end_ms = float(time_ms_arr[e_i])

            events.append(
                {
                    "id": f"spk_{seg_idx}_{int(peak_ms)}",
                    "start_index": s_i,
                    "peak_index": worst_i,
                    "end_index": e_i,
                    "start_time_ms": start_ms,
                    "peak_time_ms": peak_ms,
                    "end_time_ms": end_ms,
                    "duration_s": max(0, round((end_ms - start_ms) / 1000.0)),
                    "if_score": round(seg_if_score, 4),
                    "severity": explanation["severity"],
                    "category": explanation["category"],
                    "predicted_condition": sup_label,
                    "condition_confidence": sup_conf,
                    "headline": explanation["headline"],
                    "reason": explanation["reason"],
                    "recommended_action": explanation["action"],
                    "affected_sensors": triggered[:4],
                }
            )

        # Also add a single summarized hardware-glitch notice if raw glitches occurred outside sensor spikes
        total_glitch_rows = int(raw_glitch.sum())
        if total_glitch_rows > 0:
            g_indices = np.flatnonzero(raw_glitch.to_numpy())
            first_g = int(g_indices[0])
            last_g = int(g_indices[-1])
            events.insert(
                0,
                {
                    "id": f"glitch_summary_{first_g}",
                    "start_index": first_g,
                    "peak_index": first_g,
                    "end_index": last_g,
                    "start_time_ms": float(time_ms_arr[first_g]),
                    "peak_time_ms": float(time_ms_arr[first_g]),
                    "end_time_ms": float(time_ms_arr[last_g]),
                    "duration_s": max(0, round((float(time_ms_arr[last_g]) - float(time_ms_arr[first_g])) / 1000.0)),
                    "if_score": round(float(np.min(if_scores)), 4),
                    "severity": "warning",
                    "category": "Hardware Read Artifact",
                    "predicted_condition": "sensor_bus_glitch",
                    "condition_confidence": 0.99,
                    "headline": f"BME688 Read-Out Glitches Masked ({total_glitch_rows} of {n} rows)",
                    "reason": (
                        f"{total_glitch_rows} rows contained the exact 1,421 Ω BME688 heater underflow sentinel "
                        "or out-of-range pressure/die-temp values. Caused by I2C/forced-heater read timing, "
                        "not plant health — automatically masked before scoring physiological spikes."
                    ),
                    "recommended_action": "Ensure BME688 heater profile step duration completes before I2C readout in firmware.",
                    "affected_sensors": [
                        {
                            "col": "R0_320C",
                            "sensorKey": "r0_320c",
                            "label": "BME688 Heater Bus",
                            "unit": "Ω",
                            "baseline": 430000,
                            "peak": 1421,
                            "baseline_fmt": "~430 kΩ",
                            "peak_fmt": "1.4 kΩ (fault)",
                            "z_score": -9.9,
                        }
                    ],
                },
            )

        # Rank most significant events if huge dataset has > max_events
        if len(events) > max_events:
            sev_rank = {"critical": 3, "warning": 2, "info": 1}
            events.sort(key=lambda e: (sev_rank.get(e["severity"], 0), -e["if_score"]), reverse=True)
            events = sorted(events[:max_events], key=lambda e: e["peak_time_ms"])

        return {
            "status": "ok",
            "total_rows": n,
            "glitch_rows_masked": total_glitch_rows,
            "condition_model_active": bool(self.cond_bundle),
            "condition_classes": list(self.cond_bundle["model"].classes_) if self.cond_bundle else [],
            "events": events,
        }

    def check_live_window(self, recent_rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Check the latest live reading against recent window (last 10–120 rows) for immediate spike alerts."""
        if len(recent_rows) < 5:
            return {"status": "warming_up", "has_alert": False}

        res = self.analyze_dataset(recent_rows[-120:], max_events=10)
        events = res.get("events", [])
        n_win = len(recent_rows[-120:])

        # Trigger live alert only if an event touches the newest 2 readings!
        live_events = [
            e
            for e in events
            if e["end_index"] >= n_win - 2 and e["category"] != "Hardware Read Artifact"
        ]
        if not live_events:
            return {"status": "ok", "has_alert": False}

        latest_ev = live_events[-1]
        return {
            "status": "ok",
            "has_alert": True,
            "alert": latest_ev,
        }
