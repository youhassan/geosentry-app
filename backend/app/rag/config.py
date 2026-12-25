"""Configuration and data paths for the GeoSentry Radar Sweep RAG engine."""

from __future__ import annotations

import os
from pathlib import Path

RAG_DIR = Path(__file__).resolve().parent
APP_DIR = RAG_DIR
PROJECT_ROOT = RAG_DIR.parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

KNOWLEDGE_DIR = RAG_DIR / "knowledge"

PLOTS_DIR = PROJECT_ROOT / "data" / "processed" / "rag_plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip()
FAST_MODEL = os.getenv("GEMINI_FAST_MODEL", "gemini-flash-lite-latest").strip()

SOURCE = "local"
RANKED_CSV = RAW_DIR / "multi_cluster_anomely" / "all_clusters_final_ranked_buildings.csv"
CLUSTER_DATA_DIR = RAW_DIR / "multi_cluster_anomely" / "data"
FORECAST_ALL_CSV = RAW_DIR / "forecasts" / "all_clusters_master_report.csv"
_LEGACY_FORECAST_CSV = RAW_DIR / "Seminar_model_ts" / "cluster14_final_master_report.csv"
FORECAST_CSV = FORECAST_ALL_CSV if FORECAST_ALL_CSV.exists() else _LEGACY_FORECAST_CSV
FORECAST_PLOT = RAW_DIR / "forecasts" / "output_plots" / "06_multi_cluster_2021_forecasts.png"
ANOMALY_SCRIPT = RAW_DIR / "multi_cluster_anomely" / "multi_cluster_anomely.py"
GEO_DIR: Path | None = None
CODE_SOURCES: list[tuple[Path, str, str]] = []
NOTEBOOK_SOURCES: list[tuple[Path, str, str]] = []
TEXT_SOURCES: list[tuple[Path, str, str]] = []


def refresh() -> None:
    """Point paths at the newest GitHub copy (github_sync.py), or at the local data/raw folders."""
    global SOURCE, RANKED_CSV, CLUSTER_DATA_DIR, FORECAST_CSV, FORECAST_ALL_CSV, FORECAST_PLOT
    global CODE_SOURCES, NOTEBOOK_SOURCES, TEXT_SOURCES, ANOMALY_SCRIPT, GEO_DIR

    from . import github_sync

    ml, GEO_DIR = github_sync.folder("ml"), github_sync.folder("geo")
    if ml:
        SOURCE = "github"
        RANKED_CSV = ml / github_sync.RANKED
        FORECAST_ALL_CSV = ml / github_sync.MASTER
        FORECAST_CSV = _LEGACY_FORECAST_CSV
        CLUSTER_DATA_DIR = ml / "data" / "raw"
        FORECAST_PLOT = ml / "reports" / "figures" / "06_multi_cluster_2021_forecasts.png"
        ANOMALY_SCRIPT = ml / "src" / "anomaly_detection.py"
        CODE_SOURCES = [(ml, "src/*.py", "InSAR-Subsidence-ML")]
        CODE_SOURCES += (
            [(GEO_DIR, "scripts/*.py", "geoSentry")]
            if GEO_DIR
            else [(PROJECT_ROOT, "backend/scripts/*.py", "")]
        )
        NOTEBOOK_SOURCES = [(ml, "notebooks/*.ipynb", "InSAR-Subsidence-ML (notebook)")]
        TEXT_SOURCES = [
            (ml, "README.md", "InSAR-Subsidence-ML"),
            (ml, "docs/*.md", "InSAR-Subsidence-ML"),
        ]
        return

    SOURCE = "local"
    RANKED_CSV = RAW_DIR / "multi_cluster_anomely" / "all_clusters_final_ranked_buildings.csv"
    CLUSTER_DATA_DIR = RAW_DIR / "multi_cluster_anomely" / "data"
    FORECAST_ALL_CSV = RAW_DIR / "forecasts" / "all_clusters_master_report.csv"
    FORECAST_CSV = FORECAST_ALL_CSV if FORECAST_ALL_CSV.exists() else _LEGACY_FORECAST_CSV
    FORECAST_PLOT = RAW_DIR / "forecasts" / "output_plots" / "06_multi_cluster_2021_forecasts.png"
    ANOMALY_SCRIPT = RAW_DIR / "multi_cluster_anomely" / "multi_cluster_anomely.py"
    CODE_SOURCES = [
        (PROJECT_ROOT, p, "")
        for p in (
            "backend/scripts/*.py",
            "data/raw/forecasts/*.py",
            "data/raw/multi_cluster_anomely/*.py",
            "data/raw/Seminar_model_ts/*.py",
        )
    ]
    NOTEBOOK_SOURCES = [
        (PROJECT_ROOT, p, "")
        for p in (
            "data/raw/forecasts/*.ipynb",
            "data/raw/multi_cluster_anomely/*.ipynb",
            "data/raw/Seminar_model_ts/*.ipynb",
        )
    ]
    TEXT_SOURCES = []


refresh()
