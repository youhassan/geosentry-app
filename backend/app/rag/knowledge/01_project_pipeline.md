# GeoSentry Kujukuri – full project pipeline (data source → preprocessing → models → outputs)

Current numbers (dates, tiers, velocities, forecast) are in knowledge/00_current_snapshot, written from the live data.
Two team repositories: MaramZamel123/geoSentry (radar processing, stages 1-7) and Bassant120240302/InSAR-Subsidence-ML
(anomaly detection and forecasting, stage 8). This assistant follows both automatically (github_sync.py).

## Goal
Find buildings in Kujukuri (Chiba prefecture, Japan) that sit on ground that is subsiding, rank them by risk,
and forecast the ground motion. Kujukuri subsides mainly because natural gas dissolved in groundwater has been
extracted since the 1960s.

## Stage 1 – Choosing the area (AOI selection) – script 01a_inspect_and_detect_aoi.py
- Input: `UD.geo.tif` from the Zenodo dataset of Morishita et al. (2023) "Nationwide urban ground deformation in Japan
  for 15 years detected by ALOS, Sentinel-1, and LiCSBAS". This raster is the vertical (UD) velocity in mm/yr from the
  **ALOS** satellite for **2006–2011**, about 30 m pixels. It is NOT Sentinel-1 data.
- The script cuts the broad Kujukuri box (140.0–140.6 E, 35.3–35.8 N), keeps pixels with velocity < −5 mm/yr,
  groups touching pixels into clusters (scipy ndimage.label) and lists the 15 largest clusters.
- The team checked the cluster centres in Google Earth and kept clusters with buildings: cluster 14 first, later
  cluster 7 and cluster 12 as well.
- Note: the AOI was chosen from 2006–2011 subsidence, while the analysis uses Sentinel-1 data from 2015 onwards.

## Stage 2 – Building footprints – script 01b_prepare_footprints.py
- Footprints were extracted with the Mapflow plug-in in QGIS (an AI model) and corrected by hand.
- Cleaning: make_valid, explode multipolygons, reproject to WGS84, clip to the AOI, drop polygons < 10 m²,
  compute area_m2, perimeter_m, rectangularity, centroid, and assign IDs (KJ14_00001 …, KJ07_…, KJ12_…).
- Result: 86 buildings in cluster 14, 152 in cluster 7, 186 in cluster 12 (424 in total).

## Stage 3 – Sentinel-1 search – script 01c_query_sentinel1_asf.py
- asf_search over ASF (NASA) for Sentinel-1 IW SLC scenes covering the AOI, 2014–2020.
- For cluster 14: 578 scenes on three tracks (ascending 39: 275, descending 46: 156, ascending 141: 147).
  Ascending path 141 was used: 147 unique dates from 2015-05-07 to 2020-12-24 in the first study.
- Automation (geoSentry/scripts/run_automation_pipeline.py + GitHub Actions): every 3 months (1 Jan, Apr, Jul, Oct) new images are
  searched and submitted to HyP3, then processed with MintPy. The record now continues after 2020, with a hole between
  December 2021 and May 2025 (see L9 and the snapshot).

## Stage 4 – Interferograms with ASF HyP3 – scripts 02a_submit_hyp3_insar.py, 02b_download_hyp3.py
- Sentinel-1 *bursts* covering the AOI were selected. An SBAS network was built: each date paired with the next
  3 dates when the time gap is 6–48 days.
- Jobs were submitted to HyP3 (INSAR_ISCE_BURST) with `looks="20x4"` → about **80 m** pixels.
- HyP3 co-registers, forms the interferogram, unwraps the phase and geocodes; outputs are GeoTIFFs
  (unw_phase, corr, dem, incidence angle, water mask). 02b downloads and unzips them.

## Stage 5 – Time series with MintPy – script 02c_run_mintpy.py
- MintPy smallbaselineApp inverts the network into a displacement time series per pixel.
- Settings: subset ±0.03° around the AOI, reference pixel chosen automatically (min coherence 0.85),
  coherence-based network (min 0.45), min temporal coherence 0.65, topographic residual correction ON,
  tropospheric correction OFF, **deramp = linear**.
- Export: every pixel with temporal coherence ≥ 0.65 inside the AOI → a table with Lat, Lon, Coherence,
  Mean_Velocity_mm_yr and one column per date `d_YYYYMMDD` in mm (cluster 14: 78 pixels).
