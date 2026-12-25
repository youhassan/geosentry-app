"""Standardize raw multi-cluster InSAR, feature, forecast, and footprint data.

Reads raw files from ``data/raw/`` and produces clean, frontend- and API-ready
JSON / GeoJSON artifacts under ``data/processed/``:
  - ``data/processed/clusters.json``
  - ``data/processed/buildings.geojson``
  - ``data/processed/timeseries/{cluster_id}.json``

Uses only the Python standard library by default (optional ``geopandas`` is
imported only if ``.gpkg`` footprint files are present in ``data/raw/polygons``).
"""

from __future__ import annotations

import csv
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
TS_OUT_DIR = PROCESSED_DIR / "timeseries"

NULL_TOKENS = {"", "none", "null", "nan", "na"}

MODEL_LABELS = {
    "1_Linear_Harmonic": "Linear Harmonic",
    "2_AutoKnot_Piecewise": "Auto-Knot Piecewise",
    "3_Smooth_BSpline": "Smooth B-Spline",
    "4_Holt_Damped_ETS": "Holt Damped ETS",
    "5_ARIMA_Momentum": "ARIMA Momentum",
}


def format_model_name(raw_name: str | None) -> str | None:
    if not raw_name:
        return None
    return MODEL_LABELS.get(raw_name, raw_name)


def parse_str(val: Any) -> str | None:
    """Return a trimmed string, or None for empty/null-like tokens."""
    if val is None:
        return None
    text = str(val).strip()
    if text.lower() in NULL_TOKENS:
        return None
    return text


def parse_float(val: Any) -> float | None:
    """Parse a finite float, returning None for missing or non-finite values."""
    text = parse_str(val)
    if text is None:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def parse_int(val: Any) -> int | None:
    """Parse an integer (including integer-like floats), or None."""
    num = parse_float(val)
    return int(round(num)) if num is not None else None


def parse_bool(val: Any) -> bool | None:
    """Parse a boolean string ('True'/'False'), or None."""
    text = parse_str(val)
    if text is None:
        return None
    low = text.lower()
    if low in {"true", "1", "yes"}:
        return True
    if low in {"false", "0", "no"}:
        return False
    return None


def format_cluster_name(cluster_id: str) -> str:
    """Turn 'cluster14' into 'Kujukuri — Cluster 14'."""
    match = re.match(r"^cluster(\d+)$", cluster_id.strip(), re.IGNORECASE)
    if match:
        return f"Kujukuri — Cluster {match.group(1)}"
    return cluster_id.replace("_", " ").title()


def cluster_sort_key(cluster_id: str) -> tuple[int, str]:
    """Sort clusters numerically when they follow 'cluster<N>'."""
    match = re.search(r"(\d+)$", cluster_id)
    return (int(match.group(1)), cluster_id) if match else (999999, cluster_id)


def load_csv_by_id(path: Path, key_col: str = "building_id") -> dict[str, dict[str, str]]:
    """Load a CSV file into a dict keyed by ``key_col``."""
    records: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            bid = parse_str(row.get(key_col))
            if bid:
                records[bid] = row
    return records


def load_feature_enrichments() -> dict[str, dict[str, str]]:
    """Load all building_features_*.csv files keyed by building_id."""
    features: dict[str, dict[str, str]] = {}
    feature_dir = RAW_DIR / "multi_cluster_anomely" / "data"
    if not feature_dir.exists():
        return features
    for csv_path in sorted(feature_dir.glob("building_features_*.csv")):
        features.update(load_csv_by_id(csv_path))
    return features


def load_forecast_reports() -> dict[str, dict[str, str]]:
    """Load forecast master report CSVs from Seminar_model_ts/ and forecasts/."""
    forecasts: dict[str, dict[str, str]] = {}
    candidate_dirs = [RAW_DIR / "Seminar_model_ts", RAW_DIR / "forecasts"]
    for folder in candidate_dirs:
        if not folder.exists():
            continue
        for csv_path in sorted(folder.glob("*_master_report.csv")):
            forecasts.update(load_csv_by_id(csv_path))
    return forecasts


