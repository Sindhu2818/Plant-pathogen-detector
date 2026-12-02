"""
Supervised Multi-Condition Trainer (Normal vs. Salt Water vs. Drought vs. Stress)
================================================================================
Drop labeled CSV datasets into folders under `ml/data/labeled/<condition_name>/`:
  - ml/data/labeled/normal/*.csv
  - ml/data/labeled/salt_water/*.csv
  - ml/data/labeled/overwatering/*.csv
  - ml/data/labeled/voc_exposure/*.csv
  - ml/data/labeled/pathogen_stress/*.csv

Then run:
    python ml/ml_pipeline/train_conditions.py

Once trained, `spike_analyzer.py` automatically loads `ml/models/condition_classifier.pkl`
and tags every live spike alert and uploaded dataset spike with the exact learned condition!
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import DATA_DIR, MODEL_DIR, REPORT_DIR
from featurelib import (
    add_relative_time,
    build_features,
    detect_episodes,
    load_raw_csv,
    mask_sensor_faults,
    model_feature_columns,
)

LABELED_DIR = DATA_DIR / "labeled"
CONDITION_MODEL_FILE = MODEL_DIR / "condition_classifier.pkl"
CONDITION_REPORT_JSON = REPORT_DIR / "condition_training_report.json"


def train_condition_classifier() -> dict | None:
    LABELED_DIR.mkdir(parents=True, exist_ok=True)
    class_dirs = [d for d in sorted(LABELED_DIR.iterdir()) if d.is_dir()]

    frames = []
    next_ep = 0
    class_counts: dict[str, int] = {}

    for cdir in class_dirs:
        label = cdir.name.strip().lower()
        csvs = sorted(cdir.glob("*.csv"))
        for p in csvs:
            raw = load_raw_csv(p)
            df, next_ep = detect_episodes(raw, source=f"{label}/{p.name}", start_id=next_ep)
            df = mask_sensor_faults(df, interpolate_glitches=True)
            df = add_relative_time(df)
            df = build_features(df)
            df["__condition_label__"] = label
            frames.append(df)
            class_counts[label] = class_counts.get(label, 0) + len(df)

    if len(class_counts) < 2:
        print(
            f"[Info] Need at least 2 condition folders with CSVs under {LABELED_DIR} "
            f"(found: {list(class_counts.keys())}). Add e.g. normal/ and salt_water/ CSVs first."
        )
        return None

    combined = pd.concat(frames, ignore_index=True)
    labels = combined.pop("__condition_label__")
    feat_cols = model_feature_columns(combined)

    X = combined[feat_cols].replace([np.inf, -np.inf], np.nan)
    X = X.fillna(X.median()).fillna(0.0)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # Chronological 80/20 holdout per class to avoid adjacent-row temporal leakage
    tr_idx: list[int] = []
    val_idx: list[int] = []
    for lbl in sorted(labels.unique()):
        cls_rows = np.flatnonzero((labels == lbl).to_numpy())
        split_at = max(1, int(len(cls_rows) * 0.8))
        tr_idx.extend(cls_rows[:split_at].tolist())
        val_idx.extend(cls_rows[split_at:].tolist())

    X_tr, y_tr = X_scaled[tr_idx], labels.iloc[tr_idx]
    X_val, y_val = X_scaled[val_idx], labels.iloc[val_idx]

    clf = RandomForestClassifier(
        n_estimators=250,
        max_depth=16,
        min_samples_leaf=5,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )
    clf.fit(X_tr, y_tr)

    val_acc = float(clf.score(X_val, y_val))
    top_idx = np.argsort(clf.feature_importances_)[::-1][:15]
    top_features = [
        {"feature": feat_cols[i], "importance": round(float(clf.feature_importances_[i]), 4)}
        for i in top_idx
    ]
    print(f"[OK] Trained multi-condition classifier across {list(clf.classes_)} (chronological holdout accuracy={val_acc:.3f})")
    print(classification_report(y_val, clf.predict(X_val)))

    bundle = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "model": clf,
        "scaler": scaler,
        "feature_cols": feat_cols,
        "classes": list(clf.classes_),
        "val_accuracy": round(val_acc, 4),
        "class_counts": class_counts,
        "top_features": top_features,
    }
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, CONDITION_MODEL_FILE)

    report = {
        "trained_at": bundle["trained_at"],
        "classes": bundle["classes"],
        "val_accuracy": bundle["val_accuracy"],
        "validation_method": "chronological_80_20_per_class",
        "class_counts": class_counts,
        "n_features": len(feat_cols),
        "top_features": top_features,
    }
    with open(CONDITION_REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    return report


if __name__ == "__main__":
    # Create starter folders so user can drop CSVs straight in later
    for folder in ("normal", "salt_water", "drought", "pathogen_stress"):
        (LABELED_DIR / folder).mkdir(parents=True, exist_ok=True)
    train_condition_classifier()
