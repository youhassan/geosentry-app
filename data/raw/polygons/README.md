# Building Footprint Polygons

Place building footprint files (`*.geojson` or `*.gpkg`) here so `backend/scripts/prepare_data.py` upgrades buildings from centroid `Point` markers to real `Polygon` outlines on the map.

Requirements:
- Each polygon feature must include a `building_id` property matching the IDs in `all_clusters_final_ranked_buildings.csv` (for example, `KJ14_00076`).
- Geometry should be in WGS84 (`EPSG:4326`) `Polygon` or `MultiPolygon`.
- For `.gpkg` files, `geopandas` must be installed in your Python environment; `.geojson` files work out of the box with no extra packages.