def load_forecast_curves() -> dict[str, list[dict[str, Any]]]:
    """Load future forecast curve points keyed by unique_ps_id or building_id."""
    curves: dict[str, list[dict[str, Any]]] = {}
    fc_dir = RAW_DIR / "forecasts"
    if not fc_dir.exists():
        return curves
    for csv_path in sorted(fc_dir.glob("*_forecast_curves.csv")):
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = parse_str(row.get("building_id")) or parse_str(
                    row.get("unique_ps_id")
                )
                iso_date = parse_str(row.get("date"))
                pred = parse_float(row.get("predicted_mm"))
                if not key or not iso_date or pred is None:
                    continue
                curves.setdefault(key, []).append(
                    {
                        "date": iso_date,
                        "predicted_mm": pred,
                        "lower_95_mm": parse_float(row.get("lower_95_mm")),
                        "upper_95_mm": parse_float(row.get("upper_95_mm")),
                    }
                )
    return curves


def load_polygon_geometries() -> dict[str, dict[str, Any]]:
    """Load optional Polygon/MultiPolygon geometries keyed by building_id."""
    polygons: dict[str, dict[str, Any]] = {}
    poly_dir = RAW_DIR / "polygons"
    if not poly_dir.exists():
        return polygons

    for geojson_path in sorted(poly_dir.glob("*.geojson")):
        data = json.loads(geojson_path.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            bid = parse_str(props.get("building_id"))
            if bid and geom.get("type") in {"Polygon", "MultiPolygon"}:
                polygons[bid] = geom

    gpkg_files = sorted(poly_dir.glob("*.gpkg"))
    if gpkg_files:
        try:
            import geopandas as gpd  # type: ignore

            for gpkg_path in gpkg_files:
                gdf = gpd.read_file(gpkg_path)
                if gdf.crs and gdf.crs.to_epsg() != 4326:
                    gdf = gdf.to_crs(epsg=4326)
                geojson_obj = json.loads(gdf.to_json())
                for feat in geojson_obj.get("features", []):
                    props = feat.get("properties") or {}
                    geom = feat.get("geometry") or {}
                    bid = parse_str(props.get("building_id"))
                    if bid and geom.get("type") in {"Polygon", "MultiPolygon"}:
                        polygons[bid] = geom
        except ImportError:
            print(
                "[WARN] Found .gpkg file(s) in data/raw/polygons/, but geopandas is not installed. "
                "Export to .geojson or install geopandas to load .gpkg footprints."
            )

    return polygons


def classify_hazard(
    priority_tier: str | None,
    forecast_row: dict[str, str] | None,
) -> tuple[bool, str, str, str, str, str | None]:
    """Map forecast or anomaly priority fields to standardized hazard attributes.

    Returns:
        (has_forecast, status_source, hazard_level, hazard_label,
         recommended_action, selected_model)
    """
    forecast_status = None
    if forecast_row:
        forecast_status = parse_str(
            forecast_row.get("hazard_status")
            or forecast_row.get("forecast_status")
            or forecast_row.get("status_2021")
        )

    if forecast_status:
        low = forecast_status.lower()
        if "active accelerating" in low:
            level = "critical"
            action = "Urgent structural monitoring and on-site engineering inspection"
        elif "historical settlement" in low or "stabilized" in low:
            level = "elevated"
            action = (
                "Inspect walls and foundation for historical cracks "
                "(no active acceleration)"
            )
        elif "watchlist" in low:
            level = "watchlist"
            action = "Periodic radar monitoring for emerging subsidence drift"
        else:
            level = "normal"
            action = "Routine monitoring only — stable within seasonal bounds"

        raw_model = (
            parse_str(forecast_row.get("selected_model"))
            or "Harmonic Piecewise Ridge"
        )
        selected_model = format_model_name(raw_model)
        return True, "forecast", level, forecast_status, action, selected_model

    tier = priority_tier or "P4 - Normal"
    if tier.startswith("P1"):
        level = "critical"
        action = "Priority direct-hit radar anomaly — schedule inspection and forecast run"
    elif tier.startswith("P2"):
        level = "elevated"
        action = "High-priority fallback zone — verify nearby scatterers and monitor"
    elif tier.startswith("P3"):
        level = "watchlist"
        action = "Moderate anomaly score — keep on periodic watchlist"
    else:
        level = "normal"
        action = "Routine monitoring only — within cluster norm"

    return False, "anomaly_only", level, tier, action, None


def build_buildings_geojson(
    ranked_rows: list[dict[str, str]],
    feature_map: dict[str, dict[str, str]],
    forecast_map: dict[str, dict[str, str]],
    polygon_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Combine ranked buildings, feature enrichments, forecasts, and geometries."""
    features: list[dict[str, Any]] = []

    for row in ranked_rows:
        bid = parse_str(row.get("building_id"))
        cid = parse_str(row.get("cluster_id"))
        if not bid or not cid:
            continue

        feat_row = feature_map.get(bid, {})
        fc_row = forecast_map.get(bid)

        lat = parse_float(row.get("centroid_lat"))
        lon = parse_float(row.get("centroid_lon"))
        if lat is None or lon is None:
            continue

        poly_geom = polygon_map.get(bid)
        if poly_geom is not None:
            geometry = poly_geom
            geom_type = "Polygon"
        else:
            geometry = {"type": "Point", "coordinates": [lon, lat]}
            geom_type = "Point"

        priority_tier = parse_str(row.get("priority_tier"))
        (
            has_forecast,
            status_source,
            hazard_level,
            hazard_label,
            recommended_action,
            selected_model,
        ) = classify_hazard(priority_tier, fc_row)

        fc_6m = parse_float(fc_row.get("forecast_6m_delta_mm")) if fc_row else None
        fc_12m = parse_float(fc_row.get("forecast_12m_delta_mm")) if fc_row else None
        proj_12m = (
            parse_float(
                fc_row.get("projected_12m_net_mm")
                or fc_row.get("projected_end2021_net_mm")
            )
            if fc_row
            else None
        )
        end_resid = parse_float(fc_row.get("end_2020_residual_mm")) if fc_row else None
        late_breach = (
            parse_bool(
                fc_row.get("late_breach_95ci") or fc_row.get("late_2020_breach_95ci")
            )
            if fc_row
            else None
        )
        detected_knot_yr = (
            parse_float(fc_row.get("detected_knot_yr")) if fc_row else None
        )
        backtest_rmse_mm = (
            parse_float(fc_row.get("backtest_rmse_mm")) if fc_row else None
        )

        cusum_ratio = (
            parse_float(fc_row.get("cusum_ratio"))
            if fc_row and parse_float(fc_row.get("cusum_ratio")) is not None
            else parse_float(row.get("cusum_ratio"))
        )
        score_weighted = (
            parse_float(fc_row.get("score_weighted"))
            if fc_row and parse_float(fc_row.get("score_weighted")) is not None
            else parse_float(row.get("score_weighted"))
        )
        lof_score = (
            parse_float(fc_row.get("lof_score"))
            if fc_row and parse_float(fc_row.get("lof_score")) is not None
            else parse_float(row.get("lof_score"))
        )
        final_risk_score = (
            parse_float(fc_row.get("final_risk_score"))
            if fc_row and parse_float(fc_row.get("final_risk_score")) is not None
            else parse_float(row.get("final_risk_score"))
        )

        properties = {
            "building_id": bid,
            "cluster_id": cid,
            "cluster_name": format_cluster_name(cid),
            "ps_ids": parse_str(row.get("ps_ids")),
            "unique_ps_id": parse_str(row.get("unique_ps_id")),
            "geometry_type": geom_type,
            "centroid_lat": lat,
            "centroid_lon": lon,
            "area_m2": parse_float(row.get("area_m2")),
            "perimeter_m": parse_float(feat_row.get("perimeter_m")),
            "rectangularity": parse_float(feat_row.get("rectangularity")),
            "ps_count": parse_int(feat_row.get("ps_count")),
            "join_type": parse_str(row.get("join_type")),
            "min_dist_m": parse_float(row.get("min_dist_m")),
            "mean_coherence": parse_float(row.get("mean_coherence")),
            "min_coherence": parse_float(feat_row.get("min_coherence")),
            "vel_mean_mm_yr": parse_float(feat_row.get("vel_mean_mm_yr")),
            "trend_vel_mm_yr": parse_float(row.get("trend_vel_mm_yr")),
            "vel_last_120d_mm_yr": parse_float(row.get("vel_last_120d_mm_yr")),
            "vel_delta_120d_mm_yr": parse_float(row.get("vel_delta_120d_mm_yr")),
            "accel_full_mm_yr2": parse_float(feat_row.get("accel_full_mm_yr2")),
            "net_disp_mm": parse_float(row.get("net_disp_mm")),
            "diff_tilt_mm_yr": parse_float(feat_row.get("diff_tilt_mm_yr")),
            "seasonal_amp_mm": parse_float(feat_row.get("seasonal_amp_mm")),
            "neighborhood_z_score": parse_float(row.get("neighborhood_z_score")),
            "cusum_ratio": cusum_ratio,
            "cusum_alert": parse_bool(row.get("cusum_alert")),
            "changepoint_date": parse_str(row.get("changepoint_date")),
            "priority_code": parse_int(row.get("priority_code")),
            "priority_tier": priority_tier,
            "score_weighted": score_weighted,
            "lof_score": lof_score,
            "final_risk_score": final_risk_score,
            "has_forecast": has_forecast,
            "status_source": status_source,
            "hazard_level": hazard_level,
            "hazard_label": hazard_label,
            "recommended_action": recommended_action,
            "forecast_6m_delta_mm": fc_6m,
            "forecast_12m_delta_mm": fc_12m,
            "projected_12m_net_mm": proj_12m,
            "end_2020_residual_mm": end_resid,
            "late_breach_95ci": late_breach,
            "selected_model": selected_model,
            "detected_knot_yr": detected_knot_yr,
            "backtest_rmse_mm": backtest_rmse_mm,
        }

        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": properties,
            }
        )

    return {"type": "FeatureCollection", "features": features}


def build_cluster_timeseries(
    buildings_by_id: dict[str, dict[str, Any]],
    forecast_curves: dict[str, list[dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """Parse per-cluster timeseries CSVs and write processed JSON per cluster."""
    TS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts_dir = RAW_DIR / "multi_cluster_anomely" / "data"
    cluster_date_meta: dict[str, dict[str, Any]] = {}

    for ts_path in sorted(ts_dir.glob("building_timeseries_*.csv")):
        with ts_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            date_cols = [c for c in fieldnames if c.startswith("d_")]
            formatted_dates = [
                f"{c[2:6]}-{c[6:8]}-{c[8:10]}" for c in date_cols if len(c) == 10
            ]

            by_cluster: dict[str, dict[str, Any]] = {}
            for row in reader:
                bid = parse_str(row.get("building_id"))
                if not bid or bid not in buildings_by_id:
                    continue
                bprops = buildings_by_id[bid]
                cid = bprops["cluster_id"]

                historical = []
                for col, iso_date in zip(date_cols, formatted_dates):
                    val = parse_float(row.get(col))
                    if val is not None:
                        historical.append({"date": iso_date, "disp_mm": val})

                uid = bprops.get("unique_ps_id")
                raw_fc = (
                    forecast_curves.get(bid)
                    or (forecast_curves.get(uid) if uid else None)
                    or []
                )
                last_hist_date = historical[-1]["date"] if historical else None
                fc_series = (
                    [pt for pt in raw_fc if pt["date"] > last_hist_date]
                    if last_hist_date
                    else raw_fc
                )

                by_cluster.setdefault(cid, {})[bid] = {
                    "building_id": bid,
                    "cluster_id": cid,
                    "ps_ids": bprops.get("ps_ids") or parse_str(row.get("ps_ids")),
                    "changepoint_date": bprops.get("changepoint_date"),
                    "historical": historical,
                    "forecast": fc_series,
                }

            for cid, payload in by_cluster.items():
                out_path = TS_OUT_DIR / f"{cid}.json"
                out_path.write_text(
                    json.dumps(payload, ensure_ascii=False, allow_nan=False),
                    encoding="utf-8",
                )
                cluster_date_meta[cid] = {
                    "date_start": formatted_dates[0] if formatted_dates else None,
                    "date_end": formatted_dates[-1] if formatted_dates else None,
                    "date_count": len(formatted_dates),
                }

    return cluster_date_meta


def build_clusters_summary(
    features: list[dict[str, Any]],
    date_meta: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate cluster KPIs, bounds, geometry mode, and date ranges."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for feat in features:
        props = feat["properties"]
        grouped.setdefault(props["cluster_id"], []).append(props)

    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    clusters: list[dict[str, Any]] = []

    for cid in sorted(grouped.keys(), key=cluster_sort_key):
        items = grouped[cid]
        lats = [p["centroid_lat"] for p in items]
        lons = [p["centroid_lon"] for p in items]
        geom_types = {p["geometry_type"] for p in items}

        if geom_types == {"Polygon"}:
            geom_mode = "polygon"
        elif geom_types == {"Point"}:
            geom_mode = "point"
        else:
            geom_mode = "mixed"

        counts = {"critical": 0, "elevated": 0, "watchlist": 0, "normal": 0}
        for p in items:
            lvl = p["hazard_level"]
            counts[lvl] = counts.get(lvl, 0) + 1

        meta = date_meta.get(cid, {})
        clusters.append(
            {
                "cluster_id": cid,
                "name": format_cluster_name(cid),
                "region": "Kujukuri, Chiba, Japan",
                "building_count": len(items),
                "has_forecast": any(p["has_forecast"] for p in items),
                "geometry_mode": geom_mode,
                "date_start": meta.get("date_start"),
                "date_end": meta.get("date_end"),
                "date_count": meta.get("date_count", 0),
                "center": {
                    "lat": round(sum(lats) / len(lats), 6),
                    "lon": round(sum(lons) / len(lons), 6),
                },
                "bounds": [
                    round(min(lons), 6),
                    round(min(lats), 6),
                    round(max(lons), 6),
                    round(max(lats), 6),
                ],
                "counts": counts,
                "last_updated": timestamp,
            }
        )

    return clusters


def main() -> None:
    """Run the Step 1 data standardization pipeline."""
    ranked_path = RAW_DIR / "multi_cluster_anomely" / "all_clusters_final_ranked_buildings.csv"
    if not ranked_path.exists():
        raise FileNotFoundError(f"Missing required input file: {ranked_path}")

    with ranked_path.open("r", encoding="utf-8", newline="") as f:
        ranked_rows = list(csv.DictReader(f))

    feature_map = load_feature_enrichments()
    forecast_map = load_forecast_reports()
    forecast_curves = load_forecast_curves()
    polygon_map = load_polygon_geometries()

    geojson = build_buildings_geojson(
        ranked_rows=ranked_rows,
        feature_map=feature_map,
        forecast_map=forecast_map,
        polygon_map=polygon_map,
    )

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    buildings_out = PROCESSED_DIR / "buildings.geojson"
    buildings_out.write_text(
        json.dumps(geojson, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )

    buildings_by_id = {
        feat["properties"]["building_id"]: feat["properties"]
        for feat in geojson["features"]
    }
    date_meta = build_cluster_timeseries(buildings_by_id, forecast_curves)
    clusters = build_clusters_summary(geojson["features"], date_meta)

    clusters_out = PROCESSED_DIR / "clusters.json"
    clusters_out.write_text(
        json.dumps(clusters, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )

    print("GeoSentry Step 1 Data Standardization Complete")
    print(f"  Buildings GeoJSON : {buildings_out} ({len(geojson['features'])} features)")
    print(f"  Clusters Summary  : {clusters_out} ({len(clusters)} clusters)")
    print(f"  Polygons Loaded   : {len(polygon_map)}")
    print("-" * 78)
    print(
        f"{'Cluster':<12} {'Buildings':>9} {'Dates':>6} {'Forecast':>9} "
        f"{'Crit':>6} {'Elev':>6} {'Watch':>6} {'Norm':>6}"
    )
    print("-" * 78)
    for c in clusters:
        cnt = c["counts"]
        print(
            f"{c['cluster_id']:<12} {c['building_count']:>9} {c['date_count']:>6} "
            f"{str(c['has_forecast']):>9} {cnt['critical']:>6} {cnt['elevated']:>6} "
            f"{cnt['watchlist']:>6} {cnt['normal']:>6}"
        )


if __name__ == "__main__":
    main()