- Each cluster was processed in a SEPARATE MintPy run, so each has its own reference pixel and reference date
  (the date where all values are 0; current dates are in the snapshot). They changed when new images were added.

## Stage 6 – Linking pixels to buildings – script 03a_spatial_join.py
- Pixels with coherence ≥ 0.65; each building takes the pixels within a 15 m buffer ("buffer" join);
  if none, the nearest pixel up to 45 m ("nearest_fallback"); several pixels are averaged with coherence weights.
- In practice every building got exactly one pixel (ps_count = 1), and many buildings share the same pixel.

## Stage 7 – Features – script 03b_decompose_and_features.py
- STL decomposition (series interpolated to a 12-day grid, period 30 steps ≈ 1 year): trend + seasonal + residual.
- Features: trend velocity, velocity in the last 120/180 days vs. before, acceleration, peak 120-day velocity
  change, seasonal amplitude, residual noise, neighbourhood z-score (150 m radius), and tilt features
  (diff_tilt, tilt_gradient – always 0 because each building has only one pixel).

## Stage 8 – Models
### 8a. Anomaly detection (InSAR-Subsidence-ML/src/anomaly_detection.py; earlier name multi_cluster_anomely.py)
- One row per unique radar pixel (54 rows: cluster7 25, cluster12 19, cluster14 10) so shared pixels are not
  over-counted; 7 features: trend_vel_mm_yr, neighborhood_z_score, vel_last_120d_mm_yr, vel_delta_120d_mm_yr,
  residual_std_mm, residual_last_90d_rms_mm, cusum_ratio.
- CUSUM change-point: subtract the cluster median curve (removes common atmospheric jumps), remove the annual
  sine/cosine, then a downward CUSUM on the step differences (baseline = first 40 % of the record).
- RobustScaler → Isolation Forest (300 trees, contamination 0.25) + Local Outlier Factor (k = 10, contamination 0.25).
  ensemble score = 0.6 × IForest + 0.4 × LOF. A second Isolation Forest is trained on all 424 buildings with weights
  1/(buildings sharing the pixel); final_risk_score = 0.6 × weighted IForest + 0.4 × LOF.
- Unsupervised: there are NO labels (no damage records), the model learns what "normal" looks like.
- Evaluation of the 2015–2020 version: silhouette 0.227, IForest–LOF agreement 92.6 %, rank agreement 0.804.
  README of the current version: agreement 85.2 %, rank agreement 0.903.
- The ML repo re-runs everything on the 1st of every month from the newest geoSentry CSVs.

### 8b. First forecasting version, outdated (ts_forecasting_seminar.ipynb – cluster 14 only, 2015–2020 data)
- Per radar pixel, Ridge regression on time features: t, two hinges (2.5 and 4.5 years after start),
  annual and semi-annual sine/cosine.
- Back-test: train on the first 127 dates (to April 2020), test on the last 20 (May–Dec 2020): RMSE 3.4–9.1 mm.
  PS_00052 and PS_00053 fell below the 95 % band at the end of 2020.
- Forecast for 2021 (30 steps of 12 days) and a 2021 status per building (cluster14_final_master_report.csv).

### 8c. Multi-cluster forecasting (InSAR-Subsidence-ML/src/ts_forecasting.py – ALL clusters, current)
- Per radar point, 5 candidate models compete on a held-out test window; the lowest RMSE wins and forecasts 12 months.
  Details and caveats: knowledge/05_forecasting.md; results: knowledge/00_current_snapshot.

## Outputs (InSAR-Subsidence-ML repository)
- `data/processed/all_clusters_final_ranked_buildings.csv` (424 buildings, ranking and tiers)
- `data/processed/all_clusters_master_report.csv` (ranking + forecast + forecast_status)
- `data/processed/all_clusters_qgis.geojson`, `all_clusters_qgis_with_forecast.geojson` (points for QGIS)
- `models/insar_multi_cluster_model.joblib` (scaler + Isolation Forest + feature list)
- `reports/figures/*.png`

## History of the results
- 2015–2020 version (147 dates): P1 42, P2 155, P3 76, P4 151 (script); 14/53/206/151 in the older notebook, before the
  severe_physical rule was added. Direct-hit distance was 15 m.
- Later version (2015–2026 record): direct-hit distance raised to 20 m, record extended, gap-aware forecasting. Far fewer P1/P2.
  Why: see L9.
