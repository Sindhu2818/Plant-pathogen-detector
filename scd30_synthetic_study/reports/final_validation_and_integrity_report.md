# Reference SCD30 Analysis, Synthetic Data Generation, Integration & Validation Report

## 1. Executive Deliverables Inventory

All reproducible analysis scripts, validation tables, diagnostic plots, exact 1-to-1 experimental-aligned datasets, and extended multi-day tomato datasets are stored inside `scd30_synthetic_study/` while keeping every original file in the repository 100% untouched (verified via SHA-256 baseline checksums and bitwise column assertions).

| Deliverable Category | File Path | Rows × Columns | Provenance & Scope |
| :--- | :--- | :--- | :--- |
| **14-Day Healthy Tomato (Clean 24-Col)** | `outputs/extended_datasets/healthy_tomato_14d.csv` | `111,743 × 24` | 100% of `session_001, 003, 004, 005, 006, 007` (`26,692` anchor rows) cycled end-to-end (`4.19` full passes) to `14.0 d` |
| **8-Day Excess-Salted Tomato (Clean 24-Col)** | `outputs/extended_datasets/unhealthy_salted_tomato_8d.csv` | `64,237 × 24` | 100% of `session_009` (`9,164` anchor rows) cycled end-to-end (`7.01` full passes) with NaCl stress to `8.0 d` |
| **Combined 1-to-1 Integrated Dataset** | `outputs/integrated_dataset.csv` | `35,856 × 24` | Exact original `session_001`–`009` rows (`002` empty skipped) + synthetic SCD30 (`24` sensor cols) |
| **Combined Synthetic SCD30 Only** | `outputs/synthetic_scd30_data.csv` | `35,856 × 4` | `Elapsed_s`, `SCD30_CO2_ppm`, `SCD30_Temp_C`, `SCD30_Hum_pct` |
| **Per-Session Aligned Copies** | `outputs/per_session/integrated_session_001..009.csv` | `7` files (`35,856 × 24`) | Individual 1-to-1 session copies preserving every original column and `Elapsed_s` |
| **14d / 8d Synthetic SCD30 Only** | `outputs/extended_datasets/*_synthetic_scd30.csv` | `111,743 × 4` / `64,237 × 4` | SCD30-only companion tables (`4` numeric columns) |
| **Generation Metadata & Provenance** | `outputs/generation_metadata.json` | JSON (`seed = 20261202`) | Provenance row ranges, full per-session row usage, model equations, library versions |
| **Statistical & Temporal Reports** | `reports/*.csv`, `reports/validation_summary.json` | `6` audit tables/JSONs | Full moments, quantiles, correlations, daily $\mathrm{CO_2}$ amplitude, SHA-256 verification |
| **Diagnostic & Validation Plots** | `plots/fig01..fig06.png` | `6` figures (`180 DPI`) | Reference diagnostics (`fig01`–`fig03`) and synthetic validation (`fig04`–`fig06`) |

---

## 2. Reference vs. Original Dataset Synthesis (Phases 1–3)

1. **Reference Node B (`sensor_data_nodeB.csv`, `46,809` rows, `43,784` valid SCD30 rows over `6.53 days`)**: Served as the primary semi-enclosed room + plant reference (`median = 650.05 ppm`, `mean = 683.62 ppm`, `IQR = 534.85–780.85 ppm`, `P95 = 1,063.79 ppm`, `5 s` step difference `std = 8.19 ppm`), capturing genuine nocturnal respiratory accumulation (`~900–1,100 ppm`) and daytime photosynthetic drawdown (`~460–540 ppm`), alongside one `3,025`-row (`4.28 h`) sensor outage.
2. **Reference Node A (`sensor_data_nodeA.csv`, `37,919` rows, `37,781` valid SCD30 rows over `6.21 days`)**: Revealed an over-subtracted linear calibration offset (`scd30_co2_ppm = max(0, 0.8595 * raw - 189.67)`) that pushed **70.3%** of calibrated readings below `350 ppm` (hitting `0.0 ppm` four times), plus localized human-breath plumes up to `8,750 ppm` raw (`+7,001 ppm/min`). Only its unshifted `scd30_co2_raw_ppm` (`median = 518.73 ppm`, `IQR = 445.64–681.29 ppm`) and `temp_c` / `humidity_pct` channels were used as secondary distributional references.
3. **Original Experimental Sessions (`csv data.zip`)**: Contained heated `BME688` (`Temp_C ~ 35.7–38.3 °C`, `Hum_pct ~ 28–41 %`, `Pressure_hPa ~ 947.8 hPa` + 10 MOX heater steps), unheated `DS18B20_C` (`~23.9–26.0 °C`), `BH1750_Lux`, `MQ2`, and `Soil_pct` (no `DHT22`). `session_001`–`007` captured healthy tomato conditions (`26,692` rows; `session_002` had `0` rows and was skipped without inventing rows), while `session_009` (`9,164` rows, `27.64 h`) captured an excess salt-water (`NaCl`) stressed tomato plant exhibiting elevated saline bulk soil moisture (`62.85%`) and a 10–50× drop in BME688 MOX gas resistance (`R0_320C` median `41.9 kΩ` vs `2.29 MΩ` in `session_006`). Transient `1,421 Ω` BME688 bus-read glitches (`3` rows in `005`, `91` in `007`, `15` in `009`) were scrubbed exclusively inside internal conditioning vectors while preserving every original CSV value intact.

