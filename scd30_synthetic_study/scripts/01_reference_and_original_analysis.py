"""
Phase 1–3 Reproducible Analysis & Reference Diagnostic Visualisations
=====================================================================
Strictly read-only on all original files (`sensor_data_nodeA.csv`,
`sensor_data_nodeB.csv`, and `csv data.zip`).

Produces:
  - scd30_synthetic_study/reports/reference_and_original_summary.json
  - scd30_synthetic_study/reports/reference_statistics_table.csv
  - scd30_synthetic_study/reports/original_sessions_inventory.csv
  - scd30_synthetic_study/plots/fig01_reference_timeseries_rolling.png
  - scd30_synthetic_study/plots/fig02_reference_distributions_boxplots.png
  - scd30_synthetic_study/plots/fig03_reference_correlations_and_intervals.png
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = REPO_ROOT / "scd30_synthetic_study"
PLOTS_DIR = STUDY_DIR / "plots"
REPORTS_DIR = STUDY_DIR / "reports"

for _d in (PLOTS_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

sns.set_theme(style="whitegrid", context="paper", font_scale=1.08)


def compute_stats_row(dataset: str, param: str, s: pd.Series) -> dict:
    clean = pd.to_numeric(s, errors="coerce").dropna()
    return {
        "dataset": dataset,
        "parameter": param,
        "count": int(len(clean)),
        "missing": int(len(s) - len(clean)),
        "min": round(float(clean.min()), 4),
        "p25": round(float(clean.quantile(0.25)), 4),
        "median": round(float(clean.median()), 4),
        "mean": round(float(clean.mean()), 4),
        "p75": round(float(clean.quantile(0.75)), 4),
        "p95": round(float(clean.quantile(0.95)), 4),
        "max": round(float(clean.max()), 4),
        "std": round(float(clean.std(ddof=1)), 4),
        "variance": round(float(clean.var(ddof=1)), 4),
        "skewness": round(float(stats.skew(clean)), 4),
        "kurtosis": round(float(stats.kurtosis(clean)), 4),
    }


def load_reference_df(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["_time"], format="ISO8601", utc=True)
    df["ts_ist"] = df["ts"].dt.tz_convert("Asia/Kolkata")
    for col in ("scd30_co2_ppm", "scd30_co2_raw_ppm", "temp_c", "humidity_pct", "lux", "voc_ppb", "soil_moisture_pct"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["dt_s"] = df["ts"].diff().dt.total_seconds()
    return df


def plot_fig01_timeseries(df_a: pd.DataFrame, df_b: pd.DataFrame) -> None:
    fig, axes = plt.subplots(3, 2, figsize=(15, 9.5), sharex="col")
    fig.suptitle(
        "Phase 2F — Reference SCD30 Time Series & 1-Hour Rolling Averages (Individual Nodes)",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    configs = [
        (r"$\mathrm{CO_2}$ Concentration (ppm)", "scd30_co2_ppm", "scd30_co2_raw_ppm", "#2E7D6B"),
        ("SCD30 Temperature (°C)", "temp_c", None, "#C94A4A"),
        ("SCD30 Relative Humidity (%)", "humidity_pct", None, "#2B7BB9"),
    ]

    for col_idx, (label_node, df) in enumerate([("Node A (sensor_data_nodeA.csv)", df_a), ("Node B (sensor_data_nodeB.csv)", df_b)]):
        # Stride every 6th sample (~30s) for crisp plotting while computing rolling on full frame
        df_sorted = df.set_index("ts_ist")
        stride = df.iloc[::6]

        for row_idx, (ylabel, main_col, raw_col, color) in enumerate(configs):
            ax = axes[row_idx, col_idx]
            ax.plot(stride["ts_ist"], stride[main_col], color=color, alpha=0.30, lw=0.7, label="Observed (calibrated)")
            roll = df_sorted[main_col].rolling("1h", min_periods=20).mean()
            ax.plot(roll.index[::6], roll.to_numpy()[::6], color=color, lw=1.8, label="1-hr Rolling Mean")

            if raw_col and col_idx == 0:
                # Show unshifted raw CO2 on Node A to highlight the sub-400 ppm calibration artifact
                roll_raw = df_sorted[raw_col].rolling("1h", min_periods=20).mean()
                ax.plot(roll_raw.index[::6], roll_raw.to_numpy()[::6], color="#D97706", lw=1.4, ls="--", label=r"Raw $\mathrm{CO_2}$ (1-hr Mean)")
                ax.axhline(420, color="#555", ls=":", lw=1.0, label="420 ppm Outdoor Floor")
                ax.set_ylim(-50, 1600)
            elif raw_col and col_idx == 1:
                ax.axhline(420, color="#555", ls=":", lw=1.0, label="420 ppm Outdoor Floor")
                ax.set_ylim(300, 1450)

            if row_idx == 0:
                ax.set_title(label_node, fontweight="bold", fontsize=11)
            if col_idx == 0:
                ax.set_ylabel(ylabel)
            ax.legend(loc="upper right", fontsize=8, frameon=True)
            ax.tick_params(axis="x", rotation=22)

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(PLOTS_DIR / "fig01_reference_timeseries_rolling.png", dpi=180)
    plt.close(fig)


def plot_fig02_distributions(df_a: pd.DataFrame, df_b: pd.DataFrame) -> None:
    fig, axes = plt.subplots(2, 3, figsize=(15, 8.2))
    fig.suptitle(
        "Phase 2F — Reference SCD30 Histograms, KDE Densities & Box Plots",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    # Clip extreme 8,750 ppm breath outliers on KDE plot axis so core distributions are legible
    co2_a_cal = df_a["scd30_co2_ppm"].dropna()
    co2_a_raw = df_a["scd30_co2_raw_ppm"].dropna()
    co2_b_cal = df_b["scd30_co2_ppm"].dropna()

    # Row 0: Hist + KDE
    ax0 = axes[0, 0]
    sns.histplot(co2_a_cal[co2_a_cal <= 1500], bins=45, stat="density", kde=True, color="#8B5FBF", alpha=0.35, label="Node A (cal)", ax=ax0)
    sns.histplot(co2_a_raw[co2_a_raw <= 1500], bins=45, stat="density", kde=True, color="#D97706", alpha=0.35, label="Node A (raw)", ax=ax0)
    sns.histplot(co2_b_cal[co2_b_cal <= 1500], bins=45, stat="density", kde=True, color="#2E7D6B", alpha=0.35, label="Node B (cal)", ax=ax0)
    ax0.axvline(420, color="#333", ls=":", lw=1.1, label="420 ppm")
    ax0.set_title(r"$\mathrm{CO_2}$ Distribution (<=1500 ppm view)")
    ax0.set_xlabel(r"$\mathrm{CO_2}$ (ppm)")
    ax0.legend(fontsize=8)

    ax1 = axes[0, 1]
    sns.histplot(df_a["temp_c"].dropna(), bins=40, stat="density", kde=True, color="#D97706", alpha=0.4, label="Node A", ax=ax1)
    sns.histplot(df_b["temp_c"].dropna(), bins=40, stat="density", kde=True, color="#2E7D6B", alpha=0.4, label="Node B", ax=ax1)
    ax1.set_title("Temperature Distribution")
    ax1.set_xlabel("Temperature (°C)")
    ax1.legend(fontsize=8)

    ax2 = axes[0, 2]
    sns.histplot(df_a["humidity_pct"].dropna(), bins=40, stat="density", kde=True, color="#D97706", alpha=0.4, label="Node A", ax=ax2)
    sns.histplot(df_b["humidity_pct"].dropna(), bins=40, stat="density", kde=True, color="#2E7D6B", alpha=0.4, label="Node B", ax=ax2)
    ax2.set_title("Relative Humidity Distribution")
    ax2.set_xlabel("Relative Humidity (%)")
    ax2.legend(fontsize=8)

    # Row 1: Box plots
    box_co2 = pd.DataFrame({
        "Source": (["Node A (cal)"] * len(co2_a_cal)) + (["Node A (raw)"] * len(co2_a_raw)) + (["Node B (cal)"] * len(co2_b_cal)),
        "CO2 (ppm)": pd.concat([co2_a_cal.clip(upper=1600), co2_a_raw.clip(upper=1600), co2_b_cal.clip(upper=1600)], ignore_index=True),
    })
    sns.boxplot(data=box_co2, x="Source", y="CO2 (ppm)", hue="Source", palette=["#8B5FBF", "#D97706", "#2E7D6B"], legend=False, ax=axes[1, 0], fliersize=1.5)
    axes[1, 0].set_title(r"$\mathrm{CO_2}$ Box Plots (clipped at 1600 ppm)")

    box_t = pd.DataFrame({
        "Source": (["Node A"] * df_a["temp_c"].notna().sum()) + (["Node B"] * df_b["temp_c"].notna().sum()),
        "Temp (°C)": pd.concat([df_a["temp_c"].dropna(), df_b["temp_c"].dropna()], ignore_index=True),
    })
    sns.boxplot(data=box_t, x="Source", y="Temp (°C)", hue="Source", palette=["#D97706", "#2E7D6B"], legend=False, ax=axes[1, 1], fliersize=1.5)
    axes[1, 1].set_title("Temperature Box Plots")

    box_h = pd.DataFrame({
        "Source": (["Node A"] * df_a["humidity_pct"].notna().sum()) + (["Node B"] * df_b["humidity_pct"].notna().sum()),
        "Humidity (%)": pd.concat([df_a["humidity_pct"].dropna(), df_b["humidity_pct"].dropna()], ignore_index=True),
    })
    sns.boxplot(data=box_h, x="Source", y="Humidity (%)", hue="Source", palette=["#D97706", "#2E7D6B"], legend=False, ax=axes[1, 2], fliersize=1.5)
    axes[1, 2].set_title("Relative Humidity Box Plots")

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(PLOTS_DIR / "fig02_reference_distributions_boxplots.png", dpi=180)
    plt.close(fig)


def plot_fig03_correlations_and_intervals(df_a: pd.DataFrame, df_b: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.8))
    fig.suptitle(
        "Phase 2D & 2F — Individual Reference Correlation Heatmaps & Sampling Interval Distributions",
        fontsize=12.5,
        fontweight="bold",
        y=1.01,
    )

    cols = ["scd30_co2_ppm", "temp_c", "humidity_pct", "lux", "voc_ppb", "soil_moisture_pct"]
    short = ["CO2", "Temp", "RH", "Lux", "VOC", "Soil %"]

    corr_a = df_a[cols].rename(columns=dict(zip(cols, short))).corr()
    sns.heatmap(corr_a, annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, ax=axes[0], cbar=False)
    axes[0].set_title("Node A Pearson Correlations")

    corr_b = df_b[cols].rename(columns=dict(zip(cols, short))).corr()
    sns.heatmap(corr_b, annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, ax=axes[1], cbar=True)
    axes[1].set_title("Node B Pearson Correlations")

    dt_a = df_a["dt_s"].dropna()
    dt_b = df_b["dt_s"].dropna()
    sns.histplot(dt_a[dt_a <= 30], bins=40, color="#D97706", alpha=0.5, label=f"Node A (med={dt_a.median():.2f}s)", ax=axes[2])
    sns.histplot(dt_b[dt_b <= 30], bins=40, color="#2E7D6B", alpha=0.5, label=f"Node B (med={dt_b.median():.2f}s)", ax=axes[2])
    axes[2].set_yscale("log")
    axes[2].set_xlabel(r"Sampling Interval $\Delta t$ (s, <=30s shown; log count)")
    axes[2].set_ylabel("Count (log scale)")
    axes[2].set_title("Sampling Interval Distribution")
    axes[2].legend(fontsize=8.5)

    plt.tight_layout()
    fig.savefig(PLOTS_DIR / "fig03_reference_correlations_and_intervals.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    df_a = load_reference_df(REPO_ROOT / "sensor_data_nodeA.csv")
    df_b = load_reference_df(REPO_ROOT / "sensor_data_nodeB.csv")

    stats_rows = [
        compute_stats_row("Node A", "scd30_co2_ppm (calibrated)", df_a["scd30_co2_ppm"]),
        compute_stats_row("Node A", "scd30_co2_raw_ppm (raw)", df_a["scd30_co2_raw_ppm"]),
        compute_stats_row("Node A", "temp_c", df_a["temp_c"]),
        compute_stats_row("Node A", "humidity_pct", df_a["humidity_pct"]),
        compute_stats_row("Node B", "scd30_co2_ppm (calibrated)", df_b["scd30_co2_ppm"]),
        compute_stats_row("Node B", "scd30_co2_raw_ppm (raw)", df_b["scd30_co2_raw_ppm"]),
        compute_stats_row("Node B", "temp_c", df_b["temp_c"]),
        compute_stats_row("Node B", "humidity_pct", df_b["humidity_pct"]),
    ]
    pd.DataFrame(stats_rows).to_csv(REPORTS_DIR / "reference_statistics_table.csv", index=False)

    # Original sessions inventory from csv data.zip
    inv_rows = []
    with zipfile.ZipFile(REPO_ROOT / "csv data.zip", "r") as zf:
        for info in sorted(zf.infolist(), key=lambda x: x.filename):
            if info.is_dir() or "__MACOSX" in info.filename or Path(info.filename).name.startswith("._"):
                continue
            with zf.open(info.filename) as f:
                df_s = pd.read_csv(f, na_values=["NA", "NaN", ""])
            sname = Path(info.filename).name
            el = pd.to_numeric(df_s["Elapsed_s"], errors="coerce") if "Elapsed_s" in df_s else pd.Series(dtype=float)
            dt = el.diff().dropna()
            rcols = [c for c in df_s.columns if c.startswith("R") and "C" in c]
            glitches = int(pd.DataFrame({c: pd.to_numeric(df_s[c], errors="coerce") <= 2000 for c in rcols}).any(axis=1).sum()) if len(df_s) and rcols else 0
            inv_rows.append({
                "session_file": sname,
                "plant_condition": "unhealthy_excess_salt_tomato" if "009" in sname else "healthy_tomato",
                "rows": len(df_s),
                "columns": len(df_s.columns),
                "elapsed_start_s": float(el.min()) if len(el) else None,
                "elapsed_end_s": float(el.max()) if len(el) else None,
                "duration_hours": round(float((el.max() - el.min()) / 3600.0), 4) if len(el) > 1 else 0.0,
                "median_dt_s": round(float(dt.median()), 2) if len(dt) else None,
                "missing_ds18b20_rows": int(df_s["DS18B20_C"].isna().sum()) if "DS18B20_C" in df_s else 0,
                "bme688_glitch_rows": glitches,
            })

    pd.DataFrame(inv_rows).to_csv(REPORTS_DIR / "original_sessions_inventory.csv", index=False)

    plot_fig01_timeseries(df_a, df_b)
    plot_fig02_distributions(df_a, df_b)
    plot_fig03_correlations_and_intervals(df_a, df_b)

    summary = {
        "reference_stats": stats_rows,
        "original_sessions": inv_rows,
    }
    (REPORTS_DIR / "reference_and_original_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print("[OK] Phase 1–3 tables and Phase 2F plots saved to:", STUDY_DIR)


if __name__ == "__main__":
    main()
