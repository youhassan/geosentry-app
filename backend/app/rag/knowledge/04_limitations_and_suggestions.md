# Known limitations of the current results and suggestions to improve them

## L1 – Resolution 80 m: buildings share radar pixels
- looks = 20x4 gives ≈80 m pixels. Every building has exactly one pixel; 424 buildings use only 54 pixels.
  Buildings that share a pixel have identical numbers. Results describe ground motion AT the building location,
  not the building itself.
- "Direct Hit" only means the 80 m pixel centre is within 15 m of the footprint; the value is still an 80 m average.
- Tilt features (diff_tilt, tilt_gradient, vel_std_internal) are always 0.
- Suggestion: resubmit HyP3 jobs with looks = "10x2" (≈40 m) or "5x1" (≈20 m); then compute differential
  settlement and angular distortion per building.

## L2 – Clusters processed separately (different references)
- Each cluster has its own MintPy run, reference pixel and reference date (see snapshot). Velocities of different clusters are not on exactly the same reference, yet one model is trained
  on all of them.
- Suggestion: run MintPy once over one large area containing all clusters with one manually chosen stable
  reference (mintpy.reference.lalo) outside the subsidence area.

## L3 – Deramp and velocity export
- mintpy.deramp = linear on a ~6 km window can remove part of a broad subsidence bowl.
- In 02c the time series is exported from timeseries.h5 (before corrections) while Mean_Velocity_mm_yr comes from
  velocity.h5 (after corrections). For cluster 14 the two differ by ≈6 mm/yr (vel_mean_mm_yr even shows positive
  values). The models use trend_vel_mm_yr (from the time series), which is consistent.
- Suggestion: set deramp = no, choose a stable reference, export time series and velocity from the same file.

## L4 – Rules dominate the tiers
- In the 2015–2020 results 130 of 197 P1/P2 buildings were high only because of severe_physical, and
  91 % of cluster 12 was P1/P2 because the whole area moved ≈10 mm/yr, while their neighbourhood
  z-scores were ≈0 (uniform motion). Uniform subsidence is usually less damaging than differential settlement.
- Thresholds (−5, −8, −9, −10 mm/yr, 0.35) are team choices; justify them or present them as assumptions.

## L5 – Few independent samples and no labels
- 54 independent pixels (was 10). Unsupervised scores rank "unusual" pixels, they are not damage probabilities.
- contamination = 0.25 forces about a quarter of the pixels to be called anomalies.

## L6 – LOS, not vertical
- One ascending track only. Values are LOS. Using ascending 39 + descending 46 would allow vertical/east-west decomposition.

## L7 – Forecast caveats
- See the caveats in knowledge/00_current_snapshot (forecast summary) and knowledge/05_forecasting.md.
- Suggestions: horizon-dependent intervals, seasonal ETS/SARIMA, rename "Active Accelerating Hazard" to "Active Subsidence",
  report 6-month results as the main number, rolling-origin backtests.

## L8 – Data choice
- The AOI was chosen from ALOS 2006–2011 (UD.geo.tif) but analysed with Sentinel-1 from 2015 onwards.
  Morishita's Sentinel-1 LiCSBAS dataset for 2014–2020 (Zenodo record 4243151, Kanto files 131_Kanto_…) can be used
  to choose AOIs from the same period.

## L9 – Satellite data gap December 2021 – May 2025 (most important weakness of the current results)
- No images were used in this period, and pairs are limited to 48 days, so no interferogram connects the two parts. The movement
  during the gap is not measured; the time series simply continues at almost the same level.
- Effect: long-term velocity, total displacement, and therefore the tiers, are pulled towards "stable". The drop in P1/P2 after the
  update must not be presented as proof that the ground stabilised.
- The forecasting script handles the gap (it trains only on the images after it); the anomaly script and the feature script do not.
- The team README explains the gap by the Sentinel-1B failure (Dec 2021) until Sentinel-1C. Sentinel-1A kept flying in that
  period, so it is worth checking in the ASF catalogue whether images on other tracks exist.
- Suggestions: per-era velocities and tiers; risk from the after-gap part; never quote total displacement across the gap;
  bridge it with another track, long-interval pairs, GNSS or levelling.

## L10 – Results changed between processing runs
- For the same buildings and the same period (2015–2020), velocities of the old and new MintPy runs hardly agree in ranking within a cluster
  (correlations about 0.3, −0.3 and 0.0 for clusters 7, 12, 14) and are shifted by up to ≈4 mm/yr. The automatic reference
  point/date and the network changed. Fix one stable reference point (mintpy.reference.lalo) so results are repeatable.

## Validation ideas
- GNSS (GEONET) stations and Chiba prefecture levelling data for Kujukuri.
- Compare with ALOS 2006–2011: are the same places still sinking?
- Field or Google Street View check of the highest-ranked buildings.
