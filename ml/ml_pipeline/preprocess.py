"""
Phase 1: Data Preprocessing (BME688 + SCD30 + Soil Multi-Sensor Corpus)
=======================================================================
Loads baseline healthy captures (session_006.csv) plus any dashboard-ingested
files in ml/data/incoming/, splits into reboot-safe episodes, masks hardware
glitches (e.g. BME688 1421 Ohm bus faults & MQ-2 warm-up), and writes reports.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (
    BASELINE_DIR,
    BME_MOX_COLS,
    CLEANED_CSV,
    DATA_DIR,
    DEFAULT_BASELINE_CSV,
    EPISODE_CSV,
    INCOMING_DIR,
    MIN_EPISODE_ROWS,
    PUBLIC_FALLBACK_CSV,
    QUALITY_REPORT_JSON,
    RAW_SENSOR_COLS,
    REPORT_DIR,
)
from featurelib import (
    add_relative_time,
    detect_episodes,
    episode_summary,
    load_raw_csv,
    mask_sensor_faults,
)


def discover_corpus_files() -> list[Path]:
    files: list[Path] = []
    seen_names: set[str] = set()

    if BASELINE_DIR.exists():
        for p in sorted(BASELINE_DIR.glob("*.csv")):
            files.append(p)
            seen_names.add(p.name)

    if not files and PUBLIC_FALLBACK_CSV.exists():
        files.append(PUBLIC_FALLBACK_CSV)
        seen_names.add(PUBLIC_FALLBACK_CSV.name)

    if INCOMING_DIR.exists():
        for p in sorted(INCOMING_DIR.glob("*.csv")):
            if p.name not in seen_names:
                files.append(p)
                seen_names.add(p.name)

    return files


def profile_sensors(df: pd.DataFrame) -> dict:
    out: dict = {"total_rows": int(len(df))}
    for col in RAW_SENSOR_COLS:
        if col not in df.columns or not df[col].notna().any():
            continue
        s = df[col]
        out[col] = {
            "count": int(s.notna().sum()),
            "missing": int(s.isna().sum()),
            "pct_missing": round(100.0 * float(s.isna().mean()), 2),
            "min": round(float(s.min()), 4),
            "p25": round(float(s.quantile(0.25)), 4),
            "median": round(float(s.median()), 4),
            "p75": round(float(s.quantile(0.75)), 4),
            "max": round(float(s.max()), 4),
            "mean": round(float(s.mean()), 4),
            "std": round(float(s.std()), 4),
        }
    return out


def preprocess_pipeline() -> pd.DataFrame:
    print("=" * 62)
    print("  PHASE 1: DATA PREPROCESSING (BME688 + SCD30 PIPELINE)")
    print("=" * 62)

    sources = discover_corpus_files()
    if not sources:
        raise FileNotFoundError(
            f"No baseline CSVs found in {BASELINE_DIR}, {PUBLIC_FALLBACK_CSV}, or {INCOMING_DIR}."
        )

    frames = []
    source_meta = []
    next_id = 0

    for path in sources:
        raw = load_raw_csv(path)
        df, next_id = detect_episodes(raw, source=path.name, start_id=next_id)
        df = mask_sensor_faults(df, interpolate_glitches=True)
        df = add_relative_time(df)

        print(f"  {path.name:<34} {len(df):>6,} rows -> {df['episode_id'].nunique():>2} episodes")
        frames.append(df)
        source_meta.append({"file": path.name, "rows": int(len(df))})

    combined = pd.concat(frames, ignore_index=True)

    incoming_names = {p.name for p in INCOMING_DIR.glob("*.csv")} if INCOMING_DIR.exists() else set()
    sizes = combined.groupby("episode_id")["row_in_source"].transform("size")
    from_incoming = combined["source_file"].isin(incoming_names)
    keep = (sizes >= MIN_EPISODE_ROWS) | (from_incoming & (sizes >= 10))
    combined = combined[keep].reset_index(drop=True)

    ep_df = episode_summary(combined)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    combined.to_csv(CLEANED_CSV, index=False)
    ep_df.to_csv(EPISODE_CSV, index=False)

    total_hours = float(combined.groupby("episode_id")["Time_seconds"].max().sum() / 3600.0)
    bme_clean_pct = (
        round(100.0 * float(combined["BME688_reliable"].mean()), 2)
        if "BME688_reliable" in combined.columns
        else 100.0
    )

    present_mox = [c for c in BME_MOX_COLS if c in combined.columns and combined[c].notna().any()]
    scd30_present = bool(
        "SCD30_CO2_ppm" in combined.columns and combined["SCD30_CO2_ppm"].notna().any()
    )

    report = {
        "sources": source_meta,
        "rows_kept": int(len(combined)),
        "episodes": int(combined["episode_id"].nunique()),
        "total_observed_hours": round(total_hours, 2),
        "bme688_clean_pct": bme_clean_pct,
        "bme688_mox_channels": len(present_mox),
        "scd30_present_in_corpus": scd30_present,
        "sensor_profile": profile_sensors(combined),
    }

    with open(QUALITY_REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n  Saved {CLEANED_CSV.name}: {len(combined):,} rows ({total_hours:.2f} hours, {report['episodes']} episodes)")
    return combined


if __name__ == "__main__":
    preprocess_pipeline()
