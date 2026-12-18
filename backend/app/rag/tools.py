"""Exact-number tools over the project outputs. The AI calls these instead of guessing numbers.

Every function returns plain JSON-friendly dicts/lists. Plot functions save a PNG and return its path.
"""
import re
import threading
import uuid
import warnings
from functools import lru_cache

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config
from . import retrieval

_PLOT_LOCK = threading.Lock()

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

TIER_ORDER = ["P1 - Critical (Direct Hit)", "P2 - High (Fallback Zone)", "P3 - Watchlist", "P4 - Normal"]
TIER_COLORS = {"P1 - Critical (Direct Hit)": "#d62728", "P2 - High (Fallback Zone)": "#ff7f0e",
               "P3 - Watchlist": "#f1c40f", "P4 - Normal": "#2ecc71"}


# ------------------------------------------------------------------ loading
@lru_cache(maxsize=1)
def load():
    ranked = pd.read_csv(config.RANKED_CSV)
    feats, ts = [], []
    for f in sorted(config.CLUSTER_DATA_DIR.glob("building_features_*.csv")):
        cid = re.search(r"(cluster\d+)", f.name).group(1)
        d = pd.read_csv(f); d["cluster_id"] = cid; feats.append(d)
    for f in sorted(config.CLUSTER_DATA_DIR.glob("building_timeseries_*.csv")):
        cid = re.search(r"(cluster\d+)", f.name).group(1)
        d = pd.read_csv(f); d["cluster_id"] = cid; ts.append(d)
    feats = pd.concat(feats, ignore_index=True) if feats else pd.DataFrame()
    ts = pd.concat(ts, ignore_index=True) if ts else pd.DataFrame()
    forecast = pd.read_csv(config.FORECAST_CSV) if config.FORECAST_CSV.exists() else pd.DataFrame()
    return ranked, feats, ts, forecast


def _date_cols(df):
    return sorted(c for c in df.columns if c.startswith("d_"))


def _clean(v):
    if isinstance(v, (np.floating, float)):
        return None if np.isnan(v) else round(float(v), 3)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def _row_dict(row, cols=None):
    cols = cols or row.index
    return {c: _clean(row[c]) for c in cols if c in row.index}


def normalize_building_id(text: str):
    """Accepts KJ12_00020, kj12-20, 12_20 ... and returns KJ12_00020 (or None)."""
    m = re.search(r"(?:kj)?\s*0*(\d{1,2})\s*[_\-\s]\s*0*(\d{1,5})", str(text).lower())
    if not m:
        return None
    return f"KJ{int(m.group(1)):02d}_{int(m.group(2)):05d}"


# ------------------------------------------------------------------ explanations
def explain_priority(r) -> dict:
    """Replays assign_priority() of multi_cluster_anomely.py for one building row."""
    direct_hit = (r["join_type"] == "buffer") and (r["min_dist_m"] <= 15.0)
    sub_trend = r["trend_vel_mm_yr"] <= -5.0
    sub_recent = r["vel_last_120d_mm_yr"] <= -8.0
    sev_trend = r["trend_vel_mm_yr"] <= -9.0
    sev_recent = r["vel_last_120d_mm_yr"] <= -10.0
    model_high = r["final_risk_score"] >= 0.35
    subsiding = sub_trend or sub_recent
    severe = sev_trend or sev_recent
    high = model_high or severe
    reasons = [
        f"trend_vel_mm_yr = {r['trend_vel_mm_yr']:.2f} -> {'<= -5 (subsiding)' if sub_trend else '> -5'}"
        f"{' and <= -9 (severe_physical)' if sev_trend else ''}",
        f"vel_last_120d_mm_yr = {r['vel_last_120d_mm_yr']:.2f} -> {'<= -8 (subsiding)' if sub_recent else '> -8'}"
        f"{' and <= -10 (severe_physical)' if sev_recent else ''}",
        f"final_risk_score (model) = {r['final_risk_score']:.3f} -> {'>= 0.35 (model says high)' if model_high else '< 0.35 (model does NOT flag it)'}",
        f"join_type = {r['join_type']}, min_dist_m = {r['min_dist_m']:.1f} -> direct_hit = {direct_hit}",
        f"cusum_alert = {bool(r['cusum_alert'])}"
        f"{' (change date ' + str(r['changepoint_date']) + ')' if isinstance(r['changepoint_date'], str) and r['changepoint_date'] != 'None' else ''}",
    ]
    if high and subsiding:
        driver = ("model AND speed rule" if (model_high and severe) else
                  "model score" if model_high else "speed rule only (severe_physical), not the model")
    elif subsiding or bool(r["cusum_alert"]):
        driver = "subsiding or CUSUM alert, but not high risk"
    else:
        driver = "no rule triggered"
    return {"tier": r["priority_tier"], "decided_by": driver, "checks": reasons}


