"""
All-Parameter Visualization Suite (Every Single One of the 23 Sensor Parameters)
================================================================================
Generates:
  1. 23 individual per-parameter plots under `scd30_synthetic_study/plots/per_parameter/`
     comparing 14-Day Healthy Tomato vs 8-Day Excess-Salted Tomato (marking Day 1: Salt Added,
     Day 3: Visible Stress Onset, and Days 5-8: Progressive Deterioration).
  2. 4 grouped multi-panel overview sheets under `scd30_synthetic_study/plots/`:
     - all_params_group1_climate_scd30.png (6 params)
     - all_params_group2_soil_light_mq2.png (7 params)
     - all_params_group3_mox_100c_200c.png (6 params)
     - all_params_group4_mox_320c.png (4 params)
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = REPO_ROOT / "scd30_synthetic_study"
EXT_DIR = STUDY_DIR / "outputs" / "extended_datasets"
PLOTS_DIR = STUDY_DIR / "plots"
PER_PARAM_DIR = PLOTS_DIR / "per_parameter"

PER_PARAM_DIR.mkdir(parents=True, exist_ok=True)
sns.set_theme(style="whitegrid", context="paper", font_scale=1.05)

PARAM_SPECS: list[dict] = [
    # Group 1: Climate & SCD30
    {"col": "SCD30_CO2_ppm", "title": r"SCD30 $\mathrm{CO_2}$ Concentration", "unit": "ppm", "group": "group1_climate_scd30", "log": False},
    {"col": "SCD30_Temp_C", "title": "SCD30 Ambient Temperature", "unit": "°C", "group": "group1_climate_scd30", "log": False},
    {"col": "SCD30_Hum_pct", "title": "SCD30 Relative Humidity", "unit": "%", "group": "group1_climate_scd30", "log": False},
    {"col": "Temp_C", "title": "BME688 Heated Die Temperature", "unit": "°C", "group": "group1_climate_scd30", "log": False},
    {"col": "Hum_pct", "title": "BME688 Housing Humidity", "unit": "%", "group": "group1_climate_scd30", "log": False},
    {"col": "Pressure_hPa", "title": "Barometric Pressure", "unit": "hPa", "group": "group1_climate_scd30", "log": False},
    # Group 2: Soil, Root Probe, Light & MQ-2
    {"col": "Soil_pct", "title": "Soil Moisture (Capacitive)", "unit": "%", "group": "group2_soil_light_mq2", "log": False},
    {"col": "Soil_Raw_ADC", "title": "Soil Moisture Raw ADC", "unit": "ADC", "group": "group2_soil_light_mq2", "log": False},
    {"col": "DS18B20_C", "title": "DS18B20 Root/Canopy Probe Temp", "unit": "°C", "group": "group2_soil_light_mq2", "log": False},
    {"col": "BH1750_Lux", "title": "BH1750 Ambient Illumination", "unit": "lux", "group": "group2_soil_light_mq2", "log": False},
    {"col": "MQ2_Raw_ADC", "title": "MQ-2 Combustible Gas ADC", "unit": "ADC", "group": "group2_soil_light_mq2", "log": False},
    {"col": "MQ2_Volt_V", "title": "MQ-2 Sensor Voltage", "unit": "V", "group": "group2_soil_light_mq2", "log": False},
    {"col": "MQ2_Warm", "title": "MQ-2 Heater Warm State", "unit": "flag (0/1)", "group": "group2_soil_light_mq2", "log": False},
    # Group 3: BME688 MOX 100C & 200C
    {"col": "R1_100C", "title": "BME688 MOX R1 (100°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    {"col": "R2_100C", "title": "BME688 MOX R2 (100°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    {"col": "R3_100C", "title": "BME688 MOX R3 (100°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    {"col": "R4_200C", "title": "BME688 MOX R4 (200°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    {"col": "R5_200C", "title": "BME688 MOX R5 (200°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    {"col": "R6_200C", "title": "BME688 MOX R6 (200°C)", "unit": "Ω (log)", "group": "group3_mox_100c_200c", "log": True},
    # Group 4: BME688 MOX 320C
    {"col": "R0_320C", "title": "BME688 MOX R0 (320°C)", "unit": "Ω (log)", "group": "group4_mox_320c", "log": True},
    {"col": "R7_320C", "title": "BME688 MOX R7 (320°C)", "unit": "Ω (log)", "group": "group4_mox_320c", "log": True},
    {"col": "R8_320C", "title": "BME688 MOX R8 (320°C)", "unit": "Ω (log)", "group": "group4_mox_320c", "log": True},
    {"col": "R9_320C", "title": "BME688 MOX R9 (320°C)", "unit": "Ω (log)", "group": "group4_mox_320c", "log": True},
]


def _draw_param_on_ax(ax, days_h, vals_h, days_u, vals_u, spec: dict, show_legend: bool = True):
    col = spec["col"]
    use_log = spec["log"]

    sh = max(1, len(days_h) // 2400)
    su = max(1, len(days_u) // 1800)

    # Mask transient 1421 Ohm glitches in Pass 1 healthy raw values only for visual legibility
    vh = pd.Series(vals_h, dtype=float)
    vu = pd.Series(vals_u, dtype=float)
    if use_log:
        vh = vh.where(vh > 2000)
        vu = vu.where(vu > 2000)

    roll_h = vh.rolling(180, min_periods=20).mean().to_numpy()
    roll_u = vu.rolling(180, min_periods=20).mean().to_numpy()

    ax.plot(days_h[::sh], vh.to_numpy()[::sh], color="#2E7D6B", alpha=0.22, lw=0.6)
    ax.plot(days_h[::sh], roll_h[::sh], color="#1B5E20", lw=1.7, label="Healthy Tomato (14d)")

    ax.plot(days_u[::su], vu.to_numpy()[::su], color="#E57373", alpha=0.26, lw=0.65)
    ax.plot(days_u[::su], roll_u[::su], color="#B71C1C", lw=1.9, label="Excess-Salted Tomato (8d)")

    # Event phase markers for the 8-day staged excess-salt progression
    ax.axvline(1.0, color="#D97706", ls="--", lw=1.15, label="Day 1: Salt Added")
    ax.axvline(3.0, color="#9333EA", ls="--", lw=1.15, label="Day 3: Visible Stress")
    ax.axvspan(5.0, 8.0, color="#FEE2E2", alpha=0.35, label="Days 5–8: Deterioration")

    if use_log:
        ax.set_yscale("log")
    ax.set_title(f"{spec['title']} ({col})", fontsize=10.5, fontweight="bold")
    ax.set_ylabel(spec["unit"], fontsize=9)
    ax.set_xlabel("Elapsed Time (Days)", fontsize=9)
    ax.set_xlim(0, 14.1)
    if show_legend:
        ax.legend(loc="best", fontsize=7.5, frameon=True)


def main() -> None:
    df_h = pd.read_csv(EXT_DIR / "healthy_tomato_14d.csv")
    df_u = pd.read_csv(EXT_DIR / "unhealthy_salted_tomato_8d.csv")

    days_h = df_h["Elapsed_s"].to_numpy(dtype=float) / 86400.0
    days_u = df_u["Elapsed_s"].to_numpy(dtype=float) / 86400.0

    # 1. Individual plot for EVERY single parameter (23 PNGs)
    for spec in PARAM_SPECS:
        col = spec["col"]
        fig, ax = plt.subplots(figsize=(10.5, 4.2))
        _draw_param_on_ax(ax, days_h, df_h[col].to_numpy(), days_u, df_u[col].to_numpy(), spec, show_legend=True)
        plt.tight_layout()
        fig.savefig(PER_PARAM_DIR / f"{col}.png", dpi=160)
        plt.close(fig)

    # 2. Grouped multi-panel overview sheets (4 PNGs covering all 23 parameters)
    group_titles = {
        "group1_climate_scd30": "All Parameters (1/4) — SCD30 & BME688 Microclimate (14d Healthy vs 8d Staged Salt Stress)",
        "group2_soil_light_mq2": "All Parameters (2/4) — Soil, DS18B20 Probe, Light & MQ-2 Gas",
        "group3_mox_100c_200c": "All Parameters (3/4) — BME688 E-Nose 100°C & 200°C MOX Resistances",
        "group4_mox_320c": "All Parameters (4/4) — BME688 E-Nose 320°C MOX Resistances",
    }

    for gkey, gtitle in group_titles.items():
        specs = [s for s in PARAM_SPECS if s["group"] == gkey]
        ncols = 2
        nrows = int(np.ceil(len(specs) / ncols))
        fig, axes = plt.subplots(nrows, ncols, figsize=(15.5, 3.6 * nrows))
        axes_flat = np.atleast_1d(axes).ravel()
        fig.suptitle(gtitle, fontsize=13, fontweight="bold", y=0.995)

        for idx, spec in enumerate(specs):
            col = spec["col"]
            _draw_param_on_ax(
                axes_flat[idx],
                days_h,
                df_h[col].to_numpy(),
                days_u,
                df_u[col].to_numpy(),
                spec,
                show_legend=(idx == 0),
            )
        for j in range(len(specs), len(axes_flat)):
            axes_flat[j].axis("off")

        plt.tight_layout(rect=[0, 0, 1, 0.97])
        fig.savefig(PLOTS_DIR / f"all_params_{gkey}.png", dpi=170)
        plt.close(fig)

    print(f"[OK] Saved {len(PARAM_SPECS)} individual per-parameter plots in {PER_PARAM_DIR} and 4 overview sheets in {PLOTS_DIR}.")


if __name__ == "__main__":
    main()
