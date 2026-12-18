"""Agentic RAG integration service powering Radar Sweep in GeoSentry.

Connects FastAPI's ``/api/chat`` endpoint to the teammate's Radar Sweep RAG engine
(``app.rag``: Gemini function-calling + exact pandas data tools + BM25 knowledge
search), with automatic offline report + BM25 fallback when no ``GEMINI_API_KEY``
is configured yet.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.config import settings
from app.rag import agent as rag_agent
from app.rag import config as rag_config
from app.rag import reports as rag_reports
from app.rag import retrieval as rag_retrieval
from app.rag import tools as rag_tools

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_CLUSTER_MENTION_RE = re.compile(r"cluster\s*0*(\d{1,2})|منطقة\s*(\d{1,2})", re.IGNORECASE)
_PLOT_REQUEST_RE = re.compile(
    r"\b(plot|chart|graph|draw|map|figure|visuali[sz]e)\b|رسم|ارسم|شارت|جراف|خريطة",
    re.IGNORECASE,
)


def detect_language(question: str, requested_lang: str = "auto") -> str:
    """Resolve response language ('en' or 'ar') from user toggle or prompt script."""
    if requested_lang in ("en", "ar"):
        return requested_lang
    return "ar" if _ARABIC_RE.search(question) else "en"


def get_rag_status() -> dict[str, Any]:
    """Return server-side RAG readiness and BM25 index statistics."""
    stats = rag_retrieval.index_stats()
    return {
        "assistant_name": "Radar Sweep",
        "has_server_api_key": bool(settings.gemini_api_key),
        "default_model": settings.gemini_model or rag_config.DEFAULT_MODEL,
        "fast_model": settings.gemini_fast_model or rag_config.FAST_MODEL,
        "knowledge_chunks": int(stats.get("chunks", 0)),
    }


def _to_plot_urls(image_paths: list[str]) -> list[str]:
    urls: list[str] = []
    for raw in image_paths:
        if not raw:
            continue
        p = Path(raw)
        if p.exists():
            urls.append(f"/api/chat/plots/{p.name}")
    return urls


def _extract_sources_and_tools(tool_log: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    tools_used: list[str] = []
    sources: list[str] = []

    for entry in tool_log:
        tname = entry.get("tool")
        if tname and tname not in tools_used:
            tools_used.append(tname)
        if tname and tname not in sources:
            sources.append(tname)

    return sources, tools_used


def _format_cluster_comparison(lang: str) -> str:
    comp = rag_tools.compare_clusters()
    rows = comp["clusters"]
    if lang == "ar":
        lines = [
            "## مقارنة بين المناطق التلاتة (Kujukuri Clusters)",
            "| المنطقة | المباني | نقط الرادار | وسيط السرعة (مم/سنة) | أسرع هبوط (مم/سنة) | نسبة P1+P2 | تاريخ مرجع MintPy |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            lines.append(
                f"| `{r['cluster_id']}` | {r['buildings']} | {r['radar_pixels']} | "
                f"{r['median_trend_vel_mm_yr']} | {r['fastest_trend_vel_mm_yr']} | "
                f"{r['share_P1_P2']:.0%} | {r['mintpy_reference_date']} |"
            )
        lines.append("")
        lines.append(
            "⚠️ **ملاحظة مهمة:** كل منطقة اتعالجت في تشغيلة MintPy منفصلة بتاريخ ونقطة مرجع مختلفين، "
            "فالمقارنة المباشرة بين السرعات المطلقة لازم تاخد اختلاف المرجع في الاعتبار."
        )
        return "\n".join(lines)

    lines = [
        "## Side-by-Side Cluster Comparison",
        "| Cluster | Buildings | Radar Pixels | Median Vel (mm/yr) | Fastest Vel (mm/yr) | P1+P2 Share | MintPy Ref Date |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['cluster_id']}` | {r['buildings']} | {r['radar_pixels']} | "
            f"{r['median_trend_vel_mm_yr']} | {r['fastest_trend_vel_mm_yr']} | "
            f"{r['share_P1_P2']:.0%} | {r['mintpy_reference_date']} |"
        )
    lines.append("")
    lines.append(f"⚠️ **Reference Note:** {comp['warning']}")
    return "\n".join(lines)


def _offline_fallback(
    question: str,
    lang: str,
    building_data: dict[str, Any] | None,
    cluster_summary: dict[str, Any] | None,
    error_note: str | None = None,
) -> dict[str, Any]:
    """Answer deterministically using Radar Sweep's local tools, reports, and BM25 index."""
    quick = rag_agent.small_talk(question, lang)
    if quick:
        return {
            "answer": quick,
            "sources": [],
            "tools_used": [],
            "images": [],
            "mode": "offline_report",
            "model_used": "offline",
        }

    q_low = question.lower()
    want_plot = bool(_PLOT_REQUEST_RE.search(question))
    explicit_bid = rag_tools.normalize_building_id(question)
    active_bid = explicit_bid or (building_data["building_id"] if building_data else None)

    cluster_match = _CLUSTER_MENTION_RE.search(question)
    explicit_cid = (
        f"cluster{cluster_match.group(1) or cluster_match.group(2)}"
        if cluster_match
        else None
    )
    active_cid = explicit_cid or (cluster_summary["cluster_id"] if cluster_summary else None)

    # 1. Quality checks / limitations / improvements
    if re.search(
        r"improv|suggest|weak|limitation|quality|check|تحسين|نحس|اقتراح|ضعف|عيوب|مشاكل|الدكاترة|فحص",
        q_low,
    ):
        md = rag_reports.checks_report(explicit_cid or "", lang=lang)
        hits = rag_retrieval.search("limitations L1 L2 L3 L4 suggestions improve", top_k=2)
        src = ["quality_checks", *[h["source"] for h in hits]]
        if error_note:
            md = f"> {error_note}\n\n{md}"
        return {
            "answer": md,
            "sources": list(dict.fromkeys(src)),
            "tools_used": ["quality_checks", "search_knowledge"],
            "images": [],
            "mode": "offline_report",
            "model_used": "offline",
        }

    # 2. Compare all clusters
    if re.search(r"compar|قارن|مقارن|all clusters|كل المناطق|التلات", q_low):
        md = _format_cluster_comparison(lang)
        if error_note:
            md = f"> {error_note}\n\n{md}"
        return {
            "answer": md,
            "sources": ["compare_clusters"],
            "tools_used": ["compare_clusters"],
            "images": [],
            "mode": "offline_report",
            "model_used": "offline",
        }

    # 3. Specific building report (explicitly named in message, or selected on map for building-related prompt)
    is_general_knowledge = bool(
        re.search(
            r"what is (insar|los|cusum|lof|mintpy|hyp3|coherence)|glossary|pipeline|how does the model|"
            r"يعني ايه|ما هو|ازاي الموديل|خطوات المشروع",
            q_low,
        )
    )
    if explicit_bid or (active_bid and not explicit_cid and not is_general_knowledge):
        target_bid = explicit_bid or active_bid
        assert target_bid is not None
        md, imgs = rag_reports.building_report(target_bid, lang=lang)
        plot_urls = _to_plot_urls(imgs) if want_plot else []
        if error_note:
            md = f"> {error_note}\n\n{md}"
        return {
            "answer": md,
            "sources": ["get_building", "knowledge/02_priority_rules_and_columns.md"],
            "tools_used": ["get_building"] + (["plot_timeseries"] if plot_urls else []),
            "images": plot_urls,
            "mode": "offline_report",
            "model_used": "offline",
        }

    # 4. Cluster report when asking about a specific cluster
    if explicit_cid or (
        active_cid
        and re.search(r"cluster|summary|overview|top|highest|منطقة|ملخص|أخطر|اعلى|أعلى", q_low)
    ):
        target_cid = explicit_cid or active_cid
        assert target_cid is not None
        md, imgs = rag_reports.cluster_report(target_cid, lang=lang)
        plot_urls = _to_plot_urls(imgs) if want_plot else []
        if error_note:
            md = f"> {error_note}\n\n{md}"
        return {
            "answer": md,
            "sources": ["project_overview", "compare_clusters", "query_buildings"],
            "tools_used": ["project_overview", "query_buildings"]
            + (["plot_cluster_map"] if plot_urls else []),
            "images": plot_urls,
            "mode": "offline_report",
            "model_used": "offline",
        }

    # 5. BM25 knowledge search over curated project docs & scripts
    ar_kw = " ".join(
        v for k, v in rag_agent._AR_HINTS.items() if k in question
    )
    eng_kw = " ".join(re.findall(r"[a-z][a-z0-9_]+", q_low))
    search_q = f"{eng_kw} {ar_kw}".strip() or "project pipeline overview priority tiers forecast"
    hits = rag_retrieval.search(search_q, top_k=3)

    if hits:
        header = (
            "**نتائج البحث في ملفات المعرفة الخاصة بالمشروع (وضع عدم الاتصال بـ Gemini):**"
            if lang == "ar"
            else "**Matched GeoSentry Knowledge Base Sections (Offline Report Mode):**"
        )
        sections = [header]
        for h in hits:
            sections.append(f"### {h['section']} (`{h['source']}`)\n{h['text'][:900]}")
        md = "\n\n".join(sections)
        sources = [h["source"] for h in hits]
    else:
        ov = rag_tools.project_overview()
        md = (
            f"**ملخص GeoSentry:** بنراقب **{ov['total_buildings']} مبنى** على **{ov['total_unique_radar_pixels']} نقطة رادار** "
            f"في الفترة `{ov['period']}` مع تنبؤات 2021 لـ `{ov['forecast_available_for']}`."
            if lang == "ar"
            else f"**GeoSentry Overview:** Monitoring **{ov['total_buildings']} buildings** across "
            f"**{ov['total_unique_radar_pixels']} radar pixels** (`{ov['period']}`), with 2021 forecasts for `{ov['forecast_available_for']}`."
        )
        sources = ["project_overview"]

    if error_note:
        md = f"> {error_note}\n\n{md}"

    return {
        "answer": md,
        "sources": list(dict.fromkeys(sources)),
        "tools_used": ["search_knowledge"],
        "images": [],
        "mode": "offline_report",
        "model_used": "offline",
    }