# ------------------------------------------------------------------ tools
def project_overview() -> dict:
    """High-level numbers: buildings, radar pixels, tiers and velocities per cluster."""
    ranked, feats, ts, forecast = load()
    per = []
    for cid, g in ranked.groupby("cluster_id"):
        per.append({
            "cluster_id": cid, "buildings": len(g), "unique_radar_pixels": int(g["unique_ps_id"].nunique()),
            "tiers": {t: int((g["priority_tier"] == t).sum()) for t in TIER_ORDER},
            "trend_vel_mm_yr": {"min": _clean(g["trend_vel_mm_yr"].min()), "median": _clean(g["trend_vel_mm_yr"].median()),
                                "max": _clean(g["trend_vel_mm_yr"].max())},
            "buildings_per_pixel_avg": round(len(g) / g["unique_ps_id"].nunique(), 1),
            "direct_buffer_join": int((g["join_type"] == "buffer").sum()),
        })
    dates = _date_cols(ts)
    fc_clusters = (
        sorted(forecast["cluster_id"].dropna().unique().tolist())
        if len(forecast) and "cluster_id" in forecast.columns
        else (["cluster14"] if len(forecast) else [])
    )
    return {
        "total_buildings": len(ranked), "total_unique_radar_pixels": int(ranked["unique_ps_id"].nunique()),
        "tiers_total": {t: int((ranked["priority_tier"] == t).sum()) for t in TIER_ORDER},
        "period": f"{dates[0][2:]} to {dates[-1][2:]}" if dates else None, "n_dates": len(dates),
        "satellite": "Sentinel-1, ascending track, processed with ASF HyP3 + MintPy (LOS displacement, mm)",
        "per_cluster": per,
        "forecast_available_for": ", ".join(fc_clusters) if fc_clusters else "none",
    }


def get_building(building_id: str) -> dict:
    """All numbers for one building + why it got its tier + who shares its radar pixel + forecast if any."""
    ranked, feats, ts, forecast = load()
    bid = normalize_building_id(building_id) or building_id
    hit = ranked[ranked["building_id"] == bid]
    if hit.empty:
        return {"error": f"building {building_id} not found", "example_ids": ranked["building_id"].head(5).tolist()}
    r = hit.iloc[0]
    sharing = ranked[ranked["unique_ps_id"] == r["unique_ps_id"]]
    out = {
        "building": _row_dict(r),
        "why_this_tier": explain_priority(r),
        "radar_pixel": {"unique_ps_id": r["unique_ps_id"], "buildings_sharing_this_pixel": len(sharing),
                        "note": "all buildings sharing a pixel have identical motion values"},
        "rank_in_cluster_by_final_risk_score": int((ranked[ranked["cluster_id"] == r["cluster_id"]]["final_risk_score"]
                                                    > r["final_risk_score"]).sum()) + 1,
    }
    f = feats[(feats["building_id"] == bid) & (feats["cluster_id"] == r["cluster_id"])]
    if not f.empty:
        out["extra_features"] = _row_dict(f.iloc[0], ["accel_full_mm_yr2", "seasonal_amp_mm", "residual_std_mm",
                                                      "vel_mean_mm_yr", "neighbor_count_m", "rectangularity",
                                                      "perimeter_m", "peak_vel_delta_120d_mm_yr", "peak_vel_delta_date"])
    if len(forecast):
        fc = forecast[forecast["building_id"] == bid]
        if not fc.empty:
            out["forecast_2021"] = _row_dict(
                fc.iloc[0],
                [
                    "selected_model",
                    "detected_knot_yr",
                    "backtest_rmse_mm",
                    "forecast_6m_delta_mm",
                    "forecast_12m_delta_mm",
                    "projected_end2021_net_mm",
                    "end_2020_residual_mm",
                    "late_2020_breach_95ci",
                    "status_2021",
                ],
            )
    return out


