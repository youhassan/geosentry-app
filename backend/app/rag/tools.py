"""Exact-number tools over the project outputs. The AI calls these instead of guessing numbers.

Every function returns plain JSON-friendly dicts/lists. Plot functions save a PNG and return its path.
"""
import json
import re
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
    forecast = pd.DataFrame()
    new_fc = getattr(config, "FORECAST_ALL_CSV", None)
    if new_fc is not None and new_fc.exists():           # all clusters (multicluster_ts_forecasting.py)
        forecast = pd.read_csv(new_fc)
    elif config.FORECAST_CSV.exists():                    # fallback: cluster 14 only
        forecast = pd.read_csv(config.FORECAST_CSV)
    forecast = forecast.rename(columns=OLD_FORECAST_NAMES)
    return ranked, feats, ts, forecast


def reload():
    """Forget cached data and re-read everything (after a GitHub update)."""
    config.refresh()
    for f in (load, rules, gap_info, retrieval.build_index):
        f.cache_clear()


OLD_FORECAST_NAMES = {"projected_end2021_net_mm": "projected_12m_net_mm", "end_2020_residual_mm": "latest_holdout_residual_mm",
                      "late_2020_breach_95ci": "recent_breach_95ci", "status_2021": "forecast_status"}
FORECAST_COLS = ["selected_model", "backtest_rmse_mm", "detected_knot_yr", "forecast_6m_delta_mm",
                 "forecast_12m_delta_mm", "projected_12m_net_mm", "latest_holdout_residual_mm",
                 "recent_breach_95ci", "forecast_status"]


@lru_cache(maxsize=1)
def rules() -> dict:
    """Thresholds of assign_priority(), read from the team's script so they follow its changes."""
    out = {"direct_m": 15.0, "sub_trend": -5.0, "sub_recent": -8.0, "sev_trend": -9.0, "sev_recent": -10.0, "score": 0.35}
    try:
        code = config.ANOMALY_SCRIPT.read_text(encoding="utf-8")
        code = code[code.index("def assign_priority"):][:1200]
        num = r"\s*(-?\d+(?:\.\d+)?)"
        out["direct_m"] = float(re.search(r'min_dist_m"\]\s*<=' + num, code).group(1))
        out["score"] = float(re.search(r'final_risk_score"\]\s*>=' + num, code).group(1))
        for name, line in (("sub", "subsiding"), ("sev", "severe_physical")):
            l = re.search(rf"{line}\s*=.*", code).group(0)
            out[f"{name}_trend"] = float(re.search(r'trend_vel_mm_yr"\]\s*<=' + num, l).group(1))
            out[f"{name}_recent"] = float(re.search(r'vel_last_120d_mm_yr"\]\s*<=' + num, l).group(1))
    except Exception:
        pass
    return out


def _days(cols):
    return pd.to_datetime([c[2:] for c in cols], format="%Y%m%d")


@lru_cache(maxsize=1)
def gap_info() -> dict:
    """Longest hole in the image dates and the velocity before / after it, per radar point (simple line fit)."""
    ts = load()[2]
    if ts.empty:
        return {}
    dc = [c for c in _date_cols(ts) if ts[c].notna().all()]
    d = _days(dc)
    gaps = np.diff(d).astype("timedelta64[D]").astype(int)
    i = int(gaps.argmax())
    if gaps[i] <= 180:
        return {}
    eras = {"before_gap": dc[:i + 1], "after_gap": dc[i + 1:], "whole_record": dc}
    px = ts.drop_duplicates(["cluster_id", "ps_ids"])
    vel = {}
    for name, cols in eras.items():
        yr = (_days(cols) - d[0]).days.values / 365.25
        fit = np.polyfit(yr, px[cols].astype(float).values.T, 1)[0]
        vel[name] = dict(zip(px["cluster_id"] + "_" + px["ps_ids"], np.round(fit, 2)))
    return {"last_before": str(d[i].date()), "first_after": str(d[i + 1].date()), "days": int(gaps[i]),
            "n_before": i + 1, "n_after": len(dc) - i - 1, "vel": vel}


def _era_velocity(uid: str):
    g = gap_info()
    if not g or uid not in g["vel"]["before_gap"]:
        return None
    return {**{f"{k}_mm_yr": float(v[uid]) for k, v in g["vel"].items()},
            "note": f"No images between {g['last_before']} and {g['first_after']}; no image pair connects the two parts, so "
                    "movement during the gap is unknown and the whole-record velocity (used for the tiers) is probably too "
                    "slow. Quote before/after velocities too."}