def ask_rag(
    question: str,
    building_data: dict[str, Any] | None = None,
    cluster_summary: dict[str, Any] | None = None,
    all_clusters: list[dict[str, Any]] | None = None,
    top_risk_buildings: list[dict[str, Any]] | None = None,
    history: list[dict[str, str]] | None = None,
    lang: str = "auto",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Run Radar Sweep agentic RAG with Gemini, or fall back cleanly to offline reports + BM25."""
    _ = (all_clusters, top_risk_buildings)
    resolved_lang = detect_language(question, lang)
    effective_key = (api_key or "").strip() or settings.gemini_api_key

    if not effective_key:
        return _offline_fallback(
            question=question,
            lang=resolved_lang,
            building_data=building_data,
            cluster_summary=cluster_summary,
        )

    # Enrich prompt with active map selection so prefetch & Gemini know what the user is inspecting
    enriched_question = question
    explicit_bid = rag_tools.normalize_building_id(question)
    if building_data and not explicit_bid:
        bid = building_data["building_id"]
        cid = building_data.get("cluster_id", "")
        enriched_question = (
            f"{question}\n\n[ACTIVE MAP SELECTION: Building {bid} in {cid} is currently selected on the map. "
            f"Use {bid} if the user refers to 'this building' or asks for an explanation without naming another ID.]"
        )
    elif cluster_summary and not _CLUSTER_MENTION_RE.search(question):
        cid = cluster_summary["cluster_id"]
        enriched_question = (
            f"{question}\n\n[ACTIVE MAP VIEW: Cluster {cid} is currently active on the map.]"
        )

    try:
        from google.genai import types

        assistant = rag_agent.Assistant(
            api_key=effective_key,
            model=settings.gemini_model or rag_config.DEFAULT_MODEL,
            fast_model=settings.gemini_fast_model or rag_config.FAST_MODEL,
        )
        assistant.lang = resolved_lang

        # Replay prior conversation turns (up to last 8 messages = 4 turns)
        if history:
            for item in history[-8:]:
                role = "model" if item.get("role") == "assistant" else "user"
                text = (item.get("content") or "").strip()
                if text:
                    assistant.history.append(
                        types.Content(
                            role=role,
                            parts=[types.Part.from_text(text=text)],
                        )
                    )

        res = assistant.ask(enriched_question)
        sources, tools_used = _extract_sources_and_tools(res.get("tool_log", []))
        return {
            "answer": res.get("text", ""),
            "sources": sources,
            "tools_used": tools_used,
            "images": _to_plot_urls(res.get("images", [])),
            "mode": "rag",
            "model_used": assistant.last_model,
        }
    except Exception as exc:
        code = getattr(exc, "code", None)
        reason = (
            f"Gemini API error ({code or type(exc).__name__}) — showing local Radar Sweep report instead."
            if resolved_lang == "en"
            else f"حصلت مشكلة في اتصال Gemini ({code or type(exc).__name__}) — ده التقرير المحلي من بيانات المشروع:"
        )
        return _offline_fallback(
            question=question,
            lang=resolved_lang,
            building_data=building_data,
            cluster_summary=cluster_summary,
            error_note=reason,
        )