def query_buildings(cluster_id: str = "", priority_tier: str = "", join_type: str = "",
                    sort_by: str = "final_risk_score", ascending: bool = False, top_n: int = 10,
                    max_trend_vel: float = None, min_final_risk_score: float = None) -> dict:
    """Filter/sort buildings. priority_tier can be 'P1','P2','P3','P4'."""
    ranked = load()[0]
    d = ranked.copy()
    if cluster_id:
        cid = cluster_id.lower().replace(" ", "")
        cid = cid if cid.startswith("cluster") else f"cluster{re.sub(r'[^0-9]', '', cid)}"
        d = d[d["cluster_id"] == cid]
    if priority_tier:
        d = d[d["priority_tier"].str.startswith(priority_tier.upper()[:2])]
    if join_type:
        d = d[d["join_type"] == join_type]
    if max_trend_vel is not None:
        d = d[d["trend_vel_mm_yr"] <= max_trend_vel]
    if min_final_risk_score is not None:
        d = d[d["final_risk_score"] >= min_final_risk_score]
    if sort_by not in d.columns:
        sort_by = "final_risk_score"
    d = d.sort_values(sort_by, ascending=ascending)
    cols = ["building_id", "cluster_id", "unique_ps_id", "priority_tier", "join_type", "min_dist_m",
            "trend_vel_mm_yr", "vel_last_120d_mm_yr", "net_disp_mm", "neighborhood_z_score", "final_risk_score"]
    top_n = int(max(1, min(top_n or 10, 50)))
    return {"matches": len(d), "unique_radar_pixels_in_matches": int(d["unique_ps_id"].nunique()),
            "rows": [_row_dict(r, cols) for _, r in d.head(top_n).iterrows()]}


def radar_point(unique_ps_id: str) -> dict:
    """One radar pixel: its motion numbers and every building linked to it."""
    ranked = load()[0]
    uid = unique_ps_id.strip()
    g = ranked[ranked["unique_ps_id"] == uid]
    if g.empty:
        g = ranked[ranked["ps_ids"] == uid]
        if g["cluster_id"].nunique() > 1:
            return {"error": f"{uid} exists in several clusters; use e.g. cluster14_{uid}",
                    "options": sorted(g["unique_ps_id"].unique().tolist())}
    if g.empty:
        return {"error": f"radar pixel {unique_ps_id} not found"}
    r = g.iloc[0]
    return {"unique_ps_id": r["unique_ps_id"], "cluster_id": r["cluster_id"],
            "motion": _row_dict(r, ["trend_vel_mm_yr", "vel_last_120d_mm_yr", "vel_delta_120d_mm_yr", "net_disp_mm",
                                    "cusum_ratio", "cusum_alert", "changepoint_date", "mean_coherence", "lof_score"]),
            "buildings": len(g), "tiers": g["priority_tier"].value_counts().to_dict(),
            "building_ids": g["building_id"].tolist()}


def compare_clusters() -> dict:
    """Side-by-side comparison of the clusters, including their MintPy reference dates."""
    ranked, feats, ts, _ = load()
    rows = []
    for cid, g in ranked.groupby("cluster_id"):
        t = ts[ts["cluster_id"] == cid]
        dc = [c for c in _date_cols(t) if t[c].notna().all()]
        ref = [c[2:] for c in dc if (t[c] == 0).all()]
        px = g.drop_duplicates("unique_ps_id")
        rows.append({
            "cluster_id": cid, "buildings": len(g), "radar_pixels": int(px.shape[0]),
            "median_trend_vel_mm_yr": _clean(px["trend_vel_mm_yr"].median()),
            "fastest_trend_vel_mm_yr": _clean(px["trend_vel_mm_yr"].min()),
            "median_net_disp_mm": _clean(px["net_disp_mm"].median()),
            "share_P1_P2": round(float((g["priority_code"] <= 2).mean()), 3),
            "median_neighborhood_z": _clean(g["neighborhood_z_score"].median()),
            "cusum_alert_pixels": int(px["cusum_alert"].sum()),
            "mintpy_reference_date": ref[0] if ref else "unknown", "n_dates": len(dc),
        })
    return {"clusters": rows,
            "warning": "Each cluster was processed in its own MintPy run (different reference pixel/date), so "
                       "absolute velocities between clusters are not on exactly the same reference."}