def snapshot_markdown() -> str:
    """Facts of the data currently loaded, as a searchable knowledge file."""
    from . import github_sync
    o, r = project_overview(), rules()
    s = github_sync.load_state() if config.SOURCE == "github" else {}
    L = ["# Current data snapshot (always up to date)",
         "Data source: " + (", ".join(f"{v['repo']} commit {v['sha'][:7]} ({v['commit_date']})" for v in s.values())
                            or "local project folders"),
         f"Period {o['period']}, {o['n_dates']} dates, {o['total_buildings']} buildings, {o['total_unique_radar_pixels']} radar points.",
         f"Tiers now: {o['tiers_total']}.",
         f"If the README, docs or a notebook gives other numbers, they are older: use these.",
         "", "## Tier rules in the current script (assign_priority)",
         f"direct_hit = buffer join AND min_dist_m <= {r['direct_m']:g}; subsiding = trend <= {r['sub_trend']:g} OR last 120 days <= {r['sub_recent']:g}; "
         f"severe_physical = trend <= {r['sev_trend']:g} OR last 120 days <= {r['sev_recent']:g}; high = final_risk_score >= {r['score']:g} OR severe_physical. "
         "P1 = high+subsiding+direct_hit, P2 = high+subsiding, P3 = subsiding or CUSUM alert, P4 = rest."]
    for c in compare_clusters()["clusters"]:
        L += ["", f"## Current results of {c['cluster_id']}", json.dumps(c, ensure_ascii=False, default=str)]
    fs = forecast_summary()
    if "error" not in fs:
        L += ["", "## Current forecast summary, backtest accuracy and caveats", fs["method"],
              f"Status counts: {fs['status_total']}. Median backtest RMSE: {fs.get('backtest_rmse_mm_median_all')} mm."] + \
             [f"- {x}" for x in fs.get("caveats", [])]
    g = gap_info()
    if g:
        L += ["", "## Satellite data gap 2021-2025: why the tiers changed, main weakness of the current results", gap_text()]
    return "\n".join(L)


def gap_text() -> str:
    g, r = gap_info(), rules()
    ranked = load()[0]
    if not g:
        return ""
    med = {}
    for cid in sorted(ranked["cluster_id"].unique()):
        med[cid] = {k: round(float(np.median([x for u, x in v.items() if u.startswith(cid + "_")])), 2) for k, v in g["vel"].items()}
    n = {k: int(ranked["unique_ps_id"].map(v).le(r["sub_trend"]).sum()) for k, v in g["vel"].items()}
    return (f"No Sentinel-1 images were used between {g['last_before']} and {g['first_after']} ({g['days']} days). The scripts pair only "
            "images <= 48 days apart, so NO interferogram connects the two parts: the network is split and MintPy cannot measure "
            "the movement during the gap. The curves hardly move across it, as if the ground had stopped. That makes "
            "trend_vel_mm_yr, net_disp_mm and projected_12m_net_mm too small in size, and it is the likely main reason why far fewer "
            "buildings are P1/P2 than in the older 2015-2020 results. A lower tier now is NOT proof that the ground stabilised. "
            f"Median velocity per radar point in mm/yr (line fit): {med}. Buildings with velocity <= {r['sub_trend']:g} mm/yr: {n}. "
            "The new runs also use other reference points/dates than the 2015-2020 runs, so old and new values are not directly comparable. "
            "Suggestions: (1) compute velocity and tiers separately before and after the gap, (2) base the current risk on the "
            "after-gap part, (3) do not report total displacement across the gap, or bridge it with long-interval pairs / GNSS / levelling.")


