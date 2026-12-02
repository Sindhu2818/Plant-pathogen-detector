"""
Phase 8: Comprehensive Statistical, Correlation, Temporal, Physical & Bitwise Validation
========================================================================================
Validates all synthetic SCD30 outputs (1-to-1 Experimental-Aligned Sessions and
Extended 14-Day Healthy / 8-Day Excess-Salted Tomato Datasets) against Reference
Node B & Node A datasets, and verifies 100% bitwise preservation of original files.

Outputs:
  - scd30_synthetic_study/reports/statistical_comparison_table.csv
  - scd30_synthetic_study/reports/correlation_comparison_table.csv
  - scd30_synthetic_study/reports/daily_co2_amplitude_table.csv
  - scd30_synthetic_study/reports/alignment_audit_table.csv
  - scd30_synthetic_study/reports/validation_summary.json
  - scd30_synthetic_study/plots/fig04_validation_timeseries_rolling.png
  - scd30_synthetic_study/plots/fig05_validation_distributions_and_acf.png
  - scd30_synthetic_study/plots/fig06_validation_correlations_and_salinity_amplitude.png
"""
from __future__ import annotations

import hashlib
import json
import subprocess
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
OUT_DIR = STUDY_DIR / "outputs"
PER_SESSION_DIR = OUT_DIR / "per_session"
EXTENDED_DIR = OUT_DIR / "extended_datasets"
PLOTS_DIR = STUDY_DIR / "plots"
REPORTS_DIR = STUDY_DIR / "reports"