def quality_checks(cluster_id: str = "") -> dict:
    """Automatic data/model checks with a suggestion for each problem found."""
    ranked, feats, ts, _ = load()
    d = ranked if not cluster_id else ranked[ranked["cluster_id"] == query_cluster(cluster_id)]
    f = feats if not cluster_id else feats[feats["cluster_id"] == query_cluster(cluster_id)]
    out = []
    bpp = len(d) / max(d["unique_ps_id"].nunique(), 1)
    out.append({"check": "buildings per radar pixel", "value": round(bpp, 1),
                "status": "WARN" if bpp > 2 else "OK",
                "detail": f"{len(d)} buildings share {d['unique_ps_id'].nunique()} pixels (≈80 m).",
                "suggestion": "Use HyP3 looks 10x2 (≈40 m) or 5x1 (≈20 m). See limitation L1."})
    fb = float((d["join_type"] == "nearest_fallback").mean())
    out.append({"check": "nearest_fallback share", "value": round(fb, 3), "status": "WARN" if fb > 0.5 else "OK",
                "detail": f"{fb:.0%} of buildings borrowed a pixel up to 45 m away.", "suggestion": "Higher resolution (L1)."})
    hp = d[d["priority_code"] <= 2]
    rule_only = int((hp["final_risk_score"] < 0.35).sum())
    out.append({"check": "P1/P2 decided by speed rule only", "value": rule_only,
                "status": "WARN" if rule_only else "OK",
                "detail": f"{rule_only} of {len(hp)} P1/P2 buildings have final_risk_score < 0.35.",
                "suggestion": "Report rule-based and model-based flags separately; justify thresholds (L4)."})
    zero = [c for c in ["diff_tilt_mm_yr", "tilt_gradient_mm_yr_per_m", "vel_std_internal_mm_yr"]
            if c in f.columns and f[c].nunique() <= 1]
    out.append({"check": "tilt features constant", "value": zero, "status": "WARN" if zero else "OK",
                "detail": "Tilt/differential-settlement features carry no information with one pixel per building.",
                "suggestion": "Need ≥2 pixels per building to compute angular distortion (L1)."})
    if "vel_mean_mm_yr" in f.columns and "trend_vel_mm_yr" in f.columns:
        diff = float((f["vel_mean_mm_yr"] - f["trend_vel_mm_yr"]).median())
        out.append({"check": "MintPy velocity vs time-series trend", "value": round(diff, 2),
                    "status": "WARN" if abs(diff) > 2 else "OK",
                    "detail": f"median(vel_mean_mm_yr − trend_vel_mm_yr) = {diff:.2f} mm/yr.",
                    "suggestion": "Export velocity and time series from the same MintPy file; deramp = no (L3)."})
    refs = compare_clusters()["clusters"]
    rd = {r["cluster_id"]: r["mintpy_reference_date"] for r in refs}
    out.append({"check": "same reference across clusters", "value": rd,
                "status": "WARN" if len(set(rd.values())) > 1 else "OK",
                "detail": "Different reference dates mean separate MintPy runs.", "suggestion": "Single MintPy run (L2)."})
    return {"scope": cluster_id or "all clusters", "checks": out}


def query_cluster(text: str) -> str:
    t = text.lower().replace(" ", "")
    return t if t.startswith("cluster") else f"cluster{re.sub(r'[^0-9]', '', t)}"


def search_knowledge(query: str, top_k: int = 5) -> dict:
    """Search knowledge files, project scripts and notebooks (write the query in English keywords)."""
    return {"query": query, "results": retrieval.search(query, top_k=int(top_k or 5))}


