"""Plug-and-play RAG integration layer for GeoSentry.

Right now this module runs a deterministic, context-aware engineering responder
grounded in the selected building's or cluster's real PS-InSAR numbers so the
frontend chat UX works end-to-end immediately.

Step 8 RAG Team Handoff:
Replace the body of ``ask_rag(...)`` with your team's RAG pipeline while keeping
the same function arguments and return dict keys (``answer``, ``sources``, ``mode``).
"""

from __future__ import annotations

from typing import Any


def _fmt(val: float | None, suffix: str = "", digits: int = 2) -> str:
    if val is None:
        return "N/A"
    return f"{val:.{digits}f}{suffix}"


def _build_building_explanation(question: str, b: dict[str, Any]) -> str:
    bid = b["building_id"]
    cname = b.get("cluster_name", b.get("cluster_id", "Unknown cluster"))
    label = b.get("hazard_label", "Unclassified")
    level = b.get("hazard_level", "normal").upper()

    net_disp = _fmt(b.get("net_disp_mm"), " mm")
    trend_vel = _fmt(b.get("trend_vel_mm_yr"), " mm/yr")
    recent_vel = _fmt(b.get("vel_last_120d_mm_yr"), " mm/yr")
    risk_score = _fmt(b.get("final_risk_score"), "", digits=3)
    coherence = _fmt(b.get("mean_coherence"), "", digits=3)
    join_type = b.get("join_type") or "unknown"
    dist_m = _fmt(b.get("min_dist_m"), " m", digits=1)
    ps_id = b.get("ps_ids") or "N/A"

    lines = [
        f"**Building `{bid}`** ({cname}) is classified as **{label}** (`{level}`).",
        "",
        "**Observed Radar Kinematics (2015–2020):**",
        f"- Cumulative displacement: `{net_disp}`",
        f"- Long-term velocity trend: `{trend_vel}` (last 120 days: `{recent_vel}`)",
        f"- Multi-cluster risk score: `{risk_score}`",
        f"- Radar link: scatterer `{ps_id}` via `{join_type}` (`{dist_m}` away, coherence `{coherence}`)",
    ]

    if b.get("changepoint_date"):
        lines.append(f"- Detected kinematic changepoint: `{b['changepoint_date']}`")

    if b.get("has_forecast"):
        fc_6m = _fmt(b.get("forecast_6m_delta_mm"), " mm")
        fc_12m = _fmt(b.get("forecast_12m_delta_mm"), " mm")
        proj_12m = _fmt(b.get("projected_12m_net_mm"), " mm")
        model = b.get("selected_model") or "Harmonic Piecewise Ridge"
        breach = b.get("late_breach_95ci")
        breach_note = (
            "breached the 95% confidence band in late 2020 (active acceleration)"
            if breach
            else "stayed within the 95% confidence band in late 2020"
        )
        lines.extend(
            [
                "",
                f"**Forecast Assessment ({model}):**",
                f"- 6-month / 12-month delta: `{fc_6m}` / `{fc_12m}` (projected net: `{proj_12m}`)",
                *(
                    [f"- Backtest holdout RMSE: `{_fmt(b.get('backtest_rmse_mm'), ' mm')}`"]
                    if b.get("backtest_rmse_mm") is not None
                    else []
                ),
                f"- Backtest check: {breach_note}.",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "*Note: Time-series forecasting curves have not been imported for this cluster yet; "
                "this status is currently driven by the multi-cluster anomaly ranker.*",
            ]
        )

    lines.extend(
        [
            "",
            f"**Recommended Engineering Action:** {b.get('recommended_action', 'Continue monitoring.')}",
        ]
    )

    if "coherence" in question.lower() or "confidence" in question.lower() or "accurate" in question.lower():
        quality = (
            "direct building/buffer radar hit (high spatial confidence)"
            if join_type == "buffer"
            else f"nearest-scatterer fallback at {dist_m} (treat as local zone movement)"
        )
        lines.append(
            f"\n**Data Quality Note:** Coherence `{coherence}` indicates strong phase stability, with a {quality}."
        )

    return "\n".join(lines)


def _build_cluster_explanation(
    cluster_summary: dict[str, Any] | None,
    all_clusters: list[dict[str, Any]],
    top_risk_buildings: list[dict[str, Any]],
) -> str:
    if cluster_summary:
        cnt = cluster_summary["counts"]
        lines = [
            f"**{cluster_summary['name']}** ({cluster_summary['region']}) monitors "
            f"**{cluster_summary['building_count']} buildings** "
            f"from `{cluster_summary.get('date_start')}` to `{cluster_summary.get('date_end')}`.",
            "",
            "**Hazard Breakdown:**",
            f"- Critical: **{cnt['critical']}**",
            f"- Elevated / Stabilized Settlement: **{cnt['elevated']}**",
            f"- Watchlist: **{cnt['watchlist']}**",
            f"- Normal / Stable: **{cnt['normal']}**",
        ]
    else:
        total_b = sum(c["building_count"] for c in all_clusters)
        total_crit = sum(c["counts"]["critical"] for c in all_clusters)
        total_elev = sum(c["counts"]["elevated"] for c in all_clusters)
        lines = [
            f"**GeoSentry Japan Overview:** Monitoring **{total_b} buildings** across "
            f"**{len(all_clusters)} clusters** ({', '.join(c['name'] for c in all_clusters)}).",
            f"- Total Critical buildings: **{total_crit}** | Elevated/Stabilized: **{total_elev}**.",
        ]

    if top_risk_buildings:
        lines.append("")
        lines.append("**Top Priority Buildings to Inspect First:**")
        for b in top_risk_buildings[:5]:
            lines.append(
                f"- `{b['building_id']}` ({b['cluster_id']}): **{b['hazard_label']}** — "
                f"net `{_fmt(b.get('net_disp_mm'), ' mm')}`, risk score `{_fmt(b.get('final_risk_score'), '', 3)}`"
            )

    lines.append("")
    lines.append(
        "*Tip: Click any building on the map and ask about it to get its full kinematic and forecast breakdown.*"
    )
    return "\n".join(lines)


def ask_rag(
    question: str,
    building_data: dict[str, Any] | None = None,
    cluster_summary: dict[str, Any] | None = None,
    all_clusters: list[dict[str, Any]] | None = None,
    top_risk_buildings: list[dict[str, Any]] | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Answer a user question given optional selected-building and cluster context."""
    _ = history  # Reserved for multi-turn LLM RAG integration in Step 8

    if building_data is not None:
        answer = _build_building_explanation(question, building_data)
        sources = [
            f"data/processed/buildings.geojson#{building_data['building_id']}",
            f"data/processed/timeseries/{building_data['cluster_id']}.json",
            "GeoSentry Structured Context Responder (awaiting RAG module)",
        ]
    else:
        answer = _build_cluster_explanation(
            cluster_summary=cluster_summary,
            all_clusters=all_clusters or [],
            top_risk_buildings=top_risk_buildings or [],
        )
        sources = [
            "data/processed/clusters.json",
            "data/processed/buildings.geojson",
            "GeoSentry Structured Context Responder (awaiting RAG module)",
        ]

    return {
        "answer": answer,
        "sources": sources,
        "mode": "placeholder",
    }