---

## 3. Generation Methodology & Alignment Verification (Phases 4, 6 & 7)

- **SCD30 Temperature (`SCD30_Temp_C`)**: First-order thermal-lagged (`τ = 75 s`) weighted equilibrium of `DS18B20_C` and heater-debiased `BME688 Temp_C`, modulated by semi-enclosed diurnal room warmth and Ornstein–Uhlenbeck (`OU`) micro-fluctuations, plus slight daytime foliar warming (`+0.18` to `+0.56 °C`) under excess-salt stomatal closure.
- **SCD30 Relative Humidity (`SCD30_Hum_pct`)**: Conserved water-vapour partial pressure $e_a = (\text{RH}_{\text{BME}}/100)\,e_s(T_{\text{BME}})$ re-evaluated at $e_s(T_{\text{SCD30}})$ via Tetens' psychrometric equation, coupled with negatively correlated bivariate `OU` innovations ($\rho = -0.45$) and suppressed canopy boundary-layer transpiration under NaCl stress.
- **SCD30 $\mathrm{CO_2}$ (`SCD30_CO2_ppm`)**: Separation of **latent room/canopy air-mass $\mathrm{CO_2}$** $C_{\text{true}}(t)$ from **NDIR optical readout noise** $\eta_t$:
  $$\frac{dC_{\text{true}}}{dt} = R_{\text{dark}}(T_{\text{SCD30}}, \text{Soil}) - P_{\text{photo}}(\text{Lux}, S_{\text{NaCl}}) - k_{\text{vent}}\bigl(C_{\text{true}} - C_{\text{bg}}(t)\bigr) + \sigma_{\text{eddy}}\,\xi_t$$
  with heavy-tailed Student-$t$ ($\nu = 6$) `AR(1)` optical measurement noise $\eta_t$ matched to `Node B`'s short-term step standard deviation (`~8.15 ppm`), and uncompensated NDIR barometric sensitivity (`0.13% / hPa`).
- **Exact Timestamp Alignment (`reports/alignment_audit_table.csv`)**: All `35,856` non-empty experimental timestamps across `session_001`, `003`, `004`, `005`, `006`, `007`, and `009` achieved `0` unaligned timestamps and `0` missing synthetic SCD30 readings, using exact step-size-aware discretization $\Delta t_i = \text{Elapsed\_s}_i - \text{Elapsed\_s}_{i-1}$ across irregular intervals (`session_007` median `73 s`).

---

## 4. Quantitative Validation Summary (Phase 8)

### 4.1 Distributional Comparison (`reports/statistical_comparison_table.csv`)

| Dataset Cohort | Parameter | Count | Mean | Median | Std | P25 | P75 | P95 | Min–Max |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Ref Node B (cal)** | `CO2_ppm` | 43,784 | 683.62 | 650.05 | 196.13 | 534.85 | 780.85 | 1,063.79 | 18.97–1,300.92 |
| **Ref Node A (raw)** | `CO2_ppm` | 37,781 | 562.85 | 518.73 | 181.00 | 445.64 | 681.29 | 868.42 | 175.30–8,750.36 |
| **Aligned Healthy (`001–007`)** | `CO2_ppm` | 26,692 | 595.92 | 529.73 | 160.73 | 452.86 | 745.76 | 861.76 | 398.00–951.06 |
| **Aligned Unhealthy (`009`)** | `CO2_ppm` | 9,164 | 825.06 | 894.95 | 153.85 | 686.12 | 962.42 | 993.06 | 520.31–1,038.22 |
| **Extended Healthy (`14d`)** | `CO2_ppm` | 112,997 | 655.68 | 591.22 | 213.86 | 442.22 | 890.90 | 962.68 | 398.00–1,034.72 |
| **Extended Salted (`8d`)** | `CO2_ppm` | 64,768 | 764.28 | 753.90 | 124.20 | 651.03 | 874.46 | 978.18 | 518.27–1,053.74 |
| **Ref Node B** | `Temp_C` | 43,784 | 25.01 | 24.60 | 1.13 | 24.21 | 25.21 | 27.47 | 23.53–29.22 |
| **Extended Healthy (`14d`)** | `Temp_C` | 112,997 | 25.11 | 25.07 | 0.95 | 24.46 | 25.76 | 26.73 | 22.75–30.28 |
| **Extended Salted (`8d`)** | `Temp_C` | 64,768 | 24.52 | 24.61 | 1.05 | 23.51 | 25.26 | 26.48 | 22.66–27.40 |
| **Ref Node B** | `Hum_pct` | 43,784 | 57.42 | 55.70 | 7.20 | 52.56 | 60.76 | 71.18 | 44.51–76.04 |
| **Extended Healthy (`14d`)** | `Hum_pct` | 112,997 | 62.70 | 62.38 | 5.73 | 58.51 | 66.78 | 72.42 | 44.57–86.00 |
| **Extended Salted (`8d`)** | `Hum_pct` | 64,768 | 52.00 | 51.63 | 8.00 | 46.16 | 57.00 | 65.86 | 36.00–83.16 |