# ------------------------------------------------------------------ plots
def _new_png(prefix):
    return config.PLOTS_DIR / f"{prefix}_{uuid.uuid4().hex[:8]}.png"


def plot_timeseries(ids: list) -> dict:
    """Plot displacement curves for building IDs and/or unique radar pixel IDs (max 8)."""
    ranked, _, ts, _ = load()
    curves = {}
    for raw in (ids or [])[:8]:
        uid = None
        bid = normalize_building_id(raw)
        if bid and (ranked["building_id"] == bid).any():
            uid = ranked.loc[ranked["building_id"] == bid, "unique_ps_id"].iloc[0]
            label_b = bid
        elif (ranked["unique_ps_id"] == raw).any():
            uid, label_b = raw, None
        if uid is None or uid in curves:
            continue
        cid, ps = uid.split("_", 1)
        row = ts[(ts["cluster_id"] == cid) & (ts["ps_ids"] == ps)]
        if row.empty:
            continue
        dc = [c for c in _date_cols(row) if row[c].notna().all()]
        vel = ranked.loc[ranked["unique_ps_id"] == uid, "trend_vel_mm_yr"].iloc[0]
        n = int((ranked["unique_ps_id"] == uid).sum())
        curves[uid] = (pd.to_datetime([c[2:] for c in dc]), row.iloc[0][dc].astype(float).values,
                       f"{uid}{' (' + label_b + ')' if label_b else ''} | {vel:.2f} mm/yr | {n} bldgs")
    if not curves:
        return {"error": "no valid building or pixel IDs"}
    with _PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(11, 4.5))
        for x, y, lab in curves.values():
            ax.plot(x, y, "-o", ms=2, lw=1.3, label=lab)
        ax.axhline(0, color="gray", lw=0.6)
        ax.set_ylabel("LOS displacement (mm)"); ax.set_title("Sentinel-1 displacement time series")
        ax.grid(alpha=0.3); ax.legend(fontsize=8)
        p = _new_png("ts"); fig.tight_layout(); fig.savefig(p, dpi=120); plt.close(fig)
    return {"image": str(p), "plotted": list(curves.keys())}


def plot_cluster_map(cluster_id: str, color_by: str = "priority_tier") -> dict:
    """Map of one cluster's buildings coloured by priority tier or by a numeric column."""
    ranked = load()[0]
    cid = query_cluster(cluster_id)
    g = ranked[ranked["cluster_id"] == cid]
    if g.empty:
        return {"error": f"{cluster_id} not found", "clusters": sorted(ranked["cluster_id"].unique())}
    with _PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(7.5, 6.5))
        if color_by == "priority_tier" or color_by not in g.columns:
            for t in reversed(TIER_ORDER):
                s = g[g["priority_tier"] == t]
                ax.scatter(s["centroid_lon"], s["centroid_lat"], s=s["area_m2"] * 0.8 + 10, c=TIER_COLORS[t],
                           edgecolors="k", lw=0.5, label=f"{t[:2]} ({len(s)})")
            ax.legend()
        else:
            sc = ax.scatter(g["centroid_lon"], g["centroid_lat"], s=g["area_m2"] * 0.8 + 10, c=g[color_by],
                            cmap="RdBu", edgecolors="k", lw=0.5)
            plt.colorbar(sc, ax=ax, label=color_by)
        ax.set_title(f"{cid} – {len(g)} buildings (size = area)")
        ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude"); ax.ticklabel_format(useOffset=False); ax.grid(alpha=0.3)
        p = _new_png("map"); fig.tight_layout(); fig.savefig(p, dpi=120); plt.close(fig)
    return {"image": str(p), "cluster_id": cid}


# registry used by the agent
TOOLS = {
    "project_overview": project_overview,
    "get_building": get_building,
    "query_buildings": query_buildings,
    "radar_point": radar_point,
    "compare_clusters": compare_clusters,
    "quality_checks": quality_checks,
    "search_knowledge": search_knowledge,
    "plot_timeseries": plot_timeseries,
    "plot_cluster_map": plot_cluster_map,
}
