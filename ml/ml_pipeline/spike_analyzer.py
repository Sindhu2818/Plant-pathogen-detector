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


CONDITION_META: dict[str, dict[str, str]] = {
    "healthy_normal": {
        "label": "Healthy Normal Baseline",
        "severity": "healthy",
        "summary": "Balanced diurnal CO₂ drawdown, stable microclimate VPD, and nominal high BME688 MOX gas resistance.",
    },
    "salt_water_dosing": {
        "label": "Excess Salt-Water Dosing (Latent Osmotic Phase)",
        "severity": "warning",
        "summary": "Elevated wet/saline root-zone soil moisture (~60–70%) before foliar VOC collapse becomes fully visible.",
    },
    "excess_salt_stress": {
        "label": "Visible Excess-Salt Stress Onset",
        "severity": "critical",
        "summary": "Clear physiological salt stress: sharp BME688 MOX resistance drop (stress VOCs), stomatal closure attenuating daytime CO₂ uptake, and declining canopy RH.",
    },
    "severe_salt_deterioration": {
        "label": "Severe Salt Deterioration & Ionic Toxicity",
        "severity": "critical",
        "summary": "Advanced plant deterioration: severely depressed MOX resistances (intense stress volatiles), collapsed photosynthetic CO₂ drawdown, suppressed transpiration, and canopy warming.",
    },
}


def _compute_vpd_kpa(temp_c: float | None, rh_pct: float | None) -> float | None:
    if temp_c is None or rh_pct is None or not (np.isfinite(temp_c) and np.isfinite(rh_pct)):
        return None
    svp = 0.61078 * float(np.exp((17.27 * temp_c) / (temp_c + 237.3)))
    return round(max(0.0, svp * (1.0 - np.clip(rh_pct, 0.0, 100.0) / 100.0)), 2)


