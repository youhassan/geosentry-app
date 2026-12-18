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
- Each cluster has its own MintPy run, reference pixel and reference date (7: 2020-03-23, 12: 2020-02-28,
  14: 2020-04-16). Velocities of different clusters are not on exactly the same reference, yet one model is trained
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
- 130 of 197 P1/P2 buildings have final_risk_score < 0.35; they are high because of severe_physical.
  In cluster 12, 91 % of buildings are P1/P2 because the whole area sinks ≈10 mm/yr, while their neighbourhood
  z-scores are ≈0 (uniform motion). Uniform subsidence is usually less damaging than differential settlement.
- Thresholds (−5, −8, −9, −10 mm/yr, 0.35) are team choices; justify them or present them as assumptions.

## L5 – Few independent samples and no labels
- 54 independent pixels (was 10). Unsupervised scores rank "unusual" pixels, they are not damage probabilities.
- contamination = 0.25 forces about a quarter of the pixels to be called anomalies.

## L6 – LOS, not vertical
- One ascending track only. Values are LOS. Using ascending 39 + descending 46 would allow vertical/east-west decomposition.

## L7 – Forecast caveats (cluster 14)
- Hinges at 2.5 and 4.5 years were chosen after seeing the data; no simple baseline (line + annual cycle) was compared;
  the 95 % band uses only residual noise so it is too narrow for extrapolation.
- PS_00052's "late-2020 collapse" rests on the last ~4 months with ±10 mm noise; confirm before calling it a collapse.
- Suggestion: process Sentinel-1 2021 and compare with the 2021 forecast – a real out-of-sample test.

## L8 – Data choice
- The AOI was chosen from ALOS 2006–2011 (UD.geo.tif) but analysed with Sentinel-1 2015–2020.
  Morishita's Sentinel-1 LiCSBAS dataset for 2014–2020 (Zenodo record 4243151, Kanto files 131_Kanto_…) can be used
  to choose AOIs from the same period.

## Validation ideas
- GNSS (GEONET) stations and Chiba prefecture levelling data for Kujukuri.
- Compare with ALOS 2006–2011: are the same places still sinking?
- Field or Google Street View check of the highest-ranked buildings.
