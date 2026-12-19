"""Password-protected admin endpoints for dataset uploads, Supabase sync, and RAG refresh."""

from __future__ import annotations

import hmac
import sys
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile

from app.config import BACKEND_DIR, settings
from app.rag import config as rag_config
from app.rag import retrieval as rag_retrieval
from app.rag import tools as rag_tools
from app.schemas import (
    AdminKnowledgeFile,
    AdminLoginRequest,
    AdminLoginResponse,
    AdminRagRefreshResponse,
    AdminStatusResponse,
    AdminUploadLogEntry,
    AdminUploadResponse,
)
from app.services.data_loader import data_loader
from app.services.rag_service import get_rag_status
from app.services.supabase_store import (
    check_supabase_tables,
    create_supabase_client,
    has_supabase_credentials,
    load_local_processed_bundle,
    upsert_dataset_to_supabase,
)

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts import prepare_data  # noqa: E402

router = APIRouter(prefix="/api/admin", tags=["admin"])

RAW_DIR = settings.project_root / "data" / "raw"
RANKED_CSV_PATH = (
    RAW_DIR / "multi_cluster_anomely" / "all_clusters_final_ranked_buildings.csv"
)
CLUSTER_DATA_DIR = RAW_DIR / "multi_cluster_anomely" / "data"
FORECASTS_DIR = RAW_DIR / "forecasts"
POLYGONS_DIR = RAW_DIR / "polygons"


def _verify_password(candidate: str | None) -> bool:
    expected = settings.admin_password
    if not candidate or not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def require_admin_password(
    x_admin_password: Annotated[str | None, Header()] = None,
) -> str:
    """Validate the X-Admin-Password header against configured ADMIN_PASSWORD."""
    if not _verify_password(x_admin_password):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing admin password",
        )
    return x_admin_password or ""


def _sanitize_filename(raw_name: str | None, allowed_exts: set[str]) -> str:
    if not raw_name:
        raise HTTPException(status_code=400, detail="Uploaded file is missing a filename")
    name = Path(raw_name).name.strip()
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise HTTPException(status_code=400, detail=f"Invalid filename: {raw_name}")
    ext = Path(name).suffix.lower()
    if ext not in allowed_exts:
        allowed_str = ", ".join(sorted(allowed_exts))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension for '{name}'. Allowed: {allowed_str}",
        )
    return name


async def _save_upload(
    upload: UploadFile, dest_dir: Path, allowed_exts: set[str], fixed_name: str | None = None
) -> str:
    safe_name = fixed_name or _sanitize_filename(upload.filename, allowed_exts)
    if fixed_name:
        _sanitize_filename(upload.filename, allowed_exts)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = (dest_dir / safe_name).resolve()
    if target.parent != dest_dir.resolve():
        raise HTTPException(status_code=400, detail=f"Invalid target path for {safe_name}")
    content = await upload.read()
    if not content:
        raise HTTPException(status_code=400, detail=f"Uploaded file '{safe_name}' is empty")
    target.write_bytes(content)
    return str(target.relative_to(settings.project_root)).replace("\\", "/")


def _list_knowledge_files() -> list[AdminKnowledgeFile]:
    if not rag_config.KNOWLEDGE_DIR.exists():
        return []
    return [
        AdminKnowledgeFile(name=p.name, size_bytes=p.stat().st_size)
        for p in sorted(rag_config.KNOWLEDGE_DIR.glob("*.md"))
    ]


def _refresh_rag_caches() -> dict[str, Any]:
    rag_tools.load.cache_clear()
    rag_retrieval.build_index.cache_clear()
    rag_retrieval.build_index()
    return get_rag_status()


