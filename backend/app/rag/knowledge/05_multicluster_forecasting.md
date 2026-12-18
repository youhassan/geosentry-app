# Multi-Cluster Automatic Time-Series Forecasting (All 3 Clusters)

## Scope Upgrade
Time-series forecasting for 2021 (30 Sentinel-1 steps, 12-day cadence from 2021-01-05 to 2021-12-19) now covers **all 424 buildings across all 3 coastal Kujukuri clusters** (`cluster7`: 152 buildings, `cluster12`: 186 buildings, `cluster14`: 86 buildings) in `data/raw/forecasts/all_clusters_master_report.csv`.

## 5-Model Automatic Model Selection Tournament
Instead of fitting a single fixed knot Ridge model on one cluster, each unique radar scatterer (`unique_ps_id`) runs a temporal holdout backtest (training up to `t <= 4.75 yr`, holding out late-2020 observations `t > 4.75 yr`) across **5 candidate time-series architectures**, and automatically selects the model with the lowest holdout `backtest_rmse_mm`:

1. `1_Linear_Harmonic`: Global linear velocity trend + annual seasonal harmonic (`sin(2*pi*t)`, `cos(2*pi*t)`) fitted with Ridge regression.
2. `2_AutoKnot_Piecewise`: Piecewise linear + annual harmonic Ridge regression where the structural changepoint (`detected_knot_yr`) is searched over `[1.2, 4.3]` years and penalized slightly (`1.03x`) to prevent overfitting noise.
3. `3_Smooth_BSpline`: Smooth degree-2 B-spline trend + annual harmonic Ridge regression for gradual non-linear curvature.
4. `4_Holt_Damped_ETS`: Exponential smoothing with damped trend (`damped_trend=True`) + harmonic seasonal adjustment so short-term acceleration does not extrapolate unrealistically linearly forever.
5. `5_ARIMA_Momentum`: `ARIMA(1, 1, 1)` with trend on seasonally deseasonalized displacement residuals to capture autoregressive momentum.

## Key Forecast Output Columns
- `selected_model`: Winning model architecture on the late-2020 holdout backtest.
- `detected_knot_yr`: Optimal structural Hinge/Knot year (in years since cluster start) when `2_AutoKnot_Piecewise` is evaluated.
- `backtest_rmse_mm`: Holdout Root Mean Squared Error (mm) on late-2020 observations.
- `forecast_6m_delta_mm` and `forecast_12m_delta_mm`: Expected additional LOS displacement change over 6 and 12 months in 2021.
- `projected_end2021_net_mm`: Projected cumulative net LOS displacement by end of 2021.
- `late_2020_breach_95ci`: Boolean flag indicating whether observed late-2020 points dropped below the lower 95% confidence band (an active unmodeled acceleration alert).
- `status_2021`: Combined 2021 operational status (`CRITICAL: Active Subsidence / Breach`, `HIGH: Severe Historical Settlement (Stabilized)`, `MODERATE: Ongoing Mild Subsidence`, or `STABLE`).
