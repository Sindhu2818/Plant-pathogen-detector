"""
Phase 5: Unified Real-Time & Vectorized Batch Inference (`featurelib.py`)
========================================================================
Uses the exact same `featurelib.py` pipeline as training (zero feature drift),
supports 400-sample sliding windows (covering 1-hour w360 rolling features),
neutral `scaler.mean_` imputation during warm-up, and fast vectorized batch scoring.
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from collections import deque
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (
    ALERT_ORANGE,
    ALERT_RED,
    ALERT_YELLOW,
    FEATURE_COLS_FILE,
    ISOLATION_FOREST_MODEL,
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


class PlantHealthMonitor:
    """Real-time and batch plant health anomaly monitor backed by `featurelib.py`."""

    def __init__(self):
        self.model = joblib.load(ISOLATION_FOREST_MODEL)
        self.scaler = joblib.load(SCALER_FILE)
        self.feature_cols: list[str] = joblib.load(FEATURE_COLS_FILE)
        self.training_stats: dict = joblib.load(TRAINING_STATS_FILE)

        thresholds = self.training_stats.get("alert_thresholds") or {}
        self.yellow_cut = float(thresholds.get("yellow", ALERT_YELLOW))
        self.orange_cut = float(thresholds.get("orange", ALERT_ORANGE))
        self.red_cut = float(thresholds.get("red", ALERT_RED))

        self.scaler_means = np.asarray(self.scaler.mean_, dtype=float)
        self.scaler_stds = np.maximum(np.asarray(self.scaler.scale_, dtype=float), 1e-8)

        # 400 samples > 360 (1h window) so w360 rolling features compute cleanly
        self.buffer: deque[dict] = deque(maxlen=400)
        self.alert_buffer: deque[float] = deque(maxlen=30)
        self._ai = None

    @property
    def ai(self):
        if self._ai is None:
            from ai_integration import PlantDiagnosisAI
            self._ai = PlantDiagnosisAI()
        return self._ai

    def get_alert_level(self, score: float) -> str:
        if score >= self.yellow_cut and score >= 0.0:
            return "normal"
        if score >= self.yellow_cut:
            return "normal"
        if score >= self.orange_cut:
            return "yellow"
        if score >= self.red_cut:
            return "orange"
        if score >= self.red_cut - 0.06:
            return "red"
        return "critical"

    def _prepare_feature_matrix(self, raw_df: pd.DataFrame) -> tuple[np.ndarray, pd.DataFrame]:
        """Run shared preprocessing + feature engineering and align to `self.feature_cols`."""
        df = normalize_columns(raw_df.copy())
        df = ensure_time_ms(df)
        for col in RAW_SENSOR_COLS:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df, _ = detect_episodes(df, source="inference")
        df = mask_sensor_faults(df, interpolate_glitches=True)
        df = add_relative_time(df)
        df = build_features(df)

        # Align columns to exact trained feature order; impute missing/warm-up NaNs with
        # training mean so StandardScaler maps unknown/warming features to neutral z=0.0!
        mat = np.empty((len(df), len(self.feature_cols)), dtype=float)
        for i, col in enumerate(self.feature_cols):
            mean_val = float(self.scaler_means[i])
            if col in df.columns:
                vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float, copy=True)
                mat[:, i] = np.where(np.isfinite(vals), vals, mean_val)
            else:
                mat[:, i] = mean_val

        return mat, df

    def rank_deviating_features(self, feature_row: np.ndarray, top_k: int = 8) -> list[dict]:
        # Clip to +-50 sigma: beyond that the number is meaningless and only
        # reflects a near-zero training std (e.g. very stable indoor pressure).
        z = np.clip((feature_row - self.scaler_means) / self.scaler_stds, -50.0, 50.0)
        z_abs = np.abs(z)
        idx_sorted = np.argsort(z_abs)[::-1][:top_k]
        return [
            {
                "feature": self.feature_cols[idx],
                "z_score": round(float(z[idx]), 2),
                "abs_z": round(float(z_abs[idx]), 2),
                "value": round(float(feature_row[idx]), 4),
            }
            for idx in idx_sorted
        ]

    def process_reading(self, reading: dict, force_diagnose: bool = False) -> dict:
        """Score one live reading using the sliding window buffer."""
        self.buffer.append(dict(reading))

        if len(self.buffer) < 6:
            return {
                "status": "warming_up",
                "buffer_size": len(self.buffer),
                "min_required": 6,
                "message": f"Warming up rolling window ({len(self.buffer)}/6 samples)…",
            }

        raw_df = pd.DataFrame(list(self.buffer))
        mat, engineered_df = self._prepare_feature_matrix(raw_df)

        latest_vec = mat[-1:]
        X_scaled = self.scaler.transform(latest_vec)

        score = float(self.model.decision_function(X_scaled)[0])
        pred = int(self.model.predict(X_scaled)[0])
        level = self.get_alert_level(score)

        self.alert_buffer.append(score)
        top_devs = self.rank_deviating_features(latest_vec[0], top_k=8)

        latest_clean = engineered_df.iloc[-1]
        bme_reliable = bool(latest_clean.get("BME688_reliable", 1) == 1)

        should_ai, trigger_reason = self._should_call_ai(score, force=force_diagnose)

        canonical_snapshot = {
            col: (None if pd.isna(latest_clean.get(col)) else float(latest_clean.get(col)))
            for col in RAW_SENSOR_COLS
            if col in latest_clean.index and pd.notna(latest_clean.get(col))
        }

        result = {
            "status": "ok",
            "timestamp": datetime.now().isoformat(),
            "buffer_size": len(self.buffer),
            "anomaly_score": round(score, 4),
            "is_anomaly": pred == -1 or level in ("yellow", "orange", "red", "critical"),
            "alert_level": level,
            "bme688_reliable": bme_reliable,
            "top_features": top_devs,
            "sensor_summary": canonical_snapshot,
            "ai_triggered": should_ai,
            "ai_trigger_reason": trigger_reason,
        }

        if should_ai:
            top_strings = [
                f"{d['feature']} ({d['z_score']:+.1f}σ)" for d in top_devs
            ]
            recent = list(self.alert_buffer)
            trend_txt = (
                f"Window of {len(recent)} scores: min={min(recent):.3f}, "
                f"latest={recent[-1]:.3f}, mean={float(np.mean(recent)):.3f}"
            )
            result["ai_diagnosis"] = self.ai.diagnose(
                sensor_data=canonical_snapshot,
                anomaly_score=score,
                top_features=top_strings,
                recent_history=trend_txt,
                bme_reliable=bme_reliable,
            )

        return result

    def score_batch_rows(self, rows: list[dict], include_diagnosis: bool = True) -> dict:
        """Vectorized scoring of an entire dataset / session in a single pass."""
        if not rows:
            return {"status": "empty", "count": 0}

        raw_df = pd.DataFrame(rows)
        if len(raw_df) > 5000:
            # Evenly stride very large historical uploads while keeping temporal structure
            step = max(1, len(raw_df) // 4000)
            raw_df = raw_df.iloc[::step].reset_index(drop=True)

        mat, engineered_df = self._prepare_feature_matrix(raw_df)
        X_scaled = self.scaler.transform(mat)
        scores = self.model.decision_function(X_scaled)
        preds = self.model.predict(X_scaled)

        levels = [self.get_alert_level(float(s)) for s in scores]
        level_counts: dict[str, int] = {}
        for lvl in levels:
            level_counts[lvl] = level_counts.get(lvl, 0) + 1

        worst_idx = int(np.argmin(scores))
        latest_idx = len(scores) - 1

        worst_devs = self.rank_deviating_features(mat[worst_idx], top_k=8)
        latest_devs = self.rank_deviating_features(mat[latest_idx], top_k=8)

        bme_clean_pct = (
            round(100.0 * float(engineered_df["BME688_reliable"].mean()), 1)
            if "BME688_reliable" in engineered_df.columns
            else 100.0
        )

        # Downsample timeline to <= 250 points for lightweight UI sparkline/charting
        tl_step = max(1, len(scores) // 250)
        timeline = [
            {
                "index": int(i),
                "time_ms": float(engineered_df["Time_ms"].iloc[i]),
                "score": round(float(scores[i]), 4),
                "level": levels[i],
            }
            for i in range(0, len(scores), tl_step)
        ]

        out = {
            "status": "ok",
            "rows_scored": int(len(scores)),
            "score_mean": round(float(np.mean(scores)), 4),
            "score_min": round(float(np.min(scores)), 4),
            "score_max": round(float(np.max(scores)), 4),
            "latest_score": round(float(scores[latest_idx]), 4),
            "latest_level": levels[latest_idx],
            "anomaly_count": int(np.sum(preds == -1)),
            "anomaly_pct": round(100.0 * float(np.mean(preds == -1)), 2),
            "level_counts": level_counts,
            "bme688_clean_pct": bme_clean_pct,
            "top_features_latest": latest_devs,
            "top_features_worst": worst_devs,
            "timeline": timeline,
        }

        if include_diagnosis:
            target_idx = worst_idx if scores[worst_idx] < self.yellow_cut else latest_idx
            snap_row = engineered_df.iloc[target_idx]
            snap_dict = {
                col: float(snap_row[col])
                for col in RAW_SENSOR_COLS
                if col in snap_row.index and pd.notna(snap_row[col])
            }
            devs = worst_devs if target_idx == worst_idx else latest_devs
            out["ai_diagnosis"] = self.ai.diagnose(
                sensor_data=snap_dict,
                anomaly_score=float(scores[target_idx]),
                top_features=[f"{d['feature']} ({d['z_score']:+.1f}σ)" for d in devs],
                recent_history=(
                    f"Batch of {len(scores)} rows: mean={np.mean(scores):.3f}, "
                    f"min={np.min(scores):.3f}, anomalies={int(np.sum(preds == -1))} "
                    f"({100.0 * float(np.mean(preds == -1)):.1f}%), BME688 clean={bme_clean_pct}%."
                ),
                bme_reliable=(bme_clean_pct >= 90.0),
            )

        return out

    def _should_call_ai(self, score: float, force: bool = False) -> tuple[bool, str]:
        if force:
            return True, "manual_request"
        if score < self.red_cut:
            return True, "critical_anomaly"
        if score < self.orange_cut:
            recent = list(self.alert_buffer)
            if len(recent) >= 15 and sum(1 for s in recent[-15:] if s < self.orange_cut) >= 12:
                return True, "sustained_orange_anomaly"
        return False, "below_threshold"


def run_batch_mode(csv_path: str) -> dict:
    print(f"\n[Batch Inference] Scoring {csv_path}")
    monitor = PlantHealthMonitor()
    df = pd.read_csv(csv_path)
    summary = monitor.score_batch_rows(df.to_dict(orient="records"), include_diagnosis=True)
    print(json.dumps({k: v for k, v in summary.items() if k != "timeline"}, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PlantSense Inference")
    parser.add_argument("--batch", type=str, required=True, help="CSV file to score")
    args = parser.parse_args()
    run_batch_mode(args.batch)
