"""FastAPI application entrypoint for GeoSentry."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import admin, buildings, chat, clusters
from app.schemas import HealthResponse
from app.services.data_loader import data_loader

app = FastAPI(
    title="GeoSentry API",
    description=(
        "Backend API for Japan PS-InSAR building subsidence monitoring, "
        "hazard forecasting, and context-aware RAG explanations."
    ),
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health_check() -> dict:
    """Verify backend health and loaded dataset counts."""
    all_clusters = data_loader.get_clusters()
    total_buildings = sum(c["building_count"] for c in all_clusters)
    return {
        "status": "ok",
        "data_source": data_loader.source_name,
        "cluster_count": len(all_clusters),
        "building_count": total_buildings,
    }


app.include_router(clusters.router)
app.include_router(buildings.router)
app.include_router(chat.router)
app.include_router(admin.router)
