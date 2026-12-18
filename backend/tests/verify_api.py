"""End-to-end verification script for all Step 2 FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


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

    # 5. Context-aware Chat endpoint (selected building, inline ID mention, cluster summary)
    r = client.post(
        "/api/chat",
        json={"message": "Why is this building flagged critical?", "building_id": "KJ14_00086"},
    )
    assert r.status_code == 200, r.text
    chat_b = r.json()
    assert chat_b["context_building_id"] == "KJ14_00086"
    assert chat_b["context_cluster_id"] == "cluster14"
    assert "-67.19 mm" in chat_b["answer"]

    r_mention = client.post(
        "/api/chat",
        json={"message": "Can you check kj12_00020 radar confidence?"},
    )
    assert r_mention.status_code == 200
    assert r_mention.json()["context_building_id"] == "KJ12_00020"

    r_cluster = client.post(
        "/api/chat",
        json={"message": "Which buildings should engineers inspect first?", "cluster_id": "cluster14"},
    )
    assert r_cluster.status_code == 200
    assert r_cluster.json()["context_cluster_id"] == "cluster14"
    assert "Top Priority Buildings" in r_cluster.json()["answer"]
    print("[PASS] POST /api/chat (building context, ID auto-detect, cluster overview)")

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
    }
    assert expected.issubset(paths), f"Missing OpenAPI paths: {expected - paths}"
    print("[PASS] OpenAPI /docs schema verified:", sorted(paths))


if __name__ == "__main__":
    run_verification()
