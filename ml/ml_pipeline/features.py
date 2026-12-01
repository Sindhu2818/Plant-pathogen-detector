"""
Phase 2: Feature Engineering (BME688 E-Nose + SCD30 + Microclimate)
===================================================================
Applies `featurelib.build_features` to the cleaned baseline corpus.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import CLEANED_CSV, FEATURES_CSV
from featurelib import build_features, model_feature_columns


def feature_engineering_pipeline() -> tuple[pd.DataFrame, list[str]]:
    print("=" * 62)
    print("  PHASE 2: FEATURE ENGINEERING")
    print("=" * 62)

    if not CLEANED_CSV.exists():
        from preprocess import preprocess_pipeline
        preprocess_pipeline()

    df = pd.read_csv(CLEANED_CSV)
    print(f"  Loaded {len(df):,} cleaned rows across {df['episode_id'].nunique()} episodes")

    df = build_features(df)
    feature_cols = model_feature_columns(df)

    df.to_csv(FEATURES_CSV, index=False)
    print(f"  Selected {len(feature_cols)} leak-free numeric features")
    print(f"  Saved {FEATURES_CSV.name}: {df.shape[0]:,} rows x {df.shape[1]} columns")
    return df, feature_cols


if __name__ == "__main__":
    feature_engineering_pipeline()
