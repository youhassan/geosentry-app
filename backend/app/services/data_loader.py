"""Data access layer for clusters, buildings GeoJSON, and time-series.

Currently backs onto the standardized JSON/GeoJSON files in ``data/processed/``
(``DATA_SOURCE=local``). In Step 6, ``SupabaseDataLoader`` implements the exact
same methods so routers and frontend require zero changes.
"""

from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from typing import Any

from app.config import settings


class LocalDataLoader:
    """In-memory cached reader over ``data/processed/`` artifacts."""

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
        results = self._features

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
        """Return highest-risk building property dicts for summary/chat context."""
        self._ensure_loaded()
        severity_rank = {"critical": 0, "elevated": 1, "watchlist": 2, "normal": 3}
        candidates = [
            f["properties"]
            for f in self._features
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


class SupabaseDataLoader:
    """Placeholder for Step 6 Supabase integration matching LocalDataLoader's API."""

    def __init__(self) -> None:
        raise NotImplementedError(
            "DATA_SOURCE='supabase' will be wired in Step 6. "
            "Use DATA_SOURCE='local' for Steps 2–5."
        )


def create_data_loader() -> LocalDataLoader:
    if settings.data_source == "supabase":
        SupabaseDataLoader()
    return LocalDataLoader(settings.processed_dir)


data_loader = create_data_loader()
