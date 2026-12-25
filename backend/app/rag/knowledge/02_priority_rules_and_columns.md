# Priority tiers (P1–P4) and the meaning of every output column

## How a building gets its tier (assign_priority in the anomaly script)
- The thresholds in force right now are listed in knowledge/00_current_snapshot ("Tier rules in the current script").
- direct_hit = join_type == "buffer" AND min_dist_m ≤ limit (15 m at first, 20 m since 2026-12-19). Note: the spatial join itself uses a
  15 m buffer, so no "buffer" building is farther than 15 m and the change to 20 m has no effect on the tiers.
- subsiding = long-term velocity OR last-120-day velocity below its limit
- severe_physical = same two velocities below stricter limits
- high_risk_model = final_risk_score ≥ limit OR severe_physical
- P1 – Critical (Direct Hit): high_risk_model AND subsiding AND direct_hit
- P2 – High (Fallback Zone): high_risk_model AND subsiding AND NOT direct_hit
- P3 – Watchlist: (not P1/P2) AND (subsiding OR cusum_alert)
- P4 – Normal: everything else
- Because severe_physical is OR-ed into high_risk_model, a building can be P1/P2 even when the anomaly model scores it low.
- The thresholds are choices of the team, not taken from an engineering code.

## Columns of all_clusters_final_ranked_buildings.csv
- building_id: building ID (KJ07_ = cluster 7, KJ12_ = cluster 12, KJ14_ = cluster 14)
- cluster_id: cluster7 / cluster12 / cluster14
- ps_ids: radar pixel ID inside its cluster (numbering restarts in every cluster)
- unique_ps_id: cluster_id + ps_ids – the real unique pixel ID
- priority_code / priority_tier: 1–4 / P1–P4
- join_type: "buffer" (pixel within 15 m of the footprint) or "nearest_fallback" (nearest pixel up to 45 m)
- min_dist_m: distance from the building to its pixel (m)
- mean_coherence: quality of the pixel (0–1, higher is more reliable)
- area_m2: footprint area; centroid_lat / centroid_lon: building centre
- trend_vel_mm_yr: long-term velocity from the STL trend, line of sight (LOS), mm/yr. Negative = moving away from
  the satellite, usually subsidence.
- vel_last_120d_mm_yr: velocity over the last 120 days of the record
- vel_delta_120d_mm_yr: last-120-day velocity minus the earlier baseline velocity (negative = sped up downward)
- net_disp_mm: last value minus first value of the curve (total movement; not reliable across the 2021–2025 data gap, see L9)
- neighborhood_z_score: how different the building's velocity is from buildings within 150 m
  (very negative = sinking faster than neighbours; ≈0 = moving like its neighbours)
- cusum_ratio: CUSUM statistic / threshold; > 1 means a change point was detected
- cusum_alert / changepoint_date: whether and when the downward change point happened
- score_weighted: weighted Isolation Forest score (0–1)
- lof_score: Local Outlier Factor score (0–1)
- final_risk_score: 0.6 × score_weighted + 0.4 × lof_score (0–1). An anomaly score, NOT a damage probability.

## Forecast columns (all_clusters_master_report.csv)
- selected_model: winning model for the radar point (1_Linear_Harmonic, 2_AutoKnot_Piecewise, 3_Smooth_BSpline, 4_Holt_Damped_ETS, 5_ARIMA_Momentum)
- detected_knot_yr: years after the first date where the piecewise model found a change of slope
- backtest_rmse_mm: error of the winning model on the held-out test window (mm)
- forecast_6m_delta_mm / forecast_12m_delta_mm: predicted change in the next 6 / 12 months (mm)
- projected_12m_net_mm: predicted total displacement in 12 months relative to the first date (old name projected_end2021_net_mm)
- latest_holdout_residual_mm: actual minus predicted at the last test date; negative = sank more than expected (old name end_2020_residual_mm)
- recent_breach_95ci: True when one of the last 3 dates fell below the 95 % band (old name late_2020_breach_95ci)
- forecast_status: Active Accelerating Hazard / Historical Settlement – Stabilized / Watchlist / Normal (old name status_2021)