def _forecast_clusters(forecast) -> list:
    if not len(forecast):
        return []
    if "cluster_id" in forecast.columns:
        return sorted(forecast["cluster_id"].dropna().unique().tolist())
    return ["cluster14"]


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
    """Replays assign_priority() of the team's anomaly script for one building row."""
    k = rules()
    direct_hit = (r["join_type"] == "buffer") and (r["min_dist_m"] <= k["direct_m"])
    sub_trend = r["trend_vel_mm_yr"] <= k["sub_trend"]
    sub_recent = r["vel_last_120d_mm_yr"] <= k["sub_recent"]
    sev_trend = r["trend_vel_mm_yr"] <= k["sev_trend"]
    sev_recent = r["vel_last_120d_mm_yr"] <= k["sev_recent"]
    model_high = r["final_risk_score"] >= k["score"]
    subsiding = sub_trend or sub_recent
    severe = sev_trend or sev_recent
    high = model_high or severe
    reasons = [
        f"trend_vel_mm_yr = {r['trend_vel_mm_yr']:.2f} -> {'<=' if sub_trend else '>'} {k['sub_trend']:g} ({'' if sub_trend else 'not '}subsiding)"
        f"{f' and <= ' + format(k['sev_trend'], 'g') + ' (severe_physical)' if sev_trend else ''}",
        f"vel_last_120d_mm_yr = {r['vel_last_120d_mm_yr']:.2f} -> {'<=' if sub_recent else '>'} {k['sub_recent']:g} ({'' if sub_recent else 'not '}subsiding)"
        f"{f' and <= ' + format(k['sev_recent'], 'g') + ' (severe_physical)' if sev_recent else ''}",
        f"final_risk_score (model) = {r['final_risk_score']:.3f} -> {'>=' if model_high else '<'} {k['score']:g} (model {'says high' if model_high else 'does NOT flag it'})",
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
    return {
        "total_buildings": len(ranked), "total_unique_radar_pixels": int(ranked["unique_ps_id"].nunique()),
        "tiers_total": {t: int((ranked["priority_tier"] == t).sum()) for t in TIER_ORDER},
        "period": f"{dates[0][2:]} to {dates[-1][2:]}" if dates else None, "n_dates": len(dates),
        "satellite": "Sentinel-1, ascending track, processed with ASF HyP3 + MintPy (LOS displacement, mm)",
        "per_cluster": per,
        "forecast_available_for": _forecast_clusters(forecast) or "none",
    }


def _last_date() -> str:
    dc = _date_cols(load()[2])
    return str(_days(dc[-1:])[0].date()) if dc else "unknown"


def _backtest() -> dict:
    """Test window of the forecasting script (it trains only on the images after a >180-day gap)."""
    ts, g = load()[2], gap_info()
    dc = [c for c in _date_cols(ts) if ts[c].notna().all()]
    era = dc[g["n_before"]:] if g and g["n_after"] >= 18 else dc
    cut = int(len(era) * (0.80 if config.SOURCE == "github" else 0.86))
    try:
        code = next(root for root, p, _ in config.CODE_SOURCES if p.startswith("src")) / "src" / "ts_forecasting.py"
        cut = int(len(era) * float(re.search(r"split_idx\s*=\s*int\(len\(\w+\)\s*\*\s*([\d.]+)", code.read_text(encoding="utf-8")).group(1)))
    except Exception:
        pass
    d = _days(era)
    return {"train_from": str(d[0].date()), "test_from": str(d[cut].date()), "to": str(d[-1].date()), "n_test": len(era) - cut,
            "test_months": round((d[-1] - d[cut - 1]).days / 30.4, 1), "train_months": round((d[cut - 1] - d[0]).days / 30.4, 1)}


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
    era = _era_velocity(r["unique_ps_id"])
    if era:
        out["velocity_before_and_after_gap"] = era
    f = feats[(feats["building_id"] == bid) & (feats["cluster_id"] == r["cluster_id"])]
    if not f.empty:
        out["extra_features"] = _row_dict(f.iloc[0], ["accel_full_mm_yr2", "seasonal_amp_mm", "residual_std_mm",
                                                      "vel_mean_mm_yr", "neighbor_count_m", "rectangularity",
                                                      "perimeter_m", "peak_vel_delta_120d_mm_yr", "peak_vel_delta_date"])
    if len(forecast):
        fc = forecast[forecast["building_id"] == bid]
        if not fc.empty:
            out["forecast"] = _row_dict(fc.iloc[0], FORECAST_COLS)
            out["forecast"]["note"] = (f"from the last image date ({_last_date()}); the backtest covered only "
                                       f"{_backtest()['test_months']} months, so the 6-month value is more reliable than the 12-month one")
    return out


def query_buildings(cluster_id: str = "", priority_tier: str = "", join_type: str = "",
                    sort_by: str = "final_risk_score", ascending: bool = False, top_n: int = 10,
                    max_trend_vel: float = None, min_final_risk_score: float = None,
                    forecast_status: str = "") -> dict:
    """Filter/sort buildings. priority_tier can be 'P1','P2','P3','P4'."""
    ranked, _, _, forecast = load()
    d = ranked.copy()
    fc_cols = [c for c in FORECAST_COLS if c in forecast.columns and c not in d.columns]
    if len(forecast) and fc_cols and "building_id" in forecast.columns:
        d = d.merge(forecast[["building_id"] + fc_cols].drop_duplicates("building_id"), on="building_id", how="left")
    if forecast_status and "forecast_status" in d.columns:
        d = d[d["forecast_status"].fillna("").str.lower().str.contains(re.escape(forecast_status.lower().split()[0]))]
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
    cols += [c for c in ("forecast_12m_delta_mm", "forecast_status") if c in d.columns]
    if sort_by in FORECAST_COLS and sort_by not in cols:
        cols.append(sort_by)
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
            "velocity_before_and_after_gap": _era_velocity(r["unique_ps_id"]),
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
    g = gap_info()
    fc = forecast_summary().get("clusters", {})
    for row in rows:
        cid = row["cluster_id"]
        if g:
            row["median_velocity_mm_yr_before_after_gap"] = {
                k: round(float(np.median([x for u, x in v.items() if u.startswith(cid + "_")])), 2) for k, v in g["vel"].items()}
        c = fc.get(cid)
        if c:
            st = c.get("forecast_status_buildings") or {}
            row["forecast"] = {
                "median_6m_delta_mm": c.get("forecast_6m_delta_mm_median"),
                "median_12m_delta_mm": c["forecast_12m_delta_mm_points"]["median"],
                "backtest_rmse_mm_median": c.get("backtest_rmse_mm_median"),
                "forecast_status_buildings": st, "winning_models_points": c.get("winning_models_points")}
    return {"clusters": rows,
            "warning": "Each cluster was processed in its own MintPy run (different reference pixel/date), so "
                       "absolute velocities between clusters are not on exactly the same reference."
                       + (" Velocities over the whole record are diluted by the data gap: compare the before/after-gap medians too."
                          if g else "")}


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
    g = gap_info()
    if g:
        out.append({"check": "satellite data gap", "value": g["days"], "status": "WARN",
                    "detail": f"No images {g['last_before']} to {g['first_after']} and no image pair bridges it: movement in the gap is "
                              "unknown, long-term velocity and total displacement are probably underestimated.",
                    "suggestion": "Compute velocity and tiers before and after the gap separately (L9)."})
    ts_geo = _newest_geo_date()
    if ts_geo and ts_geo > _last_date():
        out.append({"check": "ML results behind radar data", "value": ts_geo, "status": "WARN",
                    "detail": f"geoSentry has images up to {ts_geo}; the ML results stop at {_last_date()}.",
                    "suggestion": "Run the InSAR-Subsidence-ML workflow."})
    cut = rules()["score"]
    hp = d[d["priority_code"] <= 2]
    rule_only = int((hp["final_risk_score"] < cut).sum())
    out.append({"check": "P1/P2 decided by speed rule only", "value": rule_only,
                "status": "WARN" if rule_only else "OK",
                "detail": f"{rule_only} of {len(hp)} P1/P2 buildings have final_risk_score < {cut:g}.",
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


def _newest_geo_date() -> str:
    if not config.GEO_DIR:
        return ""
    last = []
    for f in config.GEO_DIR.glob("data/processed/*/building_timeseries_*.csv"):
        dc = _date_cols(pd.read_csv(f, nrows=1))
        last += dc[-1:]
    return str(_days([max(last)])[0].date()) if last else ""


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
    fig, ax = plt.subplots(figsize=(11, 4.5))
    g = gap_info()
    for x, y, lab in curves.values():
        if g:                                          # do not draw a line across the unmeasured years
            i = int((x <= g["last_before"]).sum())
            x, y = x.insert(i, pd.Timestamp(g["last_before"]) + pd.Timedelta(days=1)), np.insert(y, i, np.nan)
        ax.plot(x, y, "-o", ms=2, lw=1.3, label=lab)
    if g:
        ax.axvspan(pd.Timestamp(g["last_before"]), pd.Timestamp(g["first_after"]), color="#94a3b8", alpha=0.25, label="no satellite images")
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


def forecast_summary(cluster_id: str = "", show_plot: bool = False) -> dict:
    """12-month forecast per cluster: winning models, backtest error, status counts, largest predicted drops."""
    ranked, _, _, forecast = load()
    if not len(forecast):
        return {"error": "no forecast file found"}
    f = forecast.copy()
    for col in ("cluster_id", "unique_ps_id", "trend_vel_mm_yr"):
        if col not in f.columns:
            f = f.merge(ranked[["building_id", col]], on="building_id", how="left")
    if cluster_id:
        f = f[f["cluster_id"] == query_cluster(cluster_id)]
        if f.empty:
            return {"error": f"no forecast for {cluster_id}", "available": _forecast_clusters(forecast)}
    is_true = lambda s: s.astype(str).str.lower().eq("true")
    bt = _backtest()
    out = {"source": ("InSAR-Subsidence-ML/data/processed/" if config.SOURCE == "github" else "") + (config.FORECAST_ALL_CSV.name
                      if "selected_model" in f.columns else config.FORECAST_CSV.name + " (cluster 14 only)"),
           "forecast_starts_after": _last_date(),
           "method": "per radar point: 5 candidate models (Linear+Harmonic, AutoKnot piecewise, B-spline, Holt damped ETS, "
                     f"ARIMA(1,1,1)) trained on images from {bt['train_from']} and compared on the last {bt['n_test']} dates "
                     f"({bt['test_from']} to {bt['to']}, about {bt['test_months']} months); lowest RMSE wins, refit on all of that era, "
                     "forecast 30 steps x 12 days (12 months) with a 95% band",
           "status_total": f["forecast_status"].value_counts().to_dict() if "forecast_status" in f else {},
           "backtest_rmse_mm_median_all": _clean(f.drop_duplicates("unique_ps_id")["backtest_rmse_mm"].median())
           if "backtest_rmse_mm" in f else None,
           "clusters": {}}
    for cid, g in f.groupby("cluster_id"):
        gp = g.drop_duplicates("unique_ps_id")
        c = {"buildings": len(g), "radar_points": len(gp),
             "forecast_12m_delta_mm_points": {"min": _clean(gp["forecast_12m_delta_mm"].min()),
                                              "median": _clean(gp["forecast_12m_delta_mm"].median()),
                                              "max": _clean(gp["forecast_12m_delta_mm"].max())},
             "recent_breach_points": int(is_true(gp["recent_breach_95ci"]).sum())}
        if "forecast_status" in g:
            c["forecast_status_buildings"] = g["forecast_status"].value_counts().to_dict()
        if "forecast_6m_delta_mm" in gp:
            c["forecast_6m_delta_mm_median"] = _clean(gp["forecast_6m_delta_mm"].median())
        if "selected_model" in gp:
            c["winning_models_points"] = gp["selected_model"].value_counts().to_dict()
            c["backtest_rmse_mm_median"] = _clean(gp["backtest_rmse_mm"].median())
        out["clusters"][cid] = c
    n_b = f.groupby("unique_ps_id").size()
    top = f.drop_duplicates("unique_ps_id").sort_values("forecast_12m_delta_mm").head(5)
    out["largest_predicted_drops"] = [
        {"unique_ps_id": r["unique_ps_id"], "buildings": int(n_b.get(r["unique_ps_id"], 0)),
         **_row_dict(r, ["forecast_6m_delta_mm", "forecast_12m_delta_mm", "selected_model", "backtest_rmse_mm",
                         "forecast_status"])} for _, r in top.iterrows()]
    if "forecast_status" in f:
        urgent = f[f["forecast_status"].astype(str).str.startswith("Active")]
        weak = urgent[(urgent["forecast_12m_delta_mm"] > -5) & ~is_true(urgent["recent_breach_95ci"])]
        out["caveats"] = [
            f"The backtest covers only about {bt['test_months']} months ({bt['n_test']} dates): neither horizon beyond that is validated; "
            "the 6-month value is safer than the 12-month one.",
            f"The backtest models saw about {bt['train_months']} months of data" + (", barely one seasonal cycle, so trend and season are hard to "
            "separate." if bt["train_months"] < 18 else "."),
            "The 95% band has a constant width (in-sample residual std); it does not widen with the horizon.",
            "ETS and ARIMA have no seasonal terms; ARIMA(1,1,1) forecasts are nearly flat.",
            f"'Active Accelerating Hazard' does not test acceleration: {len(weak)} of {len(urgent)} such buildings "
            "get it only from trend_vel_mm_yr <= -8 while their 12-month forecast is above -5 mm.",
            "Model selection and the reported RMSE use the same test window, so the RMSE is slightly optimistic.",
        ]
    plot = getattr(config, "FORECAST_PLOT", None)
    if show_plot and plot is not None and plot.exists():
        out["image"] = str(plot)
    return out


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
    "forecast_summary": forecast_summary,
}
