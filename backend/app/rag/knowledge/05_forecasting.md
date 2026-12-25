# 12-month forecast – method and caveats

Script: `InSAR-Subsidence-ML/src/ts_forecasting.py`. Results and exact test dates: knowledge/00_current_snapshot.

## Method
1. Finds holes longer than 180 days in the image dates and models only the images after the last hole (if there are at least 18).
2. Backtest: trains on the first 80 % of those dates and tests on the rest. (README and params.yaml still say 86 %/14 %; the code uses 80 %.)
3. Five candidate models per radar point:
   - 1_Linear_Harmonic: Ridge on t + annual + semi-annual sine/cosine
   - 2_AutoKnot_Piecewise: same + one automatically found change of slope (detected_knot_yr)
   - 3_Smooth_BSpline: spline trend + seasonal terms
   - 4_Holt_Damped_ETS: exponential smoothing with damped trend (no seasonality)
   - 5_ARIMA_Momentum: ARIMA(1,1,1) (no seasonality)
4. Lowest test RMSE wins and is refit on the whole modelled era.
5. Forecast 30 steps × 12 days = 12 months after the last image; the 6-month value is step 15.
6. 95 % band = forecast ± 1.96 × std of in-sample residuals (constant width).

## forecast_status per building
- Active Accelerating Hazard (Urgent Monitoring): P1/P2 AND (recent breach OR 12-month forecast ≤ −5 mm OR trend_vel ≤ −8 mm/yr)
- Historical Settlement – Stabilized (Inspect Cracks): P1/P2 without the above
- Watchlist: P3, or 12-month forecast ≤ −4 mm
- Normal / Stable: the rest
- Because "Active" requires P1/P2, a building with a strong predicted drop but tier P3/P4 is only "Watchlist".

## Why 12 months (team's reasoning)
It covers one full summer and winter. Accuracy drops with the horizon: 6 months is safer. The backtest is much shorter than 12 months.

## Earlier version (2015–2020 data, forecast for 2021)
Median RMSE 3.3 mm; 180 buildings Active, 17 Stabilized, 76 Watchlist, 151 Normal. Outdated, only for comparison.