### 4.2 Temporal Continuity, Step Noise & Diurnal Salinity Progression

- **Short-Term Step Noise**: Consecutive-step standard deviations (`dCO2 = 8.11 ppm` in `14d Healthy`, `8.18 ppm` in `8d Salted`; `dTemp = 0.023 °C`; `dRH = 0.14–0.15 %`) match `Ref Node B` (`8.19 ppm`, `0.024 °C`, `0.108 %`) with zero flatline windows and zero unphysical `<390 ppm` or breath-spike artifacts.
- **Autocorrelation Structure**: Lag-1 (`~10 s`) autocorrelation is `0.9993` (`14d Healthy`) and `0.9978` (`8d Salted`) vs `0.9983` in `Ref Node B`, with clear 12-hour day–night anti-correlation (`-0.78`) and 24-hour diurnal recurrence (`+0.85`).
- **24-Hour $\mathrm{CO_2}$ Amplitude Attenuation under Excess Salt (`reports/daily_co2_amplitude_table.csv`)**:
  - **Healthy Tomato (Days 1–14)**: Sustains vigorous daytime photosynthetic drawdown to `~410–416 ppm` and nocturnal accumulation to `~937–1,006 ppm` (`P95 - P05` amplitude `506–592 ppm` across standard photoperiod days; `230.84 ppm` on Day 3 reflects continuous experimental lamp illumination during `session_006`).
  - **Excess-Salted Tomato (Days 1–8)**: Exhibits progressive two-phase NaCl stomatal closure — daily `P95 - P05` $\mathrm{CO_2}$ amplitude attenuates by **49.8%** from `427.18 ppm` on Day 1 (`trough 564.95 ppm`) down to `214.42 ppm` on Day 8 (`trough 613.29 ppm`, `peak 827.71 ppm`).

---

## 5. Research Integrity, Limitations & ML Usage Rules (Phase 9)

1. **Synthetic Data Is Not Experimental Observation**: Every generated column and extended row is explicitly flagged via `scd30_provenance` and `row_provenance`. Statistical similarity and physical coupling do **not** prove experimental equivalence to an in-situ NDIR sensor.
2. **Physiological Prior Disclosure**: In `unhealthy_salted_tomato_8d_integrated.csv`, the progressive attenuation of daytime $\mathrm{CO_2}$ drawdown is an explicit mechanistic prior based on tomato NaCl stomatal physiology — it must **never** be cited as independent empirical proof that tomato salinity stress was experimentally measured by an SCD30 sensor.
3. **Strict Machine Learning Split Hygiene**:
   - Never place rows with `row_provenance != "experimental_sensors_synthetic_scd30"` into real-world held-out **validation or test splits**.
   - When evaluating real hardware deployment performance, evaluate models strictly on experimentally measured channels (`BME688`, `DS18B20`, `BH1750`, `MQ2`, `Soil`) or treat synthetic `SCD30_*` channels strictly as domain-informed simulation/augmentation features with ablation benchmarks reporting performance with vs. without synthetic SCD30 inputs.
4. **Hardware Recommendations for Future Physical SCD30 Deployment**:
   - Pass live `BME688 Pressure_hPa` to `scd30.startPeriodicMeasurement(pressure_mbar)` on the ESP32 I²C bus to prevent altitude/weather NDIR bias (`~948 hPa` station pressure).
   - Disable SCD30 Automatic Self-Calibration (`ASC`) when operating inside sealed or semi-enclosed plant chambers whose nocturnal/daytime floor remains above `400 ppm` (preventing the sub-`350 ppm` shift observed in `sensor_data_nodeA.csv`), and use Forced Recalibration (`FRC`) in fresh outdoor air instead.
