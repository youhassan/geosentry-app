"""Cluster metadata and KPI endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas import ClusterSummary
from app.services.data_loader import data_loader

router = APIRouter(prefix="/api/clusters", tags=["clusters"])


@router.get("", response_model=list[ClusterSummary])
def list_clusters() -> list[dict]:
    """Return all monitored clusters with bounds, center coordinates, and hazard KPIs."""
    return data_loader.get_clusters()


@router.get("/{cluster_id}", response_model=ClusterSummary)
def get_cluster(cluster_id: str) -> dict:
    """Return summary metadata and hazard counts for a single cluster."""
    cluster = data_loader.get_cluster(cluster_id)
    if cluster is None:
        raise HTTPException(status_code=404, detail=f"Cluster '{cluster_id}' not found")
    return cluster
