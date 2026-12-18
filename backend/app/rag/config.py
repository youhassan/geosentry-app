"""Configuration and data paths for the GeoSentry Radar Sweep RAG engine."""

from __future__ import annotations

import os
from pathlib import Path

RAG_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RAG_DIR.parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

RANKED_CSV = (
    RAW_DIR / "multi_cluster_anomely" / "all_clusters_final_ranked_buildings.csv"
)
CLUSTER_DATA_DIR = RAW_DIR / "multi_cluster_anomely" / "data"

_MULTI_FORECAST_CSV = RAW_DIR / "forecasts" / "all_clusters_master_report.csv"
_LEGACY_FORECAST_CSV = (
    RAW_DIR / "Seminar_model_ts" / "cluster14_final_master_report.csv"
)
FORECAST_CSV = (
    _MULTI_FORECAST_CSV if _MULTI_FORECAST_CSV.exists() else _LEGACY_FORECAST_CSV
)

KNOWLEDGE_DIR = RAG_DIR / "knowledge"
CODE_GLOBS = [
    "backend/scripts/*.py",
    "data/raw/forecasts/*.py",
    "data/raw/multi_cluster_anomely/*.py",
    "data/raw/Seminar_model_ts/*.py",
]
NOTEBOOK_GLOBS = [
    "data/raw/forecasts/*.ipynb",
    "data/raw/multi_cluster_anomely/*.ipynb",
    "data/raw/Seminar_model_ts/*.ipynb",
]

PLOTS_DIR = PROJECT_ROOT / "data" / "processed" / "rag_plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip()
FAST_MODEL = os.getenv("GEMINI_FAST_MODEL", "gemini-flash-lite-latest").strip()
