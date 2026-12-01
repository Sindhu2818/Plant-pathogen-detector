"""
Phase 3: Model Training — Unsupervised Isolation Forest (BME688 + SCD30)
========================================================================
Trains Isolation Forest (and optional Autoencoder) on leak-free features
produced by `featurelib.py` and saves calibrated quantile thresholds.
"""
from __future__ import annotations

import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (
    FEATURE_COLS_FILE,
    FEATURES_CSV,
    IF_CONTAMINATION,
    IF_MAX_FEATURES,
    IF_N_ESTIMATORS,
    IF_RANDOM_STATE,
    ISOLATION_FOREST_MODEL,
    MODEL_DIR,
    REPORT_DIR,
    SCALER_FILE,
    TRAINING_REPORT_JSON,
    TRAINING_STATS_FILE,
)
from featurelib import model_feature_columns


def train_pipeline():
    print("=" * 62)
    print("  PHASE 3: MODEL TRAINING (ISOLATION FOREST)")
    print("=" * 62)

    if not FEATURES_CSV.exists():
        from features import feature_engineering_pipeline
        df, feature_cols = feature_engineering_pipeline()
    else:
        df = pd.read_csv(FEATURES_CSV)
        feature_cols = model_feature_columns(df)

    print(f"  Candidate features: {len(feature_cols)}")

    X = df[feature_cols].replace([np.inf, -np.inf], np.nan)

    # Drop early episode warm-up rows where 1h/10m deltas are still NaN,
    # then fill any isolated remaining NaN with column median
    row_nan_frac = X.isna().mean(axis=1)
    X = X.loc[row_nan_frac <= 0.15].copy()
    medians = X.median()
    X = X.fillna(medians).fillna(0.0)

    print(f"  Clean training samples: {len(X):,} x {len(feature_cols)} features")

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = IsolationForest(
        n_estimators=IF_N_ESTIMATORS,
        contamination=IF_CONTAMINATION,
        max_features=IF_MAX_FEATURES,
        random_state=IF_RANDOM_STATE,
        n_jobs=-1,
    )
    model.fit(X_scaled)

    scores = model.decision_function(X_scaled)
    preds = model.predict(X_scaled)
    n_anomalies = int((preds == -1).sum())

    # Compute top feature importances across isolation trees
    importances = np.zeros(len(feature_cols))
    tree_count = 0
    for tree in getattr(model, "estimators_", []):
        fi = getattr(tree, "feature_importances_", None)
        if fi is not None and fi.shape[0] == len(feature_cols):
            importances += fi
            tree_count += 1
    if tree_count > 0:
        importances /= tree_count

    top_idx = np.argsort(importances)[::-1][:12]
    top_features = [
        {"feature": feature_cols[i], "importance": round(float(importances[i]), 4)}
        for i in top_idx
    ]

    p5 = float(np.percentile(scores, 5))
    p2 = float(np.percentile(scores, 2))
    p05 = float(np.percentile(scores, 0.5))
    p01 = float(np.percentile(scores, 0.1))

    # Calibrated alert thresholds derived from healthy score distribution
    yellow_cut = round(min(0.0, p2), 4)
    orange_cut = round(min(yellow_cut - 0.03, p05 - 0.02), 4)
    red_cut = round(min(orange_cut - 0.04, p01 - 0.05), 4)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    joblib.dump(model, ISOLATION_FOREST_MODEL)
    joblib.dump(scaler, SCALER_FILE)
    joblib.dump(feature_cols, FEATURE_COLS_FILE)

    training_stats = {
        "n_samples": int(len(X)),
        "n_features": int(len(feature_cols)),
        "feature_cols": feature_cols,
        "if_score_mean": float(scores.mean()),
        "if_score_std": float(scores.std()),
        "if_score_p5": p5,
        "if_score_p1": float(np.percentile(scores, 1)),
        "if_score_min": float(scores.min()),
        "if_anomaly_count": n_anomalies,
        "alert_thresholds": {
            "yellow": yellow_cut,
            "orange": orange_cut,
            "red": red_cut,
        },
        "top_features": top_features,
        "scaler_means": scaler.mean_.tolist(),
        "scaler_stds": scaler.scale_.tolist(),
    }
    joblib.dump(training_stats, TRAINING_STATS_FILE)

    report = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "algorithm": "Isolation Forest (BME688 10-Step E-Nose + SCD30 + Microclimate)",
        "how_it_is_trained": (
            "Healthy baseline sessions (session_006.csv + dashboard CSV imports and saved live "
            "sessions) are split into reboot-safe episodes, scrubbed for BME688 read glitches "
            "(1421 Ohm sentinel) and MQ-2 heater warm-up, transformed into log-MOX resistances, "
            "100C/200C/320C chemical selectivity ratios, VPD, SCD30 CO2-light ratios, and "
            "1m/10m/1h rolling z-scores, then fit with a 300-tree Isolation Forest."
        ),
        "how_it_is_used": (
            "Live ThingSpeak multi-channel readings and imported CSVs pass through the exact "
            "same featurelib.py pipeline, are scaled, and scored. Positive scores match the "
            "healthy baseline; negative scores indicate anomalous VOC or microclimate patterns "
            "and can trigger Gemini pathology diagnosis."
        ),
        "n_samples": int(len(X)),
        "n_features": int(len(feature_cols)),
        "contamination": IF_CONTAMINATION,
        "n_estimators": IF_N_ESTIMATORS,
        "if_score_mean": round(float(scores.mean()), 4),
        "if_score_std": round(float(scores.std()), 4),
        "if_score_p5": round(p5, 4),
        "if_score_p1": round(float(np.percentile(scores, 1)), 4),
        "if_anomaly_count": n_anomalies,
        "alert_thresholds": training_stats["alert_thresholds"],
        "top_features": top_features,
        "autoencoder_trained": False,
    }

    with open(TRAINING_REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"  Score mean: {scores.mean():.4f} +- {scores.std():.4f} | Anomalies: {n_anomalies} ({100*n_anomalies/len(X):.1f}%)")
    print(f"  Alert cuts: yellow={yellow_cut}, orange={orange_cut}, red={red_cut}")
    return model, None, scaler, feature_cols, training_stats


if __name__ == "__main__":
    train_pipeline()
