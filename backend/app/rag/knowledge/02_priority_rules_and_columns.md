# Priority tiers (P1–P4) and the meaning of every output column

## How a building gets its tier (assign_priority in multi_cluster_anomely.py)
- direct_hit = join_type == "buffer" AND min_dist_m ≤ 15
- subsiding = trend_vel_mm_yr ≤ −5 OR vel_last_120d_mm_yr ≤ −8
- severe_physical = trend_vel_mm_yr ≤ −9 OR vel_last_120d_mm_yr ≤ −10
- high_risk_model = final_risk_score ≥ 0.35 OR severe_physical
- P1 – Critical (Direct Hit): high_risk_model AND subsiding AND direct_hit
- P2 – High (Fallback Zone): high_risk_model AND subsiding AND NOT direct_hit
- P3 – Watchlist: (not P1/P2) AND (subsiding OR cusum_alert)
- P4 – Normal: everything else
- Important: because severe_physical is OR-ed into high_risk_model, a building can be P1/P2 even when the anomaly
  model gives it a low score. In the final CSV 130 of the 197 P1/P2 buildings have final_risk_score < 0.35,
  i.e. they are high only because of the speed rule. In cluster 12 almost every building is P1/P2 for this reason.
- The thresholds −5, −8, −9, −10 mm/yr and 0.35 are choices of the team, not taken from an engineering code.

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
- vel_last_120d_mm_yr: velocity over the last 120 days of the record (late 2020)
- vel_delta_120d_mm_yr: last-120-day velocity minus the earlier baseline velocity (negative = sped up downward)
- net_disp_mm: last value minus first value of the curve (total movement 2015–2020)
- neighborhood_z_score: how different the building's velocity is from buildings within 150 m
  (very negative = sinking faster than neighbours; ≈0 = moving like its neighbours)
- cusum_ratio: CUSUM statistic / threshold; > 1 means a change point was detected
- cusum_alert / changepoint_date: whether and when the downward change point happened
- score_weighted: weighted Isolation Forest score (0–1)
- lof_score: Local Outlier Factor score (0–1)
- final_risk_score: 0.6 × score_weighted + 0.4 × lof_score (0–1). An anomaly score, NOT a damage probability.

## Columns only in cluster14_final_master_report.csv (forecast, cluster 14)
- forecast_6m_delta_mm / forecast_12m_delta_mm: predicted change in the next 6 / 12 months (mm)
- projected_end2021_net_mm: predicted total displacement at the end of 2021 relative to the first date
- end_2020_residual_mm: actual minus predicted at the last 2020 date in the back-test (negative = sank more than expected)
- late_2020_breach_95ci: True when one of the last 3 dates fell below the 95 % prediction band
- status_2021: Active Accelerating Hazard / Historical Settlement – Stabilized / Watchlist / Normal