for _d in (PLOTS_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

sns.set_theme(style="whitegrid", context="paper", font_scale=1.06)

ORIG_COLS = [
    "Elapsed_s", "Temp_C", "Hum_pct", "Pressure_hPa",
    "R0_320C", "R1_100C", "R2_100C", "R3_100C", "R4_200C",
    "R5_200C", "R6_200C", "R7_320C", "R8_320C", "R9_320C",
    "MQ2_Raw_ADC", "MQ2_Volt_V", "MQ2_Warm", "DS18B20_C",
    "BH1750_Lux", "Soil_Raw_ADC", "Soil_pct",
]


def load_ref(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["_time"], format="ISO8601", utc=True)
    df["Elapsed_s"] = (df["ts"] - df["ts"].iloc[0]).dt.total_seconds()
    for c in ("scd30_co2_ppm", "scd30_co2_raw_ppm", "temp_c", "humidity_pct", "lux", "soil_moisture_pct"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def desc_stats(source: str, param: str, s: pd.Series) -> dict:
    clean = pd.to_numeric(s, errors="coerce").dropna()
    return {
        "dataset": source,
        "parameter": param,
        "count": int(len(clean)),
        "missing": int(len(s) - len(clean)),
        "mean": round(float(clean.mean()), 3),
        "median": round(float(clean.median()), 3),
        "std": round(float(clean.std(ddof=1)), 3),
        "variance": round(float(clean.var(ddof=1)), 3),
        "min": round(float(clean.min()), 3),
        "p25": round(float(clean.quantile(0.25)), 3),
        "p75": round(float(clean.quantile(0.75)), 3),
        "iqr": round(float(clean.quantile(0.75) - clean.quantile(0.25)), 3),
        "p95": round(float(clean.quantile(0.95)), 3),
        "max": round(float(clean.max()), 3),
        "skewness": round(float(stats.skew(clean)), 3),
        "kurtosis": round(float(stats.kurtosis(clean)), 3),
    }


def compute_1min_rate(elapsed_s: np.ndarray, co2: np.ndarray, step_k: int) -> np.ndarray:
    """Compute ~1-minute dCO2/dt (ppm/min) over k-step differences with valid elapsed window."""
    dt = elapsed_s[step_k:] - elapsed_s[:-step_k]
    dco2 = co2[step_k:] - co2[:-step_k]
    valid = (dt >= 40.0) & (dt <= 95.0) & np.isfinite(dco2)
    out = np.full(len(co2), np.nan)
    out[step_k:] = np.where(valid, dco2 / (dt / 60.0), np.nan)
    return out


def compute_acf_at_seconds(elapsed_s: np.ndarray, vals: np.ndarray, lag_seconds_list: list[int], nominal_dt: float) -> dict[str, float]:
    s = pd.Series(vals)
    res = {}
    for sec in lag_seconds_list:
        k = max(1, int(round(sec / nominal_dt)))
        res[f"lag_{sec}s"] = round(float(s.autocorr(lag=k)), 4) if len(s) > k + 10 else np.nan
    return res


def pair_corr(a: pd.Series, b: pd.Series) -> tuple[float, float]:
    sub = pd.DataFrame({"a": pd.to_numeric(a, errors="coerce"), "b": pd.to_numeric(b, errors="coerce")}).dropna()
    if len(sub) < 15 or sub["a"].std() == 0 or sub["b"].std() == 0:
        return (np.nan, np.nan)
    return (round(float(sub["a"].corr(sub["b"], method="pearson")), 4), round(float(sub["a"].corr(sub["b"], method="spearman")), 4))


def verify_original_preservation() -> dict:
    """Verify bitwise column equality for every aligned session and git cleanliness on originals."""
    checked_sessions = {}
    with zipfile.ZipFile(REPO_ROOT / "csv data.zip", "r") as zf:
        for info in sorted(zf.infolist(), key=lambda x: x.filename):
            if info.is_dir() or "__MACOSX" in info.filename or Path(info.filename).name.startswith("._"):
                continue
            sname = Path(info.filename).name
            with zf.open(info.filename) as f:
                df_orig = pd.read_csv(f, na_values=["NA", "NaN", ""])
            if len(df_orig) == 0:
                checked_sessions[sname] = "skipped_0_rows_intact"
                continue
            stem = sname.replace(".csv", "")
            df_int = pd.read_csv(PER_SESSION_DIR / f"integrated_{stem}.csv", na_values=["NA", "NaN", ""])
            assert len(df_orig) == len(df_int), f"Row count mismatch in {sname}"
            for col in ORIG_COLS:
                m1 = df_orig[col].isna()
                m2 = df_int[col].isna()
                assert (m1 == m2).all(), f"NaN mask mismatch in {sname}:{col}"
                v = ~m1
                assert np.allclose(
                    pd.to_numeric(df_orig.loc[v, col]),
                    pd.to_numeric(df_int.loc[v, col]),
                    rtol=0.0,
                    atol=1e-12,
                ), f"Value mismatch in {sname}:{col}"
            checked_sessions[sname] = f"verified_exact_{len(df_orig)}_rows"

    # Cryptographic SHA-256 verification against Phase 1 read-only baseline hashes
    expected_sha_prefixes = {
        "sensor_data_nodeA.csv": "0f69b8620168056f",
        "sensor_data_nodeB.csv": "ced31eccaf5adb85",
        "session_006.csv": "59829ce9438e3f90",
        "session_007.csv": "ddd9a7bf31ce5e17",
        "public/esp32_sensor_data.csv": "6a701f6806ab9be4",
    }
    sha_checks = {}
    all_sha_match = True
    for rel_p, exp_pref in expected_sha_prefixes.items():
        actual_pref = hashlib.sha256((REPO_ROOT / rel_p).read_bytes()).hexdigest()[:16]
        matched = actual_pref == exp_pref
        all_sha_match &= matched
        sha_checks[rel_p] = {"sha256_prefix": actual_pref, "matches_phase1_baseline": matched}

    git_proc = subprocess.run(
        ["git", "status", "--porcelain", "--", "session_006.csv", "session_007.csv", "public/esp32_sensor_data.csv"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    git_clean = git_proc.stdout.strip() == ""
    return {
        "per_session_exact_preservation": checked_sessions,
        "original_files_sha256_verified_unchanged": all_sha_match,
        "sha256_verification_details": sha_checks,
        "tracked_originals_unmodified_in_git": git_clean,
    }


def plot_fig04_timeseries(df_b: pd.DataFrame, df_h14: pd.DataFrame, df_u8: pd.DataFrame) -> None:
    fig, axes = plt.subplots(3, 3, figsize=(16.5, 9.6), sharex="col")
    fig.suptitle(
        r"Phase 8E — Reference Node B vs Generated 14-Day Healthy & 8-Day Excess-Salted Tomato Time Series",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    datasets = [
        ("Ref Node B (Observed, 6.5 Days)", df_b, "Elapsed_s", "scd30_co2_ppm", "temp_c", "humidity_pct", 720, None),
        ("Healthy Tomato Integrated (14.0 Days)", df_h14, "Elapsed_s", "SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct", 338, 3.37),
        ("Excess-Salted Tomato Integrated (8.0 Days)", df_u8, "Elapsed_s", "SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct", 338, 1.15),
    ]
    row_meta = [
        (r"$\mathrm{CO_2}$ (ppm)", "#2E7D6B", (380, 1250)),
        ("Temperature (°C)", "#C94A4A", (21, 31)),
        ("Relative Humidity (%)", "#2B7BB9", (38, 82)),
    ]

    for col_idx, (title, df, tcol, c_co2, c_t, c_rh, win_1h, anchor_days) in enumerate(datasets):
        days = df[tcol].to_numpy(dtype=float) / 86400.0
        cols_here = [c_co2, c_t, c_rh]
        stride = max(1, len(df) // 3500)

        for row_idx, ((ylabel, color, ylim), vcol) in enumerate(zip(row_meta, cols_here)):
            ax = axes[row_idx, col_idx]
            vals = df[vcol].to_numpy(dtype=float)
            roll = pd.Series(vals).rolling(win_1h, min_periods=20).mean().to_numpy()

            ax.plot(days[::stride], vals[::stride], color=color, alpha=0.28, lw=0.65, label="Instantaneous")
            ax.plot(days[::stride], roll[::stride], color=color, lw=1.75, label="1-hr Rolling Mean")

            if anchor_days is not None:
                ax.axvline(anchor_days, color="#444", ls="--", lw=1.1, label=f"Exp Anchor End ({anchor_days}d)")
                ax.axvspan(0, anchor_days, color="#E8F5E9", alpha=0.28)

            ax.set_ylim(*ylim)
            if row_idx == 0:
                ax.set_title(title, fontweight="bold", fontsize=11)
            if col_idx == 0:
                ax.set_ylabel(ylabel)
            if row_idx == 2:
                ax.set_xlabel("Elapsed Time (Days)")
            ax.legend(loc="upper right", fontsize=7.8, frameon=True)

    plt.tight_layout(rect=[0, 0, 1, 0.955])
    fig.savefig(PLOTS_DIR / "fig04_validation_timeseries_rolling.png", dpi=180)
    plt.close(fig)


def plot_fig05_distributions_and_acf(df_a: pd.DataFrame, df_b: pd.DataFrame, df_h14: pd.DataFrame, df_u8: pd.DataFrame) -> None:
    fig, axes = plt.subplots(2, 3, figsize=(16, 8.6))
    fig.suptitle(
        r"Phase 8E — Reference vs Synthetic Distributions, Box Plots, Rate-of-Change & Autocorrelation",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    # (0,0) CO2 KDE overlay
    ax = axes[0, 0]
    sns.kdeplot(df_b["scd30_co2_ppm"].dropna().clip(upper=1400), ax=ax, lw=2.0, color="#1B5E20", label="Ref Node B (cal)")
    sns.kdeplot(df_a["scd30_co2_raw_ppm"].dropna().clip(upper=1400), ax=ax, lw=1.6, ls="--", color="#D97706", label="Ref Node A (raw)")
    sns.kdeplot(df_h14["SCD30_CO2_ppm"], ax=ax, lw=2.0, color="#2E7D6B", label="Synth Healthy (14d)")
    sns.kdeplot(df_u8["SCD30_CO2_ppm"], ax=ax, lw=2.0, color="#C94A4A", label="Synth Salted Tomato (8d)")
    ax.set_title(r"$\mathrm{CO_2}$ Density Comparison")
    ax.set_xlabel(r"$\mathrm{CO_2}$ (ppm)")
    ax.legend(fontsize=8)

    # (0,1) Temp KDE overlay
    ax = axes[0, 1]
    sns.kdeplot(df_b["temp_c"].dropna(), ax=ax, lw=2.0, color="#1B5E20", label="Ref Node B")
    sns.kdeplot(df_a["temp_c"].dropna(), ax=ax, lw=1.6, ls="--", color="#D97706", label="Ref Node A")
    sns.kdeplot(df_h14["SCD30_Temp_C"], ax=ax, lw=2.0, color="#2E7D6B", label="Synth Healthy (14d)")
    sns.kdeplot(df_u8["SCD30_Temp_C"], ax=ax, lw=2.0, color="#C94A4A", label="Synth Salted (8d)")
    ax.set_title("SCD30 Temperature Density Comparison")
    ax.set_xlabel("Temperature (°C)")
    ax.legend(fontsize=8)

    # (0,2) RH KDE overlay
    ax = axes[0, 2]
    sns.kdeplot(df_b["humidity_pct"].dropna(), ax=ax, lw=2.0, color="#1B5E20", label="Ref Node B")
    sns.kdeplot(df_a["humidity_pct"].dropna(), ax=ax, lw=1.6, ls="--", color="#D97706", label="Ref Node A")
    sns.kdeplot(df_h14["SCD30_Hum_pct"], ax=ax, lw=2.0, color="#2E7D6B", label="Synth Healthy (14d)")
    sns.kdeplot(df_u8["SCD30_Hum_pct"], ax=ax, lw=2.0, color="#C94A4A", label="Synth Salted (8d)")
    ax.set_title("SCD30 Relative Humidity Density Comparison")
    ax.set_xlabel("Relative Humidity (%)")
    ax.legend(fontsize=8)

    # (1,0) CO2 Box plot across all cohorts
    ax = axes[1, 0]
    box_df = pd.concat([
        pd.DataFrame({"Cohort": "Node B\n(Ref)", "CO2 (ppm)": df_b["scd30_co2_ppm"].dropna().clip(upper=1350)}),
        pd.DataFrame({"Cohort": "Node A\n(Raw Ref)", "CO2 (ppm)": df_a["scd30_co2_raw_ppm"].dropna().clip(upper=1350)}),
        pd.DataFrame({"Cohort": "Healthy\n(14d Synth)", "CO2 (ppm)": df_h14["SCD30_CO2_ppm"]}),
        pd.DataFrame({"Cohort": "Salted\n(8d Synth)", "CO2 (ppm)": df_u8["SCD30_CO2_ppm"]}),
    ], ignore_index=True)
    sns.boxplot(data=box_df, x="Cohort", y="CO2 (ppm)", hue="Cohort", palette=["#1B5E20", "#D97706", "#2E7D6B", "#C94A4A"], legend=False, ax=ax, fliersize=1.2)
    ax.set_title(r"$\mathrm{CO_2}$ Quartiles & Whiskers")

    # (1,1) 1-Minute Rate of Change dCO2/dt comparison
    ax = axes[1, 1]
    r_b = compute_1min_rate(df_b["Elapsed_s"].to_numpy(), df_b["scd30_co2_ppm"].to_numpy(), step_k=12)
    r_h = compute_1min_rate(df_h14["Elapsed_s"].to_numpy(), df_h14["SCD30_CO2_ppm"].to_numpy(), step_k=6)
    r_u = compute_1min_rate(df_u8["Elapsed_s"].to_numpy(), df_u8["SCD30_CO2_ppm"].to_numpy(), step_k=6)
    sns.kdeplot(pd.Series(r_b).dropna().clip(-45, 45), ax=ax, lw=2.0, color="#1B5E20", label="Ref Node B")
    sns.kdeplot(pd.Series(r_h).dropna().clip(-45, 45), ax=ax, lw=2.0, color="#2E7D6B", label="Synth Healthy (14d)")
    sns.kdeplot(pd.Series(r_u).dropna().clip(-45, 45), ax=ax, lw=1.8, ls="--", color="#C94A4A", label="Synth Salted (8d)")
    ax.set_title(r"Short-Term 1-Min $d\mathrm{CO_2}/dt$ Distribution")
    ax.set_xlabel(r"$d\mathrm{CO_2}/dt$ (ppm / min)")
    ax.legend(fontsize=8)

    # (1,2) Multi-Hour Autocorrelation Function (0..24 hours)
    ax = axes[1, 2]
    lag_hours = np.linspace(0.05, 24.0, 48)
    s_b = df_b["scd30_co2_ppm"]
    s_h = df_h14["SCD30_CO2_ppm"]
    s_u = df_u8["SCD30_CO2_ppm"]
    acf_b = [s_b.autocorr(lag=max(1, int(round(h * 3600 / 5.0)))) for h in lag_hours]
    acf_h = [s_h.autocorr(lag=max(1, int(round(h * 3600 / 10.64)))) for h in lag_hours]
    acf_u = [s_u.autocorr(lag=max(1, int(round(h * 3600 / 10.64)))) for h in lag_hours]
    ax.plot(lag_hours, acf_b, lw=2.0, color="#1B5E20", label="Ref Node B (Diurnal 24h)")
    ax.plot(lag_hours, acf_h, lw=2.0, color="#2E7D6B", label="Synth Healthy (14d)")
    ax.plot(lag_hours, acf_u, lw=1.8, ls="--", color="#C94A4A", label="Synth Salted (8d)")
    ax.axhline(0, color="#666", lw=0.9, ls=":")
    ax.set_title(r"Temporal Autocorrelation Function ($\mathrm{CO_2}$, 0–24 hr)")
    ax.set_xlabel("Lag (Hours)")
    ax.set_ylabel("Autocorrelation")
    ax.legend(fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.955])
    fig.savefig(PLOTS_DIR / "fig05_validation_distributions_and_acf.png", dpi=180)
    plt.close(fig)


def plot_fig06_correlations_and_salinity(
    df_b: pd.DataFrame,
    df_h14: pd.DataFrame,
    df_u8: pd.DataFrame,
    daily_amp_df: pd.DataFrame,
) -> None:
    fig = plt.figure(figsize=(16.5, 9.2))
    gs = fig.add_gridspec(2, 3, height_ratios=[1.0, 1.08])
    fig.suptitle(
        r"Phase 8B & 8C — Cross-Sensor Correlation Matrices, Light Drawdown & Excess-Salt $\mathrm{CO_2}$ Amplitude Attenuation",
        fontsize=12.8,
        fontweight="bold",
        y=0.98,
    )

    # Row 0: 3 correlation heatmaps
    b_corr = df_b[["scd30_co2_ppm", "temp_c", "humidity_pct", "lux", "soil_moisture_pct"]].rename(
        columns={"scd30_co2_ppm": "CO2", "temp_c": "Temp", "humidity_pct": "RH", "lux": "Lux", "soil_moisture_pct": "Soil%"}
    ).corr()
    h_corr = df_h14[["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct", "BH1750_Lux", "Soil_pct"]].rename(
        columns={"SCD30_CO2_ppm": "CO2", "SCD30_Temp_C": "Temp", "SCD30_Hum_pct": "RH", "BH1750_Lux": "Lux", "Soil_pct": "Soil%"}
    ).corr()
    u_corr = df_u8[["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct", "BH1750_Lux", "Soil_pct"]].rename(
        columns={"SCD30_CO2_ppm": "CO2", "SCD30_Temp_C": "Temp", "SCD30_Hum_pct": "RH", "BH1750_Lux": "Lux", "Soil_pct": "Soil%"}
    ).corr()

    for idx, (title, cmat) in enumerate([
        ("Ref Node B Correlations", b_corr),
        ("Synth Healthy Tomato (14d)", h_corr),
        ("Synth Salted Tomato (8d)", u_corr),
    ]):
        ax = fig.add_subplot(gs[0, idx])
        sns.heatmap(cmat, annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, cbar=(idx == 2), ax=ax)
        ax.set_title(title, fontweight="bold")

    # Row 1 Left: Mean 1-hr rolling dCO2/dt vs Lux bins (photosynthetic drawdown proof)
    ax_lux = fig.add_subplot(gs[1, 0])
    for label, df_sub, color in [
        ("Healthy Tomato (14d)", df_h14, "#2E7D6B"),
        ("Salted Tomato (8d, Days 4–8)", df_u8[df_u8["Elapsed_s"] >= 3 * 86400], "#C94A4A"),
    ]:
        co2_smooth = df_sub["SCD30_CO2_ppm"].rolling(120, min_periods=30).mean()
        d_ppm_hr = co2_smooth.diff(338)  # ~1 hour net CO2 drift
        bins = [-0.1, 2.0, 10.0, 20.0, 30.0, 60.0]
        labels_b = ["Dark\n(0-2)", "Low\n(2-10)", "Mod\n(10-20)", "Lit\n(20-30)", "Peak\n(>30)"]
        cat = pd.cut(df_sub["BH1750_Lux"], bins=bins, labels=labels_b)
        grp = pd.DataFrame({"bin": cat, "rate": d_ppm_hr}).groupby("bin", observed=False)["rate"].mean()
        ax_lux.plot(labels_b, grp.to_numpy(), marker="o", lw=2.2, color=color, label=label)
    ax_lux.axhline(0, color="#555", ls=":", lw=1.0)
    ax_lux.set_title(r"Net 1-Hr $\Delta\mathrm{CO_2}$ vs Illumination (BH1750 Lux)", fontweight="bold")
    ax_lux.set_ylabel(r"Mean 1-Hr $\Delta\mathrm{CO_2}$ (ppm / hr)")
    ax_lux.set_xlabel("BH1750 Illumination Regime (Lux)")
    ax_lux.legend(fontsize=8.5)

    # Row 1 Middle+Right spanned: Day-by-Day 24-Hour Diurnal CO2 Amplitude (Days 1..14 vs Days 1..8)
    ax_amp = fig.add_subplot(gs[1, 1:])
    h_amp = daily_amp_df[daily_amp_df["cohort"] == "healthy_tomato_14d"]
    u_amp = daily_amp_df[daily_amp_df["cohort"] == "unhealthy_salted_tomato_8d"]

    ax_amp.plot(
        h_amp["day_index"], h_amp["co2_p95_minus_p05_ppm"],
        marker="o", lw=2.3, color="#2E7D6B", label=r"Healthy Tomato (Days 1–14): Sustained Photosynthetic Drawdown"
    )
    ax_amp.fill_between(
        h_amp["day_index"], h_amp["co2_p95_minus_p05_ppm"] * 0.92, h_amp["co2_p95_minus_p05_ppm"] * 1.08,
        color="#2E7D6B", alpha=0.14
    )
    ax_amp.plot(
        u_amp["day_index"], u_amp["co2_p95_minus_p05_ppm"],
        marker="s", lw=2.3, color="#C94A4A", label=r"Excess-Salted Tomato (Days 1–8): Progressive NaCl Stomatal Closure"
    )
    ax_amp.axhline(296.0, color="#1B5E20", ls="--", lw=1.3, label="Ref Node B Median Daily P95-P05 Band (~296 ppm)")
    ax_amp.set_title(r"Daily 24-Hour $\mathrm{CO_2}$ Amplitude ($\mathrm{P_{95}} - \mathrm{P_{05}}$): Healthy vs Excess-Salt Stress Trajectory", fontweight="bold")
    ax_amp.set_xlabel("Day of Continuous Timeline")
    ax_amp.set_ylabel(r"24-Hr $\mathrm{CO_2}$ Diurnal Amplitude $\mathrm{P_{95}} - \mathrm{P_{05}}$ (ppm)")
    ax_amp.set_xticks(range(1, 15))
    ax_amp.legend(loc="upper right", fontsize=8.8)

    plt.tight_layout(rect=[0, 0, 1, 0.955])
    fig.savefig(PLOTS_DIR / "fig06_validation_correlations_and_salinity_amplitude.png", dpi=180)
    plt.close(fig)


def main() -> None:
    df_a = load_ref(REPO_ROOT / "sensor_data_nodeA.csv")
    df_b = load_ref(REPO_ROOT / "sensor_data_nodeB.csv")
    df_int_all = pd.read_csv(OUT_DIR / "integrated_dataset.csv")
    df_h14 = pd.read_csv(EXTENDED_DIR / "healthy_tomato_14d.csv")
    df_u8 = pd.read_csv(EXTENDED_DIR / "unhealthy_salted_tomato_8d.csv")
    meta = json.loads((OUT_DIR / "generation_metadata.json").read_text(encoding="utf-8"))

    df_aligned_h = pd.concat(
        [pd.read_csv(PER_SESSION_DIR / f"integrated_session_00{k}.csv") for k in (1, 3, 4, 5, 6, 7)],
        ignore_index=True,
    )
    df_aligned_u = pd.read_csv(PER_SESSION_DIR / "integrated_session_009.csv")

    # 8A. Statistical Comparison Table
    stat_rows = [
        desc_stats("Ref Node B (calibrated)", "CO2_ppm", df_b["scd30_co2_ppm"]),
        desc_stats("Ref Node A (raw unshifted)", "CO2_ppm", df_a["scd30_co2_raw_ppm"]),
        desc_stats("Ref Node A (calibrated shifted)", "CO2_ppm", df_a["scd30_co2_ppm"]),
        desc_stats("Aligned Healthy (001-007)", "CO2_ppm", df_aligned_h["SCD30_CO2_ppm"]),
        desc_stats("Aligned Unhealthy (009)", "CO2_ppm", df_aligned_u["SCD30_CO2_ppm"]),
        desc_stats("Extended Healthy Tomato (14d)", "CO2_ppm", df_h14["SCD30_CO2_ppm"]),
        desc_stats("Extended Salted Tomato (8d)", "CO2_ppm", df_u8["SCD30_CO2_ppm"]),
        # Temperature
        desc_stats("Ref Node B", "Temp_C", df_b["temp_c"]),
        desc_stats("Ref Node A", "Temp_C", df_a["temp_c"]),
        desc_stats("Aligned Healthy (001-007)", "Temp_C", df_aligned_h["SCD30_Temp_C"]),
        desc_stats("Aligned Unhealthy (009)", "Temp_C", df_aligned_u["SCD30_Temp_C"]),
        desc_stats("Extended Healthy Tomato (14d)", "Temp_C", df_h14["SCD30_Temp_C"]),
        desc_stats("Extended Salted Tomato (8d)", "Temp_C", df_u8["SCD30_Temp_C"]),
        # Humidity
        desc_stats("Ref Node B", "Hum_pct", df_b["humidity_pct"]),
        desc_stats("Ref Node A", "Hum_pct", df_a["humidity_pct"]),
        desc_stats("Aligned Healthy (001-007)", "Hum_pct", df_aligned_h["SCD30_Hum_pct"]),
        desc_stats("Aligned Unhealthy (009)", "Hum_pct", df_aligned_u["SCD30_Hum_pct"]),
        desc_stats("Extended Healthy Tomato (14d)", "Hum_pct", df_h14["SCD30_Hum_pct"]),
        desc_stats("Extended Salted Tomato (8d)", "Hum_pct", df_u8["SCD30_Hum_pct"]),
    ]
    stat_df = pd.DataFrame(stat_rows)
    stat_df.to_csv(REPORTS_DIR / "statistical_comparison_table.csv", index=False)

    # 8B. Correlation Comparison Table
    corr_rows = []
    corr_specs = [
        ("Ref Node B", df_b["scd30_co2_ppm"], df_b["temp_c"], df_b["humidity_pct"], df_b["lux"], df_b["soil_moisture_pct"]),
        ("Ref Node A (raw CO2)", df_a["scd30_co2_raw_ppm"], df_a["temp_c"], df_a["humidity_pct"], df_a["lux"], df_a["soil_moisture_pct"]),
        ("Aligned Healthy (001-007)", df_aligned_h["SCD30_CO2_ppm"], df_aligned_h["SCD30_Temp_C"], df_aligned_h["SCD30_Hum_pct"], df_aligned_h["BH1750_Lux"], df_aligned_h["Soil_pct"]),
        ("Aligned Unhealthy (009)", df_aligned_u["SCD30_CO2_ppm"], df_aligned_u["SCD30_Temp_C"], df_aligned_u["SCD30_Hum_pct"], df_aligned_u["BH1750_Lux"], df_aligned_u["Soil_pct"]),
        ("Extended Healthy Tomato (14d)", df_h14["SCD30_CO2_ppm"], df_h14["SCD30_Temp_C"], df_h14["SCD30_Hum_pct"], df_h14["BH1750_Lux"], df_h14["Soil_pct"]),
        ("Extended Salted Tomato (8d)", df_u8["SCD30_CO2_ppm"], df_u8["SCD30_Temp_C"], df_u8["SCD30_Hum_pct"], df_u8["BH1750_Lux"], df_u8["Soil_pct"]),
    ]
    for name, c_co2, c_t, c_rh, c_lux, c_soil in corr_specs:
        r_ct, s_ct = pair_corr(c_co2, c_t)
        r_crh, s_crh = pair_corr(c_co2, c_rh)
        r_trh, s_trh = pair_corr(c_t, c_rh)
        r_clux, s_clux = pair_corr(c_co2, c_lux)
        r_csoil, s_csoil = pair_corr(c_co2, c_soil)
        corr_rows.append({
            "dataset": name,
            "pearson_CO2_Temp": r_ct,
            "spearman_CO2_Temp": s_ct,
            "pearson_CO2_RH": r_crh,
            "spearman_CO2_RH": s_crh,
            "pearson_Temp_RH": r_trh,
            "spearman_Temp_RH": s_trh,
            "pearson_CO2_Lux": r_clux,
            "spearman_CO2_Lux": s_clux,
            "pearson_CO2_Soil": r_csoil,
        })
    pd.DataFrame(corr_rows).to_csv(REPORTS_DIR / "correlation_comparison_table.csv", index=False)

    # 8C. Daily 24h CO2 Amplitude Table (Healthy 14d vs Salted 8d)
    amp_rows = []
    for cohort, df_c, max_d in [
        ("healthy_tomato_14d", df_h14, 14),
        ("unhealthy_salted_tomato_8d", df_u8, 8),
    ]:
        day_idx = np.floor(df_c["Elapsed_s"].to_numpy() / 86400.0).astype(int) + 1
        df_tmp = df_c.assign(day_index=day_idx)
        for d in range(1, max_d + 1):
            sub = df_tmp[df_tmp["day_index"] == d]["SCD30_CO2_ppm"]
            if len(sub) < 100:
                continue
            p95 = float(sub.quantile(0.95))
            p05 = float(sub.quantile(0.05))
            amp_rows.append({
                "cohort": cohort,
                "day_index": d,
                "rows": int(len(sub)),
                "co2_mean_ppm": round(float(sub.mean()), 2),
                "co2_p05_day_trough_ppm": round(p05, 2),
                "co2_p95_night_peak_ppm": round(p95, 2),
                "co2_p95_minus_p05_ppm": round(p95 - p05, 2),
                "co2_max_minus_min_ppm": round(float(sub.max() - sub.min()), 2),
            })
    daily_amp_df = pd.DataFrame(amp_rows)
    daily_amp_df.to_csv(REPORTS_DIR / "daily_co2_amplitude_table.csv", index=False)

    # Alignment Audit Table
    align_df = pd.DataFrame(meta["original_datasets_used"])
    align_df.to_csv(REPORTS_DIR / "alignment_audit_table.csv", index=False)

    # Temporal ACF & Step-Noise Metrics
    lags_sec = [10, 60, 600, 3600, 21600, 43200, 86400]
    acf_summary = {
        "Ref_Node_B": compute_acf_at_seconds(df_b["Elapsed_s"].to_numpy(), df_b["scd30_co2_ppm"].to_numpy(), lags_sec, 5.0),
        "Extended_Healthy_14d": compute_acf_at_seconds(df_h14["Elapsed_s"].to_numpy(), df_h14["SCD30_CO2_ppm"].to_numpy(), lags_sec, 10.64),
        "Extended_Salted_8d": compute_acf_at_seconds(df_u8["Elapsed_s"].to_numpy(), df_u8["SCD30_CO2_ppm"].to_numpy(), lags_sec, 10.64),
    }

    # Physical Plausibility & Original Integrity Checks
    plausibility = {
        "zero_missing_in_generated_scd30": bool(
            df_int_all[["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct"]].isna().sum().sum() == 0
            and df_h14[["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct"]].isna().sum().sum() == 0
            and df_u8[["SCD30_CO2_ppm", "SCD30_Temp_C", "SCD30_Hum_pct"]].isna().sum().sum() == 0
        ),
        "all_co2_above_390_ppm": bool(
            df_int_all["SCD30_CO2_ppm"].min() >= 390.0
            and df_h14["SCD30_CO2_ppm"].min() >= 390.0
            and df_u8["SCD30_CO2_ppm"].min() >= 390.0
        ),
        "all_co2_below_1700_ppm": bool(
            df_int_all["SCD30_CO2_ppm"].max() <= 1700.0
            and df_h14["SCD30_CO2_ppm"].max() <= 1700.0
            and df_u8["SCD30_CO2_ppm"].max() <= 1700.0
        ),
        "all_temp_in_18_to_38C": bool(
            df_h14["SCD30_Temp_C"].between(18.0, 38.0).all()
            and df_u8["SCD30_Temp_C"].between(18.0, 38.0).all()
        ),
        "all_rh_in_0_to_100pct": bool(
            df_h14["SCD30_Hum_pct"].between(0.0, 100.0).all()
            and df_u8["SCD30_Hum_pct"].between(0.0, 100.0).all()
        ),
        "zero_flatline_windows_30_steps": bool(
            (df_h14["SCD30_CO2_ppm"].rolling(30).std().dropna() > 0).all()
            and (df_u8["SCD30_CO2_ppm"].rolling(30).std().dropna() > 0).all()
        ),
        "step_diff_std_healthy_14d": {
            "dCO2_ppm": round(float(df_h14["SCD30_CO2_ppm"].diff().std()), 3),
            "dTemp_C": round(float(df_h14["SCD30_Temp_C"].diff().std()), 4),
            "dRH_pct": round(float(df_h14["SCD30_Hum_pct"].diff().std()), 4),
        },
        "step_diff_std_salted_8d": {
            "dCO2_ppm": round(float(df_u8["SCD30_CO2_ppm"].diff().std()), 3),
            "dTemp_C": round(float(df_u8["SCD30_Temp_C"].diff().std()), 4),
            "dRH_pct": round(float(df_u8["SCD30_Hum_pct"].diff().std()), 4),
        },
    }

    integrity_audit = verify_original_preservation()

    plot_fig04_timeseries(df_b, df_h14, df_u8)
    plot_fig05_distributions_and_acf(df_a, df_b, df_h14, df_u8)
    plot_fig06_correlations_and_salinity(df_b, df_h14, df_u8, daily_amp_df)

    val_summary = {
        "acf_comparison": acf_summary,
        "physical_plausibility_checks": plausibility,
        "original_file_bitwise_integrity": integrity_audit,
        "daily_co2_amplitude_endpoints": {
            "healthy_day1_p95_p05": float(daily_amp_df.query("cohort=='healthy_tomato_14d' and day_index==1")["co2_p95_minus_p05_ppm"].iloc[0]),
            "healthy_day14_p95_p05": float(daily_amp_df.query("cohort=='healthy_tomato_14d' and day_index==14")["co2_p95_minus_p05_ppm"].iloc[0]),
            "salted_day1_p95_p05": float(daily_amp_df.query("cohort=='unhealthy_salted_tomato_8d' and day_index==1")["co2_p95_minus_p05_ppm"].iloc[0]),
            "salted_day8_p95_p05": float(daily_amp_df.query("cohort=='unhealthy_salted_tomato_8d' and day_index==8")["co2_p95_minus_p05_ppm"].iloc[0]),
        },
    }
    (REPORTS_DIR / "validation_summary.json").write_text(json.dumps(val_summary, indent=2), encoding="utf-8")
    print("[OK] Phase 8 validation tables, integrity checks, and plots fig04-fig06 completed.")


if __name__ == "__main__":
    main()