def _row_env_context(row: pd.Series) -> dict[str, Any]:
    """Extract cross-parameter environmental context (Temp, RH, VPD, CO2, Lux, Soil) at a timestamp."""
    def _pick(*cols: str) -> float | None:
        for c in cols:
            if c in row.index and pd.notna(row[c]) and np.isfinite(float(row[c])):
                return float(row[c])
        return None

    t_amb = _pick("SCD30_Temp_C", "DS18B20_C", "DHT22_Temperature_C", "Temp_C")
    rh_amb = _pick("SCD30_Hum_pct", "DHT22_Humidity_percent", "Hum_pct")
    vpd = _compute_vpd_kpa(t_amb, rh_amb)
    co2 = _pick("SCD30_CO2_ppm", "SGP30_eCO2_ppm")
    lux = _pick("BH1750_Lux")
    soil = _pick("Soil_pct")

    notes: list[str] = []
    if t_amb is not None:
        if t_amb > 30.0:
            notes.append(f"High temp ({t_amb:.1f}°C — heat stress risk)")
        elif t_amb < 16.0:
            notes.append(f"Low temp ({t_amb:.1f}°C — cold stress risk)")
        else:
            notes.append(f"Temp normal ({t_amb:.1f}°C)")

    if rh_amb is not None:
        vpd_str = f", VPD {vpd:.2f} kPa" if vpd is not None else ""
        if rh_amb > 78.0 or (vpd is not None and vpd < 0.45):
            notes.append(f"High humidity ({rh_amb:.0f}%{vpd_str} — fungal/condensation risk)")
        elif rh_amb < 38.0 or (vpd is not None and vpd > 1.85):
            notes.append(f"Dry air ({rh_amb:.0f}%{vpd_str} — high transpiration demand)")
        else:
            notes.append(f"RH normal ({rh_amb:.0f}%{vpd_str})")

    if co2 is not None:
        if co2 > 1150:
            notes.append(f"Elevated CO₂ ({co2:.0f} ppm)")
        else:
            notes.append(f"CO₂ {co2:.0f} ppm")

    if lux is not None:
        notes.append("Dark" if lux < 3.0 else f"Lit ({lux:.0f} lux)")

    if soil is not None:
        if soil > 55.0:
            notes.append(f"Wet/saline soil ({soil:.1f}%)")
        elif soil < 11.0:
            notes.append(f"Dry soil ({soil:.1f}%)")
        else:
            notes.append(f"Soil {soil:.1f}%")

    return {
        "temp_c": round(t_amb, 2) if t_amb is not None else None,
        "humidity_pct": round(rh_amb, 1) if rh_amb is not None else None,
        "vpd_kpa": vpd,
        "co2_ppm": round(co2, 0) if co2 is not None else None,
        "lux": round(lux, 1) if lux is not None else None,
        "soil_pct": round(soil, 1) if soil is not None else None,
        "summary": " · ".join(notes),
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

    def _predict_batch_conditions(self, feat_df: pd.DataFrame) -> tuple[list[str], np.ndarray]:
        """Vectorized multi-condition classification across all rows of an uploaded dataset."""
        n = len(feat_df)
        if not self.cond_bundle or n == 0:
            return ["healthy_normal"] * n, np.ones(n, dtype=float)
        try:
            clf = self.cond_bundle["model"]
            c_scaler = self.cond_bundle["scaler"]
            c_cols: list[str] = self.cond_bundle["feature_cols"]
            classes = np.asarray(clf.classes_, dtype=object)
            means = np.asarray(c_scaler.mean_, dtype=float)

            mat = np.empty((n, len(c_cols)), dtype=float)
            for i, c in enumerate(c_cols):
                m_val = float(means[i])
                if c in feat_df.columns:
                    v = pd.to_numeric(feat_df[c], errors="coerce").to_numpy(dtype=float, copy=True)
                    mat[:, i] = np.where(np.isfinite(v), v, m_val)
                else:
                    mat[:, i] = m_val

            probs = clf.predict_proba(c_scaler.transform(mat))
            # Smooth probabilities over short rolling window (~15 samples) to prevent single-row flicker
            prob_df = pd.DataFrame(probs, columns=[str(c) for c in classes])
            win = max(1, min(15, n // 20))
            if win > 1:
                prob_df = prob_df.rolling(win, min_periods=1, center=True).mean()
            smooth_probs = prob_df.to_numpy(dtype=float)
            best_idx = np.argmax(smooth_probs, axis=1)
            pred_labels = [str(classes[j]) for j in best_idx]
            pred_confs = smooth_probs[np.arange(n), best_idx]
            return pred_labels, pred_confs
        except Exception:
            return ["healthy_normal"] * n, np.ones(n, dtype=float)

    def _build_dataset_assessment(
        self,
        clean_df: pd.DataFrame,
        feat_df: pd.DataFrame,
        if_scores: np.ndarray,
        time_ms_arr: np.ndarray,
    ) -> dict[str, Any]:
        """
        Produce a holistic, cross-parameter plant health assessment & problem timeline:
          - Identifies WHAT the problem is and AT WHICH EXACT TIME each stage begins
          - Evaluates Temperature, Humidity/VPD, CO2/Light, Soil Moisture, and E-Nose VOCs together
        """
        n = len(clean_df)
        pred_labels, pred_confs = self._predict_batch_conditions(feat_df)

        # Merge contiguous condition segments and filter tiny transient flickers (< 1.5% of rows unless short dataset)
        min_seg_rows = max(3, int(n * 0.015))
        raw_segs: list[tuple[str, int, int, float]] = []
        cur_lbl = pred_labels[0]
        cur_start = 0
        for i in range(1, n):
            if pred_labels[i] != cur_lbl:
                raw_segs.append((cur_lbl, cur_start, i - 1, float(np.mean(pred_confs[cur_start:i]))))
                cur_lbl = pred_labels[i]
                cur_start = i
        raw_segs.append((cur_lbl, cur_start, n - 1, float(np.mean(pred_confs[cur_start:n]))))

        # Merge tiny flickers into their preceding segment
        merged_segs: list[tuple[str, int, int, float]] = []
        for seg in raw_segs:
            lbl, s_i, e_i, conf = seg
            if merged_segs and (e_i - s_i + 1) < min_seg_rows:
                p_lbl, p_s, _, p_conf = merged_segs[-1]
                merged_segs[-1] = (p_lbl, p_s, e_i, round((p_conf + conf) / 2.0, 3))
            elif merged_segs and merged_segs[-1][0] == lbl:
                p_lbl, p_s, _, p_conf = merged_segs[-1]
                merged_segs[-1] = (p_lbl, p_s, e_i, round((p_conf + conf) / 2.0, 3))
            else:
                merged_segs.append((lbl, s_i, e_i, round(conf, 3)))

        condition_timeline: list[dict[str, Any]] = []
        for idx, (lbl, s_i, e_i, conf) in enumerate(merged_segs):
            meta = CONDITION_META.get(
                lbl,
                {
                    "label": lbl.replace("_", " ").title(),
                    "severity": "warning",
                    "summary": f"Detected {lbl.replace('_', ' ')} signature.",
                },
            )
            sub = clean_df.iloc[s_i : e_i + 1]
            # Quantify key sensor medians during this phase
            metrics_bits: list[str] = []
            if "Soil_pct" in sub.columns and sub["Soil_pct"].notna().any():
                metrics_bits.append(f"Soil {sub['Soil_pct'].median():.1f}%")
            if "R0_320C" in sub.columns and sub["R0_320C"].notna().any():
                metrics_bits.append(f"R0 {_fmt_val('R0_320C', float(sub['R0_320C'].median()))}")
            if "SCD30_CO2_ppm" in sub.columns and sub["SCD30_CO2_ppm"].notna().any():
                co2_amp = float(sub["SCD30_CO2_ppm"].quantile(0.95) - sub["SCD30_CO2_ppm"].quantile(0.05))
                metrics_bits.append(f"CO₂ {sub['SCD30_CO2_ppm'].median():.0f} ppm (range {co2_amp:.0f})")
            t_col = next((c for c in ("SCD30_Temp_C", "DS18B20_C", "Temp_C") if c in sub.columns and sub[c].notna().any()), None)
            rh_col = next((c for c in ("SCD30_Hum_pct", "Hum_pct") if c in sub.columns and sub[c].notna().any()), None)
            if t_col:
                metrics_bits.append(f"Temp {sub[t_col].median():.1f}°C")
            if rh_col:
                metrics_bits.append(f"RH {sub[rh_col].median():.0f}%")

            start_ms = float(time_ms_arr[s_i])
            end_ms = float(time_ms_arr[e_i])
            condition_timeline.append(
                {
                    "id": f"phase_{idx}_{lbl}",
                    "condition": lbl,
                    "label": meta["label"],
                    "severity": meta["severity"],
                    "start_index": s_i,
                    "end_index": e_i,
                    "start_time_ms": start_ms,
                    "end_time_ms": end_ms,
                    "duration_s": max(0, round((end_ms - start_ms) / 1000.0)),
                    "confidence": round(conf, 2),
                    "summary": meta["summary"],
                    "metrics_snapshot": " · ".join(metrics_bits),
                }
            )

        # Cross-parameter Environmental Factor Assessment (Temp, Humidity/VPD, CO2/Light, Soil, E-Nose)
        env_factors: list[dict[str, Any]] = []

        t_col = next((c for c in ("SCD30_Temp_C", "DS18B20_C", "DHT22_Temperature_C", "Temp_C") if c in clean_df.columns and clean_df[c].notna().any()), None)
        rh_col = next((c for c in ("SCD30_Hum_pct", "DHT22_Humidity_percent", "Hum_pct") if c in clean_df.columns and clean_df[c].notna().any()), None)

        if t_col:
            ts = clean_df[t_col].dropna()
            t_min, t_med, t_max = float(ts.min()), float(ts.median()), float(ts.max())
            if t_max > 31.0:
                t_st, t_msg = "warning", f"Peaked at {t_max:.1f}°C — heat stress may compound stomatal closure."
            elif t_min < 15.0:
                t_st, t_msg = "warning", f"Dropped to {t_min:.1f}°C — cold-stress exposure."
            else:
                t_st, t_msg = "normal", f"Stayed in optimal tomato band ({t_min:.1f}–{t_max:.1f}°C, median {t_med:.1f}°C); rules out acute thermal shock."
            env_factors.append({"parameter": "Temperature", "status": t_st, "value_range": f"{t_min:.1f}–{t_max:.1f}°C", "assessment": t_msg})

        if rh_col:
            rhs = clean_df[rh_col].dropna()
            rh_min, rh_med, rh_max = float(rhs.quantile(0.02)), float(rhs.median()), float(rhs.quantile(0.98))
            vpd_med = _compute_vpd_kpa(float(clean_df[t_col].median()) if t_col else 25.0, rh_med)
            if rh_max > 82.0:
                r_st, r_msg = "warning", f"High humidity episodes up to {rh_max:.0f}% (median VPD {vpd_med} kPa) — monitor for fungal risk."
            elif rh_min < 39.0:
                r_st, r_msg = "warning", f"Dropped down to {rh_min:.0f}% RH (median {rh_med:.0f}%, VPD {vpd_med} kPa) — elevated evaporative demand / suppressed canopy transpiration."
            else:
                r_st, r_msg = "normal", f"Healthy moisture band ({rh_min:.0f}–{rh_max:.0f}% RH, median VPD {vpd_med} kPa)."
            env_factors.append({"parameter": "Humidity & VPD", "status": r_st, "value_range": f"{rh_min:.0f}–{rh_max:.0f}% RH", "assessment": r_msg})

        if "SCD30_CO2_ppm" in clean_df.columns and clean_df["SCD30_CO2_ppm"].notna().any():
            co2s = clean_df["SCD30_CO2_ppm"].dropna()
            c_min, c_med, c_max = float(co2s.min()), float(co2s.median()), float(co2s.max())
            # Compare early vs late daytime CO2 trough if dataset spans > 2 days
            span_days = float((time_ms_arr[-1] - time_ms_arr[0]) / 86_400_000.0) if n > 1 else 0.0
            if span_days >= 2.5 and "BH1750_Lux" in clean_df.columns:
                lit_mask = clean_df["BH1750_Lux"] >= 10.0
                early_lit = clean_df.loc[lit_mask & (clean_df.index < n // 3), "SCD30_CO2_ppm"].dropna()
                late_lit = clean_df.loc[lit_mask & (clean_df.index >= (2 * n) // 3), "SCD30_CO2_ppm"].dropna()
                if len(early_lit) > 10 and len(late_lit) > 10 and (float(late_lit.quantile(0.15)) - float(early_lit.quantile(0.15))) > 85.0:
                    c_st = "critical"
                    c_msg = (
                        f"Daytime CO₂ drawdown weakened markedly (lit floor rose from {early_lit.quantile(0.15):.0f} to "
                        f"{late_lit.quantile(0.15):.0f} ppm) — strong indicator of stomatal closure / reduced photosynthesis."
                    )
                else:
                    c_st = "normal"
                    c_msg = f"Consistent diurnal photosynthesis & respiration ({c_min:.0f}–{c_max:.0f} ppm, median {c_med:.0f} ppm)."
            elif c_max > 1300:
                c_st, c_msg = "warning", f"CO₂ peaked at {c_max:.0f} ppm — check enclosure ventilation or occupancy."
            else:
                c_st, c_msg = "normal", f"Within normal semi-enclosed range ({c_min:.0f}–{c_max:.0f} ppm)."
            env_factors.append({"parameter": "CO₂ & Light", "status": c_st, "value_range": f"{c_min:.0f}–{c_max:.0f} ppm", "assessment": c_msg})

        if "Soil_pct" in clean_df.columns and clean_df["Soil_pct"].notna().any():
            soils = clean_df["Soil_pct"].dropna()
            s_min, s_med, s_max = float(soils.min()), float(soils.median()), float(soils.max())
            wet_frac = float((soils > 50.0).mean())
            if wet_frac > 0.45:
                s_st = "critical" if s_med > 52.0 else "warning"
                s_msg = f"Prolonged wet/high-conductivity soil ({wet_frac*100:.0f}% of readings >50%, median {s_med:.1f}%) — consistent with excess salt-water or waterlogging."
            elif s_med < 11.0:
                s_st, s_msg = "warning", f"Persistently dry soil (median {s_med:.1f}%) — potential drought stress."
            else:
                s_st, s_msg = "normal", f"Normal irrigation/drying cycle ({s_min:.1f}–{s_max:.1f}%, median {s_med:.1f}%)."
            env_factors.append({"parameter": "Soil Moisture", "status": s_st, "value_range": f"{s_min:.1f}–{s_max:.1f}%", "assessment": s_msg})

        if "R0_320C" in clean_df.columns and clean_df["R0_320C"].notna().any():
            r0 = clean_df["R0_320C"].dropna()
            r_min, r_med, r_max = float(r0.quantile(0.05)), float(r0.median()), float(r0.quantile(0.95))
            if r_min < 80_000.0 and r_max > 180_000.0:
                e_st = "critical"
                e_msg = f"R0 (320°C) collapsed from {_fmt_val('R0_320C', r_max)} down to {_fmt_val('R0_320C', r_min)} — intense stress VOC release."
            elif r_med < 90_000.0:
                e_st = "critical"
                e_msg = f"Sustained low MOX resistance (median {_fmt_val('R0_320C', r_med)}) — elevated plant stress volatiles throughout capture."
            else:
                e_st = "normal"
                e_msg = f"High clean-air baseline resistance (median {_fmt_val('R0_320C', r_med)}) — no sustained VOC stress."
            env_factors.append({"parameter": "BME688 E-Nose VOCs", "status": e_st, "value_range": f"{_fmt_val('R0_320C', r_min)}–{_fmt_val('R0_320C', r_max)}", "assessment": e_msg})

        # Determine overall status, primary diagnosis, and exact problem onset time
        non_healthy_phases = [p for p in condition_timeline if p["condition"] != "healthy_normal"]
        if not non_healthy_phases:
            overall_status = "healthy"
            primary_diagnosis = "Healthy Tomato Baseline — No Systemic Plant Stress Detected"
            onset_time_ms = None
            onset_condition = None
            overall_conf = round(float(np.mean(pred_confs)), 2)
            # Check if environmental factors flagged a non-salt microclimate warning
            warn_factors = [f for f in env_factors if f["status"] in ("warning", "critical")]
            if warn_factors:
                overall_status = "warning"
                primary_diagnosis = f"Microclimate / Sensor Advisory ({', '.join(f['parameter'] for f in warn_factors)})"
        else:
            first_prob = non_healthy_phases[0]
            worst_phase = max(
                non_healthy_phases,
                key=lambda p: (2 if p["severity"] == "critical" else 1, p["duration_s"]),
            )
            overall_status = "critical" if any(p["severity"] == "critical" for p in non_healthy_phases) else "warning"
            onset_time_ms = first_prob["start_time_ms"]
            onset_condition = first_prob["label"]
            overall_conf = worst_phase["confidence"]

            # Highlight visible stress onset specifically if dosing preceded visible deterioration
            vis_phase = next((p for p in non_healthy_phases if p["severity"] == "critical"), first_prob)
            if first_prob["condition"] == "salt_water_dosing" and vis_phase["id"] != first_prob["id"]:
                primary_diagnosis = (
                    f"Progressive Excess-Salt Stress & Plant Deterioration "
                    f"(Salt Dosing detected first, visible stress onset followed by {worst_phase['label']})"
                )
            else:
                primary_diagnosis = f"{worst_phase['label']} Detected"

        return {
            "overall_status": overall_status,
            "primary_diagnosis": primary_diagnosis,
            "confidence": overall_conf,
            "onset_time_ms": onset_time_ms,
            "onset_condition": onset_condition,
            "condition_timeline": condition_timeline,
            "environmental_factors": env_factors,
            "if_anomaly_pct": round(100.0 * float((if_scores < self.orange_cut).mean()), 2),
        }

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
            env_ctx = _row_env_context(clean_df.iloc[worst_i])
            explanation = self._explain_event(
                triggered[:5],
                seg_if_score,
                seg_glitched,
                sup_label,
                sup_conf,
                clean_df.iloc[worst_i],
            )
            # Append cross-parameter context summary to reason so live & uploaded causes always cite Temp/RH/VPD/Light/Soil
            ctx_suffix = f" [Context at spike: {env_ctx['summary']}]" if env_ctx.get("summary") else ""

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
                    "reason": explanation["reason"] + ctx_suffix,
                    "recommended_action": explanation["action"],
                    "environmental_context": env_ctx,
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

        dataset_assessment = self._build_dataset_assessment(clean_df, feat_df, if_scores, time_ms_arr)

        return {
            "status": "ok",
            "total_rows": n,
            "glitch_rows_masked": total_glitch_rows,
            "condition_model_active": bool(self.cond_bundle),
            "condition_classes": list(self.cond_bundle["model"].classes_) if self.cond_bundle else [],
            "dataset_assessment": dataset_assessment,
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
