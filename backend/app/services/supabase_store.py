"""Supabase client factory, paginated queries, and batch dataset upsert helpers.

Used by:
  - ``SupabaseDataLoader`` (Step 6 live cloud reads)
  - ``backend/scripts/sync_supabase.py`` (Step 6 CLI seeding from ``data/processed/``)
  - ``/api/admin`` upload routes (Step 7 browser admin panel updates)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from supabase import Client, create_client

from app.config import settings


def has_supabase_credentials(
    url: str | None = None, key: str | None = None
) -> bool:
    resolved_url = (url if url is not None else settings.supabase_url).strip()
    resolved_key = (
        key if key is not None else settings.supabase_service_key
    ).strip()
    return bool(resolved_url and resolved_key)


def _normalize_supabase_url(raw_url: str) -> str:
    """Strip trailing slashes or '/rest/v1' suffix if pasted from Data API."""
    url = raw_url.strip().rstrip("/")
    for suffix in ("/rest/v1", "/rest"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def create_supabase_client(
    url: str | None = None, key: str | None = None
) -> Client:
    """Instantiate a Supabase client after validating credentials."""
    resolved_url = _normalize_supabase_url(
        url if url is not None else settings.supabase_url
    )
    resolved_key = (
        key if key is not None else settings.supabase_service_key
    ).strip()

    if not resolved_url or not resolved_key:
        raise RuntimeError(
            "Missing Supabase credentials. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_KEY in backend/.env first."
        )
    return create_client(resolved_url, resolved_key)


def fetch_all_rows(
    client: Client,
    table: str,
    columns: str = "*",
    order_col: str | None = None,
    page_size: int = 1000,
) -> list[dict[str, Any]]:
    """Fetch all rows from a PostgREST table by paginating in chunks."""
    rows: list[dict[str, Any]] = []
    offset = 0

    while True:
        query = client.table(table).select(columns)
        if order_col:
            query = query.order(order_col)
        resp = query.range(offset, offset + page_size - 1).execute()
        batch = resp.data or []
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size

    return rows


def check_supabase_tables(client: Client | None = None) -> dict[str, int]:
    """Verify required GeoSentry tables exist in Supabase and return row counts."""
    sb = client or create_supabase_client()
    counts: dict[str, int] = {}
    for table in ("clusters", "buildings", "building_timeseries"):
        resp = (
            sb.table(table)
            .select("*", count="exact")  # type: ignore[arg-type]
            .limit(1)
            .execute()
        )
        counts[table] = (
            int(resp.count)
            if resp.count is not None
            else len(resp.data or [])
        )
    return counts


def _chunked(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def load_local_processed_bundle(
    processed_dir: Path | None = None,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, dict[str, dict[str, Any]]],
]:
    """Load clusters, building GeoJSON features, and time-series dicts from disk."""
    pdir = processed_dir or settings.processed_dir
    clusters_path = pdir / "clusters.json"
    buildings_path = pdir / "buildings.geojson"
    ts_dir = pdir / "timeseries"

    if not clusters_path.exists() or not buildings_path.exists():
        raise FileNotFoundError(
            f"Processed artifacts missing in {pdir}. "
            "Run `python backend/scripts/prepare_data.py` first."
        )

    clusters: list[dict[str, Any]] = json.loads(
        clusters_path.read_text(encoding="utf-8")
    )
    geojson: dict[str, Any] = json.loads(
        buildings_path.read_text(encoding="utf-8")
    )
    features: list[dict[str, Any]] = geojson.get("features", [])

    ts_by_cluster: dict[str, dict[str, dict[str, Any]]] = {}
    if ts_dir.exists():
        for ts_file in sorted(ts_dir.glob("*.json")):
            ts_by_cluster[ts_file.stem] = json.loads(
                ts_file.read_text(encoding="utf-8")
            )

    return clusters, features, ts_by_cluster


def upsert_dataset_to_supabase(
    clusters: list[dict[str, Any]],
    features: list[dict[str, Any]],
    timeseries_by_cluster: dict[str, dict[str, dict[str, Any]]],
    client: Client | None = None,
    uploaded_by: str = "cli",
    notes: str | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Batch-upsert clusters, buildings, and time-series curves into Supabase."""
    sb = client or create_supabase_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    log = on_progress or (lambda _msg: None)

    # 1. Upsert clusters
    cluster_rows = [
        {
            "cluster_id": c["cluster_id"],
            "name": c["name"],
            "region": c["region"],
            "building_count": int(c["building_count"]),
            "has_forecast": bool(c["has_forecast"]),
            "geometry_mode": c["geometry_mode"],
            "date_start": c.get("date_start"),
            "date_end": c.get("date_end"),
            "date_count": int(c.get("date_count", 0)),
            "center": c["center"],
            "bounds": c["bounds"],
            "counts": c["counts"],
            "last_updated": c.get("last_updated") or now_iso,
        }
        for c in clusters
    ]
    if cluster_rows:
        log(f"Upserting {len(cluster_rows)} cluster summaries...")
        sb.table("clusters").upsert(
            cluster_rows, on_conflict="cluster_id"
        ).execute()

    # 2. Upsert buildings (batches of 200)
    building_rows: list[dict[str, Any]] = []
    for feat in features:
        props = feat["properties"]
        building_rows.append(
            {
                "building_id": props["building_id"],
                "cluster_id": props["cluster_id"],
                "hazard_level": props["hazard_level"],
                "final_risk_score": props.get("final_risk_score"),
                "net_disp_mm": props.get("net_disp_mm"),
                "ps_ids": props.get("ps_ids"),
                "unique_ps_id": props.get("unique_ps_id"),
                "geometry": feat["geometry"],
                "properties": props,
                "updated_at": now_iso,
            }
        )

    for idx, batch in enumerate(_chunked(building_rows, 200), start=1):
        log(
            f"Upserting buildings batch {idx} ({len(batch)} rows)..."
        )
        sb.table("buildings").upsert(
            batch, on_conflict="building_id"
        ).execute()

    # 3. Upsert building_timeseries (batches of 100 to keep JSON payloads ~1.2 MB)
    valid_bids = {r["building_id"] for r in building_rows}
    ts_rows: list[dict[str, Any]] = []
    for cid, cluster_map in timeseries_by_cluster.items():
        for bid, ts_obj in cluster_map.items():
            if bid not in valid_bids:
                continue
            ts_rows.append(
                {
                    "building_id": bid,
                    "cluster_id": ts_obj.get("cluster_id") or cid,
                    "ps_ids": ts_obj.get("ps_ids"),
                    "changepoint_date": ts_obj.get("changepoint_date"),
                    "historical": ts_obj.get("historical", []),
                    "forecast": ts_obj.get("forecast", []),
                    "updated_at": now_iso,
                }
            )

    for idx, batch in enumerate(_chunked(ts_rows, 100), start=1):
        log(
            f"Upserting building_timeseries batch {idx} ({len(batch)} rows)..."
        )
        sb.table("building_timeseries").upsert(
            batch, on_conflict="building_id"
        ).execute()

    # 4. Record audit log entry (best-effort)
    try:
        sb.table("dataset_uploads").insert(
            {
                "cluster_id": (
                    clusters[0]["cluster_id"] if len(clusters) == 1 else "all"
                ),
                "uploaded_by": uploaded_by,
                "buildings_upserted": len(building_rows),
                "notes": notes
                or f"Synced {len(cluster_rows)} clusters and {len(building_rows)} buildings",
            }
        ).execute()
    except Exception:
        pass

    return {
        "clusters_upserted": len(cluster_rows),
        "buildings_upserted": len(building_rows),
        "timeseries_upserted": len(ts_rows),
    }
