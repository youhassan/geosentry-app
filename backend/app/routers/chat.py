"""Context-aware chat endpoint (plug-and-play wrapper around rag_service)."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException

from app.schemas import ChatRequest, ChatResponse
from app.services.data_loader import data_loader
from app.services.rag_service import ask_rag

router = APIRouter(prefix="/api/chat", tags=["chat"])

BUILDING_ID_PATTERN = re.compile(r"\b([A-Za-z]{2}\d+_\d+)\b")


@router.post("", response_model=ChatResponse)
def chat_with_assistant(payload: ChatRequest) -> dict:
    """Answer user questions with automatic selected-building and cluster context."""
    resolved_building_id = payload.building_id
    building_feature = None

    if resolved_building_id:
        building_feature = data_loader.get_building_feature(resolved_building_id)
        if building_feature is None:
            raise HTTPException(
                status_code=404,
                detail=f"Building '{resolved_building_id}' not found",
            )
    else:
        match = BUILDING_ID_PATTERN.search(payload.message)
        if match:
            candidate_id = match.group(1).upper()
            candidate_feat = data_loader.get_building_feature(candidate_id)
            if candidate_feat is not None:
                resolved_building_id = candidate_id
                building_feature = candidate_feat

    building_props = building_feature["properties"] if building_feature else None

    resolved_cluster_id = payload.cluster_id
    if not resolved_cluster_id and building_props:
        resolved_cluster_id = building_props.get("cluster_id")

    cluster_summary = None
    if resolved_cluster_id:
        cluster_summary = data_loader.get_cluster(resolved_cluster_id)
        if cluster_summary is None and payload.cluster_id:
            raise HTTPException(
                status_code=404,
                detail=f"Cluster '{payload.cluster_id}' not found",
            )

    all_clusters = data_loader.get_clusters()
    top_risk = data_loader.get_top_risk_buildings(
        cluster_id=resolved_cluster_id, limit=5
    )

    rag_result = ask_rag(
        question=payload.message,
        building_data=building_props,
        cluster_summary=cluster_summary,
        all_clusters=all_clusters,
        top_risk_buildings=top_risk,
        history=[item.model_dump() for item in payload.history],
    )

    return {
        "answer": rag_result["answer"],
        "sources": rag_result.get("sources", []),
        "mode": rag_result.get("mode", "placeholder"),
        "context_building_id": resolved_building_id,
        "context_cluster_id": resolved_cluster_id,
    }
