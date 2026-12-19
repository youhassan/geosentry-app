"""End-to-end verification script for all Step 2 FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.services.data_loader import SupabaseDataLoader  # noqa: E402
from app.services.supabase_store import (  # noqa: E402
    check_supabase_tables,
    load_local_processed_bundle,
    upsert_dataset_to_supabase,
)


@dataclass
class _MockResponse:
    data: list[dict[str, Any]]
    count: int | None = None


class _MockTableQuery:
    def __init__(self, tables: dict[str, dict[str, dict[str, Any]]], name: str) -> None:
        self._tables = tables
        self._name = name
        self._pk = {
            "clusters": "cluster_id",
            "buildings": "building_id",
            "building_timeseries": "building_id",
            "dataset_uploads": "id",
        }[name]
        self._mode = "select"
        self._payload: list[dict[str, Any]] = []
        self._eq_filters: list[tuple[str, Any]] = []
        self._order_col: str | None = None
        self._range: tuple[int, int] | None = None
        self._limit: int | None = None
        self._want_count = False

    def select(self, _columns: str = "*", count: str | None = None) -> "_MockTableQuery":
        self._mode = "select"
        self._want_count = count == "exact"
        return self

    def upsert(self, rows: Any, on_conflict: str | None = None) -> "_MockTableQuery":
        _ = on_conflict
        self._mode = "upsert"
        self._payload = rows if isinstance(rows, list) else [rows]
        return self

    def insert(self, rows: Any) -> "_MockTableQuery":
        self._mode = "insert"
        self._payload = rows if isinstance(rows, list) else [rows]
        return self

    def eq(self, col: str, val: Any) -> "_MockTableQuery":
        self._eq_filters.append((col, val))
        return self

    def order(self, col: str) -> "_MockTableQuery":
        self._order_col = col
        return self

    def range(self, start: int, end: int) -> "_MockTableQuery":
        self._range = (start, end)
        return self

    def limit(self, n: int) -> "_MockTableQuery":
        self._limit = n
        return self

    def execute(self) -> _MockResponse:
        store = self._tables.setdefault(self._name, {})
        if self._mode in ("upsert", "insert"):
            for idx, row in enumerate(self._payload):
                key = str(row.get(self._pk) or f"{len(store) + idx}")
                store[key] = dict(row)
            return _MockResponse(data=self._payload)

        rows = list(store.values())
        for col, val in self._eq_filters:
            rows = [r for r in rows if r.get(col) == val]
        total = len(rows)
        if self._order_col:
            rows.sort(key=lambda r: str(r.get(self._order_col, "")))
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        if self._limit is not None:
            rows = rows[: self._limit]
        return _MockResponse(data=rows, count=total if self._want_count else None)


class _MockSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, dict[str, dict[str, Any]]] = {}

    def table(self, name: str) -> _MockTableQuery:
        return _MockTableQuery(self.tables, name)


def run_verification() -> None:
    client = TestClient(app)

    # 1. Health check
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    health = r.json()
    assert health["status"] == "ok"
    assert health["cluster_count"] == 3
    assert health["building_count"] == 424
    print("[PASS] GET /api/health ->", health)

    # 2. Clusters list + single cluster + 404
    r = client.get("/api/clusters")
    assert r.status_code == 200, r.text
    clusters = r.json()
    assert len(clusters) == 3
    assert [c["cluster_id"] for c in clusters] == ["cluster7", "cluster12", "cluster14"]
    assert all(c["has_forecast"] is True for c in clusters)

    r = client.get("/api/clusters/cluster14")
    assert r.status_code == 200
    c14 = r.json()
    assert c14["building_count"] == 86
    assert c14["has_forecast"] is True
    assert c14["counts"] == {"critical": 11, "elevated": 6, "watchlist": 40, "normal": 29}

    assert client.get("/api/clusters/unknown99").status_code == 404
    print("[PASS] GET /api/clusters & /api/clusters/cluster14")

    # 3. Buildings GeoJSON (all + filters)
    r = client.get("/api/buildings")
    assert r.status_code == 200
    all_gj = r.json()
    assert all_gj["type"] == "FeatureCollection"
    assert len(all_gj["features"]) == 424

    r = client.get("/api/buildings", params={"cluster_id": "cluster14", "hazard_level": "critical"})
    assert r.status_code == 200
    crit_c14 = r.json()
    assert len(crit_c14["features"]) == 11

    r = client.get("/api/buildings", params={"search": "KJ14_00086"})
    assert r.status_code == 200
    assert len(r.json()["features"]) == 1
    print("[PASS] GET /api/buildings (all=424, cluster14+critical=11, search=1)")

    # 4. Building detail + timeseries + 30-step forecast curves across all clusters
    r = client.get("/api/buildings/KJ14_00086")
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["building"]["properties"]["hazard_level"] == "critical"
    assert detail["building"]["properties"]["backtest_rmse_mm"] is not None
    assert len(detail["timeseries"]["historical"]) == 147
    assert len(detail["timeseries"]["forecast"]) == 30

    r_ts = client.get("/api/buildings/KJ07_00001/timeseries")
    assert r_ts.status_code == 200
    assert len(r_ts.json()["historical"]) == 146
    assert len(r_ts.json()["forecast"]) == 30

    assert client.get("/api/buildings/DOES_NOT_EXIST").status_code == 404
    print("[PASS] GET /api/buildings/{id} & /api/buildings/{id}/timeseries")

    # 5. Radar Sweep RAG status + deterministic Chat endpoints (without burning live Gemini quota)
    r_status = client.get("/api/chat/status")
    assert r_status.status_code == 200, r_status.text
    st = r_status.json()
    assert st["assistant_name"] == "Radar Sweep"
    assert st["knowledge_chunks"] > 20
    print("[PASS] GET /api/chat/status ->", st)

    from app.config import settings as app_settings

    saved_key = app_settings.gemini_api_key
    object.__setattr__(app_settings, "gemini_api_key", "")
    try:
        r = client.post(
            "/api/chat",
            json={
                "message": "Why is this building flagged critical? Also plot its time series.",
                "building_id": "KJ14_00086",
            },
        )
        assert r.status_code == 200, r.text
        chat_b = r.json()
        assert chat_b["context_building_id"] == "KJ14_00086"
        assert chat_b["context_cluster_id"] == "cluster14"
        assert "KJ14_00086" in chat_b["answer"]
        assert "-67.19" in chat_b["answer"]
        if chat_b.get("images"):
            r_plot = client.get(chat_b["images"][0])
            assert r_plot.status_code == 200
            assert r_plot.headers["content-type"] == "image/png"

        r_mention = client.post(
            "/api/chat",
            json={"message": "اشرحلي حالة المبنى kj12_00020 والتنبؤ بتاعه"},
        )
        assert r_mention.status_code == 200
        assert r_mention.json()["context_building_id"] == "KJ12_00020"
        assert "KJ12_00020" in r_mention.json()["answer"]

        r_cluster = client.post(
            "/api/chat",
            json={
                "message": "Summarize this cluster and its top buildings",
                "cluster_id": "cluster14",
            },
        )
        assert r_cluster.status_code == 200
        assert r_cluster.json()["context_cluster_id"] == "cluster14"
        assert "cluster14" in r_cluster.json()["answer"]

        r_know = client.post(
            "/api/chat",
            json={"message": "What is LOS displacement and coherence in the glossary?"},
        )
        assert r_know.status_code == 200
        assert len(r_know.json()["answer"]) > 50
    finally:
        object.__setattr__(app_settings, "gemini_api_key", saved_key)
    print("[PASS] POST /api/chat & GET /api/chat/plots/{file} (Radar Sweep EN/AR + plots + BM25)")

    # 6. OpenAPI schema check
    r_openapi = client.get("/openapi.json")
    assert r_openapi.status_code == 200
    paths = set(r_openapi.json()["paths"].keys())
    expected = {
        "/api/health",
        "/api/clusters",
        "/api/clusters/{cluster_id}",
        "/api/buildings",
        "/api/buildings/{building_id}",
        "/api/buildings/{building_id}/timeseries",
        "/api/chat",
        "/api/chat/status",
        "/api/chat/plots/{filename}",
        "/api/admin/login",
        "/api/admin/status",
        "/api/admin/upload",
        "/api/admin/sync-supabase",
        "/api/admin/rag/refresh",
        "/api/admin/rag/knowledge",
    }
    assert expected.issubset(paths), f"Missing OpenAPI paths: {expected - paths}"
    print("[PASS] OpenAPI /docs schema verified:", sorted(paths))

    # 7. Step 6 Supabase round-trip verification (upsert -> check_tables -> SupabaseDataLoader)
    mock_sb = _MockSupabaseClient()
    clusters_bundle, features_bundle, ts_bundle = load_local_processed_bundle()
    sync_res = upsert_dataset_to_supabase(
        clusters=clusters_bundle,
        features=features_bundle,
        timeseries_by_cluster=ts_bundle,
        client=mock_sb,  # type: ignore[arg-type]
    )
    assert sync_res == {
        "clusters_upserted": 3,
        "buildings_upserted": 424,
        "timeseries_upserted": 424,
    }
    table_counts = check_supabase_tables(mock_sb)  # type: ignore[arg-type]
    assert table_counts == {
        "clusters": 3,
        "buildings": 424,
        "building_timeseries": 424,
    }

    sb_loader = SupabaseDataLoader(client=mock_sb)  # type: ignore[arg-type]
    assert sb_loader.source_name == "supabase"
    sb_clusters = sb_loader.get_clusters()
    assert [c["cluster_id"] for c in sb_clusters] == [
        "cluster7",
        "cluster12",
        "cluster14",
    ]
    assert len(sb_loader.get_buildings_geojson()["features"]) == 424
    assert (
        len(
            sb_loader.get_buildings_geojson(
                cluster_id="cluster14", hazard_level="critical"
            )["features"]
        )
        == 11
    )
    sb_ts = sb_loader.get_building_timeseries("KJ14_00086")
    assert sb_ts is not None
    assert len(sb_ts["historical"]) == 147
    assert len(sb_ts["forecast"]) == 30
    assert len(sb_loader.get_top_risk_buildings(cluster_id="cluster14", limit=5)) == 5
    print("[PASS] Step 6 Supabase upsert & SupabaseDataLoader round-trip verified")

    # 8. Step 7 Admin endpoints verification (auth, status, rag refresh, validation)
    r_bad_login = client.post("/api/admin/login", json={"password": "__wrong_password__"})
    assert r_bad_login.status_code == 401
    r_good_login = client.post(
        "/api/admin/login", json={"password": app_settings.admin_password}
    )
    assert r_good_login.status_code == 200
    assert r_good_login.json()["authenticated"] is True

    r_unauth_status = client.get("/api/admin/status")
    assert r_unauth_status.status_code == 401

    admin_headers = {"X-Admin-Password": app_settings.admin_password}
    r_admin_status = client.get("/api/admin/status", headers=admin_headers)
    assert r_admin_status.status_code == 200
    admin_status_json = r_admin_status.json()
    assert admin_status_json["cluster_count"] == 3
    assert admin_status_json["building_count"] == 424
    assert len(admin_status_json["knowledge_files"]) >= 1

    r_rag_refresh = client.post("/api/admin/rag/refresh", headers=admin_headers)
    assert r_rag_refresh.status_code == 200
    assert r_rag_refresh.json()["rag_status"]["knowledge_chunks"] > 0

    r_empty_upload = client.post(
        "/api/admin/upload",
        headers=admin_headers,
        data={"uploaded_by": "verify_api"},
    )
    assert r_empty_upload.status_code == 400
    print("[PASS] Step 7 /api/admin auth, status, RAG refresh & upload validation verified")


if __name__ == "__main__":
    run_verification()
