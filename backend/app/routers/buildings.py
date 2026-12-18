"""Building GeoJSON, detail, and time-series endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.schemas import (
    BuildingDetailResponse,
    BuildingGeoJSON,
    BuildingTimeseries,
    HazardLevel,
)
from app.services.data_loader import data_loader

router = APIRouter(prefix="/api/buildings", tags=["buildings"])


@router.get("", response_model=BuildingGeoJSON)
def list_buildings(
    cluster_id: str | None = Query(
        default=None, description="Filter buildings by cluster ID (e.g. cluster14)"
    ),
    hazard_level: HazardLevel | None = Query(
        default=None,
        description="Filter buildings by standardized hazard level",
    ),
    search: str | None = Query(
        default=None,
        description="Case-insensitive substring match against building_id or ps_ids",
    ),
) -> dict:
    """Return a GeoJSON FeatureCollection of buildings matching optional filters."""
    if cluster_id and data_loader.get_cluster(cluster_id) is None:
        raise HTTPException(status_code=404, detail=f"Cluster '{cluster_id}' not found")
    return data_loader.get_buildings_geojson(
        cluster_id=cluster_id,
        hazard_level=hazard_level,
        search=search,
    )


@router.get("/{building_id}", response_model=BuildingDetailResponse)
def get_building_detail(building_id: str) -> dict:
    """Return full building properties/geometry alongside its displacement time-series."""
    feature = data_loader.get_building_feature(building_id)
    if feature is None:
        raise HTTPException(
            status_code=404, detail=f"Building '{building_id}' not found"
        )
    ts = data_loader.get_building_timeseries(building_id)
    return {
        "building": feature,
        "timeseries": ts,
    }


@router.get("/{building_id}/timeseries", response_model=BuildingTimeseries)
def get_building_timeseries(building_id: str) -> dict:
    """Return historical and forecast displacement series for a single building."""
    ts = data_loader.get_building_timeseries(building_id)
    if ts is None:
        raise HTTPException(
            status_code=404, detail=f"Building '{building_id}' not found"
        )
    return ts
