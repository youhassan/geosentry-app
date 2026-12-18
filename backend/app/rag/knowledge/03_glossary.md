# Glossary (English – Arabic)

- SAR (Synthetic Aperture Radar) – رادار: the satellite sends microwave pulses and records the echo; works day/night and through clouds.
- Sentinel-1 – القمر الأوروبي للرادار: C-band (≈5.5 cm wavelength), 12-day repeat per satellite (6 days with two).
- SLC (Single Look Complex): raw radar product that keeps the phase; needed for InSAR.
- InSAR – التداخل الراداري: compares the phase of two radar images of the same place to measure ground motion of mm–cm.
- Interferogram: the phase difference between two dates.
- Unwrapping: converting the wrapped phase (0–2π) into continuous displacement.
- SBAS (Small BAseline Subset): many interferograms between close dates, inverted together into a time series per pixel.
  The "PS" points in this project are SBAS pixels (≈80 m), not Persistent Scatterers.
- PS-InSAR (Persistent Scatterers): a different technique that follows single strong reflectors (often a part of a
  building) at full resolution; it can resolve individual buildings. Not used here.
- Multilooking / looks (20x4): averaging pixels to reduce noise; 20x4 gives ≈80 m pixels.
- Coherence – التماسك: 0–1 reliability of the phase; low over water and vegetation.
- Temporal coherence: how well a pixel's time series fits the network inversion (MintPy).
- LOS (Line Of Sight) – اتجاه نظر القمر: InSAR measures motion along the slanted look direction, not purely vertical.
  Negative LOS usually means subsidence but east–west motion also contributes.
- Reference point / reference date – نقطة/تاريخ المرجع: all values are relative to one pixel and one date (value 0).
- Deramp: removing a linear/quadratic plane from each date; it can also remove part of a broad real subsidence bowl.
- HyP3: NASA ASF cloud service that makes interferograms on demand.
- MintPy: open-source Python package for InSAR time-series analysis.
- ALOS: Japanese L-band radar satellite (data 2006–2011 in this project's AOI raster UD.geo.tif).
- STL decomposition: splits a series into trend + seasonal + residual.
- CUSUM: cumulative-sum change-point detector; flags the date where the mean step changes.
- Isolation Forest: anomaly detector; anomalies are isolated with few random splits.
- LOF (Local Outlier Factor): anomaly detector comparing local density with neighbours.
- RobustScaler: scales features with median and IQR, robust to outliers.
- Silhouette score: −1 to 1, how well two groups separate (>0.3 decent, >0.5 good).
- Ridge regression: linear regression with an L2 penalty.
- Differential settlement / angular distortion (β) – الهبوط المتفاوت: β = |Dmax − Dmin| / L between two points of a building.
  Damage criteria in geotechnics (Skempton & MacDonald 1956, Bjerrum 1963, Boscardin & Cording 1989) are based on it;
  commonly quoted limits are about 1/500 (safe limit), 1/300 (cracking), 1/150 (structural damage).
  It needs ≥ 2 measurement points per building, which this project does not have at 80 m.
- Kujukuri (九十九里): coastal plain in Chiba with subsidence from natural-gas-in-groundwater extraction since the 1960s.
