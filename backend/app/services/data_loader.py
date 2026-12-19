"""Data access layer for clusters, buildings GeoJSON, and time-series.

Supports two interchangeable backends sharing the exact same interface:
  - ``LocalDataLoader`` (``DATA_SOURCE=local``): reads ``data/processed/`` from disk.
  - ``SupabaseDataLoader`` (``DATA_SOURCE=supabase`` or ``DATA_SOURCE=auto`` when
    credentials are present): reads live ``clusters``, ``buildings``, and
    ``building_timeseries`` tables from Supabase Postgres with thread-safe
    in-memory caching and automatic PostgREST pagination.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

from supabase import Client

from app.config import settings
from app.services.supabase_store import (
    create_supabase_client,
    fetch_all_rows,
    has_supabase_credentials,
)


def _cluster_sort_key(cluster_id: str) -> tuple[int, str]:
    match = re.search(r"(\d+)$", cluster_id)
    return (int(match.group(1)), cluster_id) if match else (999999, cluster_id)


def _filter_features(
    features: list[dict[str, Any]],
    cluster_id: str | None = None,
    hazard_level: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    results = features
    if cluster_id:
        results = [
            f for f in results if f["properties"]["cluster_id"] == cluster_id
        ]
    if hazard_level:
        results = [
            f for f in results if f["properties"]["hazard_level"] == hazard_level
        ]
    if search:
        q = search.strip().lower()
        if q:
            results = [
                f
                for f in results
                if q in (f["properties"].get("building_id") or "").lower()
                or q in (f["properties"].get("ps_ids") or "").lower()
            ]
    return {"type": "FeatureCollection", "features": results}


def _rank_top_risk(
    features: list[dict[str, Any]],
    cluster_id: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    severity_rank = {"critical": 0, "elevated": 1, "watchlist": 2, "normal": 3}
    candidates = [
        f["properties"]
        for f in features
        if not cluster_id or f["properties"]["cluster_id"] == cluster_id
    ]
    candidates.sort(
        key=lambda p: (
            severity_rank.get(p["hazard_level"], 9),
            -(p.get("final_risk_score") or 0.0),
            p.get("net_disp_mm") if p.get("net_disp_mm") is not None else 0.0,
        )
    )
    return candidates[:limit]


class DataLoaderProtocol(Protocol):
    source_name: str

    def reload(self) -> None: ...
    def get_clusters(self) -> list[dict[str, Any]]: ...
    def get_cluster(self, cluster_id: str) -> dict[str, Any] | None: ...
    def get_buildings_geojson(
        self,
        cluster_id: str | None = None,
        hazard_level: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]: ...
    def get_building_feature(
        self, building_id: str
    ) -> dict[str, Any] | None: ...
    def get_building_timeseries(
        self, building_id: str
    ) -> dict[str, Any] | None: ...
    def get_top_risk_buildings(
        self, cluster_id: str | None = None, limit: int = 5
    ) -> list[dict[str, Any]]: ...


class LocalDataLoader:
    """In-memory cached reader over ``data/processed/`` artifacts."""

    source_name: str = "local"

    def __init__(self, processed_dir: Path) -> None:
        self._processed_dir = processed_dir
        self._lock = RLock()
        self._loaded = False
        self._clusters: list[dict[str, Any]] = []
        self._clusters_by_id: dict[str, dict[str, Any]] = {}
        self._features: list[dict[str, Any]] = []
        self._features_by_id: dict[str, dict[str, Any]] = {}
        self._timeseries_by_cluster: dict[str, dict[str, dict[str, Any]]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if not self._loaded:
                self.reload()

    def reload(self) -> None:
        """Reload processed cluster, building, and time-series files from disk."""
        with self._lock:
            clusters_path = self._processed_dir / "clusters.json"
            buildings_path = self._processed_dir / "buildings.geojson"
            ts_dir = self._processed_dir / "timeseries"

            if not clusters_path.exists() or not buildings_path.exists():
                raise FileNotFoundError(
                    f"Processed data files missing in {self._processed_dir}. "
                    "Run `python backend/scripts/prepare_data.py` first."
                )

            clusters = json.loads(clusters_path.read_text(encoding="utf-8"))
            clusters.sort(key=lambda c: _cluster_sort_key(c["cluster_id"]))
            geojson = json.loads(buildings_path.read_text(encoding="utf-8"))
            features = geojson.get("features", [])

            ts_by_cluster: dict[str, dict[str, dict[str, Any]]] = {}
            if ts_dir.exists():
                for ts_file in sorted(ts_dir.glob("*.json")):
                    cid = ts_file.stem
                    ts_by_cluster[cid] = json.loads(
                        ts_file.read_text(encoding="utf-8")
                    )

            self._clusters = clusters
            self._clusters_by_id = {c["cluster_id"]: c for c in clusters}
            self._features = features
            self._features_by_id = {
                f["properties"]["building_id"]: f for f in features
            }
            self._timeseries_by_cluster = ts_by_cluster
            self._loaded = True

    def get_clusters(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        return self._clusters

    def get_cluster(self, cluster_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        return self._clusters_by_id.get(cluster_id)

    def get_buildings_geojson(
        self,
        cluster_id: str | None = None,
        hazard_level: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_loaded()
        return _filter_features(
            self._features,
            cluster_id=cluster_id,
            hazard_level=hazard_level,
            search=search,
        )

    def get_building_feature(self, building_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        return self._features_by_id.get(building_id)

    def get_building_timeseries(self, building_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        feat = self._features_by_id.get(building_id)
        if not feat:
            return None
        cid = feat["properties"]["cluster_id"]
        cluster_ts = self._timeseries_by_cluster.get(cid, {})
        if building_id in cluster_ts:
            return cluster_ts[building_id]
        return {
            "building_id": building_id,
            "cluster_id": cid,
            "ps_ids": feat["properties"].get("ps_ids"),
            "changepoint_date": feat["properties"].get("changepoint_date"),
            "historical": [],
            "forecast": [],
        }

    def get_top_risk_buildings(
        self, cluster_id: str | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        self._ensure_loaded()
        return _rank_top_risk(self._features, cluster_id=cluster_id, limit=limit)


class SupabaseDataLoader:
    """Cloud-backed reader over Supabase Postgres with in-memory caching."""

    source_name: str = "supabase"

    def __init__(self, client: Client | None = None) -> None:
        self._client = client or create_supabase_client()
        self._lock = RLock()
        self._loaded = False
        self._clusters: list[dict[str, Any]] = []
        self._clusters_by_id: dict[str, dict[str, Any]] = {}
        self._features: list[dict[str, Any]] = []
        self._features_by_id: dict[str, dict[str, Any]] = {}
        self._ts_cache: dict[str, dict[str, Any]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if not self._loaded:
                self.reload()

    def reload(self) -> None:
        """Fetch clusters and building polygons from Supabase and clear TS cache."""
        with self._lock:
            raw_clusters = fetch_all_rows(
                self._client,
                table="clusters",
                columns=(
                    "cluster_id,name,region,building_count,has_forecast,"
                    "geometry_mode,date_start,date_end,date_count,"
                    "center,bounds,counts,last_updated"
                ),
            )
            clusters: list[dict[str, Any]] = [
                {
                    "cluster_id": r["cluster_id"],
                    "name": r["name"],
                    "region": r["region"],
                    "building_count": int(r["building_count"]),
                    "has_forecast": bool(r["has_forecast"]),
                    "geometry_mode": r["geometry_mode"],
                    "date_start": r.get("date_start"),
                    "date_end": r.get("date_end"),
                    "date_count": int(r.get("date_count", 0)),
                    "center": r["center"],
                    "bounds": r["bounds"],
                    "counts": r["counts"],
                    "last_updated": str(r.get("last_updated") or ""),
                }
                for r in raw_clusters
            ]
            clusters.sort(key=lambda c: _cluster_sort_key(c["cluster_id"]))

            raw_buildings = fetch_all_rows(
                self._client,
                table="buildings",
                columns="building_id,geometry,properties",
                order_col="building_id",
            )
            features: list[dict[str, Any]] = [
                {
                    "type": "Feature",
                    "geometry": r["geometry"],
                    "properties": r["properties"],
                }
                for r in raw_buildings
            ]

            self._clusters = clusters
            self._clusters_by_id = {c["cluster_id"]: c for c in clusters}
            self._features = features
            self._features_by_id = {
                f["properties"]["building_id"]: f for f in features
            }
            self._ts_cache.clear()
            self._loaded = True

    def get_clusters(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        return self._clusters

    def get_cluster(self, cluster_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        return self._clusters_by_id.get(cluster_id)

    def get_buildings_geojson(
        self,
        cluster_id: str | None = None,
        hazard_level: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_loaded()
        return _filter_features(
            self._features,
            cluster_id=cluster_id,
            hazard_level=hazard_level,
            search=search,
        )

    def get_building_feature(self, building_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        return self._features_by_id.get(building_id)

    def get_building_timeseries(self, building_id: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        feat = self._features_by_id.get(building_id)
        if not feat:
            return None

        with self._lock:
            cached = self._ts_cache.get(building_id)
            if cached is not None:
                return cached

        resp = (
            self._client.table("building_timeseries")
            .select(
                "building_id,cluster_id,ps_ids,changepoint_date,historical,forecast"
            )
            .eq("building_id", building_id)
            .limit(1)
            .execute()
        )
        rows = resp.data or []
        if rows:
            r = rows[0]
            ts_obj: dict[str, Any] = {
                "building_id": r["building_id"],
                "cluster_id": r["cluster_id"],
                "ps_ids": r.get("ps_ids"),
                "changepoint_date": r.get("changepoint_date"),
                "historical": r.get("historical") or [],
                "forecast": r.get("forecast") or [],
            }
        else:
            ts_obj = {
                "building_id": building_id,
                "cluster_id": feat["properties"]["cluster_id"],
                "ps_ids": feat["properties"].get("ps_ids"),
                "changepoint_date": feat["properties"].get("changepoint_date"),
                "historical": [],
                "forecast": [],
            }

        with self._lock:
            self._ts_cache[building_id] = ts_obj
        return ts_obj

    def get_top_risk_buildings(
        self, cluster_id: str | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        self._ensure_loaded()
        return _rank_top_risk(self._features, cluster_id=cluster_id, limit=limit)


def create_data_loader() -> DataLoaderProtocol:
    mode = settings.data_source
    if mode == "supabase":
        return SupabaseDataLoader()
    if mode == "auto" and has_supabase_credentials():
        return SupabaseDataLoader()
    return LocalDataLoader(settings.processed_dir)


data_loader: DataLoaderProtocol = create_data_loader()