def _fetch_recent_uploads(limit: int = 15) -> list[AdminUploadLogEntry]:
    if not has_supabase_credentials():
        return []
    try:
        sb = create_supabase_client()
        resp = (
            sb.table("dataset_uploads")
            .select("id,cluster_id,uploaded_by,buildings_upserted,notes,created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [AdminUploadLogEntry(**row) for row in (resp.data or [])]
    except Exception:
        return []


@router.post("/login", response_model=AdminLoginResponse)
def admin_login(payload: AdminLoginRequest) -> AdminLoginResponse:
    """Verify the admin password for the /admin UI."""
    if not _verify_password(payload.password):
        raise HTTPException(status_code=401, detail="Invalid admin password")
    return AdminLoginResponse(authenticated=True)


@router.get("/status", response_model=AdminStatusResponse)
def admin_status(
    _: Annotated[str, Depends(require_admin_password)],
) -> dict[str, Any]:
    """Return dataset, Supabase, RAG, and recent upload audit status."""
    clusters = data_loader.get_clusters()
    building_count = sum(c["building_count"] for c in clusters)
    supabase_configured = has_supabase_credentials()
    supabase_counts: dict[str, int] | None = None
    supabase_error: str | None = None

    if supabase_configured:
        try:
            supabase_counts = check_supabase_tables()
        except Exception as exc:
            supabase_error = str(exc)

    return {
        "data_source": data_loader.source_name,
        "supabase_configured": supabase_configured,
        "supabase_counts": supabase_counts,
        "supabase_error": supabase_error,
        "cluster_count": len(clusters),
        "building_count": building_count,
        "clusters": clusters,
        "rag_status": get_rag_status(),
        "knowledge_files": _list_knowledge_files(),
        "recent_uploads": _fetch_recent_uploads(),
    }


@router.post("/upload", response_model=AdminUploadResponse)
async def upload_dataset(
    _: Annotated[str, Depends(require_admin_password)],
    ranked_csv: UploadFile | None = File(default=None),
    feature_csvs: list[UploadFile] = File(default_factory=list),
    timeseries_csvs: list[UploadFile] = File(default_factory=list),
    forecast_report_csvs: list[UploadFile] = File(default_factory=list),
    forecast_curve_csvs: list[UploadFile] = File(default_factory=list),
    polygon_files: list[UploadFile] = File(default_factory=list),
    uploaded_by: str = Form(default="admin"),
    notes: str = Form(default=""),
    sync_supabase: bool = Form(default=True),
    refresh_rag: bool = Form(default=True),
) -> dict[str, Any]:
    """Save uploaded raw CSV/polygon files, run standardization, sync Supabase, and refresh RAG."""
    saved_files: list[str] = []

    if ranked_csv and ranked_csv.filename:
        saved_files.append(
            await _save_upload(
                ranked_csv,
                RANKED_CSV_PATH.parent,
                {".csv"},
                fixed_name=RANKED_CSV_PATH.name,
            )
        )

    for f in feature_csvs:
        if f.filename:
            saved_files.append(await _save_upload(f, CLUSTER_DATA_DIR, {".csv"}))

    for f in timeseries_csvs:
        if f.filename:
            saved_files.append(await _save_upload(f, CLUSTER_DATA_DIR, {".csv"}))

    for f in forecast_report_csvs:
        if f.filename:
            saved_files.append(await _save_upload(f, FORECASTS_DIR, {".csv"}))

    for f in forecast_curve_csvs:
        if f.filename:
            saved_files.append(await _save_upload(f, FORECASTS_DIR, {".csv"}))

    for f in polygon_files:
        if f.filename:
            saved_files.append(
                await _save_upload(f, POLYGONS_DIR, {".geojson", ".gpkg"})
            )

    if not saved_files:
        raise HTTPException(
            status_code=400,
            detail="Please attach at least one CSV or polygon file to publish.",
        )

    try:
        prepare_data.main()
        clusters, features, ts_by_cluster = load_local_processed_bundle()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Data standardization failed: {exc}",
        ) from exc

    supabase_synced = False
    supabase_summary: dict[str, int] | None = None
    if sync_supabase and has_supabase_credentials():
        try:
            clean_uploader = uploaded_by.strip() or "admin"
            clean_notes = notes.strip() or (
                f"Admin upload ({len(saved_files)} file(s)): {', '.join(Path(p).name for p in saved_files[:4])}"
            )
            supabase_summary = upsert_dataset_to_supabase(
                clusters=clusters,
                features=features,
                timeseries_by_cluster=ts_by_cluster,
                uploaded_by=clean_uploader,
                notes=clean_notes,
            )
            supabase_synced = True
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Supabase sync failed: {exc}",
            ) from exc

    data_loader.reload()

    rag_refreshed = False
    if refresh_rag:
        rag_status = _refresh_rag_caches()
        rag_refreshed = True
    else:
        rag_status = get_rag_status()

    return {
        "status": "ok",
        "saved_files": saved_files,
        "clusters_processed": len(clusters),
        "buildings_processed": len(features),
        "supabase_synced": supabase_synced,
        "supabase_summary": supabase_summary,
        "rag_refreshed": rag_refreshed,
        "knowledge_chunks": int(rag_status["knowledge_chunks"]),
    }


@router.post("/sync-supabase", response_model=AdminUploadResponse)
def sync_local_to_supabase(
    _: Annotated[str, Depends(require_admin_password)],
    reprocess: bool = Form(default=False),
    uploaded_by: str = Form(default="admin"),
    notes: str = Form(default="Manual admin sync from local processed dataset"),
    refresh_rag: bool = Form(default=True),
) -> dict[str, Any]:
    """Push processed local dataset to Supabase and reload live API caches."""
    if not has_supabase_credentials():
        raise HTTPException(
            status_code=400,
            detail="Supabase credentials are not configured on the backend.",
        )

    if reprocess:
        prepare_data.main()

    clusters, features, ts_by_cluster = load_local_processed_bundle()
    supabase_summary = upsert_dataset_to_supabase(
        clusters=clusters,
        features=features,
        timeseries_by_cluster=ts_by_cluster,
        uploaded_by=uploaded_by.strip() or "admin",
        notes=notes.strip() or None,
    )
    data_loader.reload()

    rag_refreshed = False
    if refresh_rag:
        rag_status = _refresh_rag_caches()
        rag_refreshed = True
    else:
        rag_status = get_rag_status()

    return {
        "status": "ok",
        "saved_files": [],
        "clusters_processed": len(clusters),
        "buildings_processed": len(features),
        "supabase_synced": True,
        "supabase_summary": supabase_summary,
        "rag_refreshed": rag_refreshed,
        "knowledge_chunks": int(rag_status["knowledge_chunks"]),
    }


@router.post("/rag/refresh", response_model=AdminRagRefreshResponse)
def refresh_rag_index(
    _: Annotated[str, Depends(require_admin_password)],
) -> dict[str, Any]:
    """Clear RAG dataframe and BM25 knowledge caches and rebuild immediately."""
    rag_status = _refresh_rag_caches()
    return {
        "status": "ok",
        "rag_status": rag_status,
        "knowledge_files": _list_knowledge_files(),
    }


@router.post("/rag/knowledge", response_model=AdminRagRefreshResponse)
async def upload_rag_knowledge(
    _: Annotated[str, Depends(require_admin_password)],
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload a Markdown knowledge file to Radar Sweep and rebuild BM25 index."""
    await _save_upload(file, rag_config.KNOWLEDGE_DIR, {".md"})
    rag_status = _refresh_rag_caches()
    return {
        "status": "ok",
        "rag_status": rag_status,
        "knowledge_files": _list_knowledge_files(),
    }
