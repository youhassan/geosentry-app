"""Keeps the assistant's data in step with the team's two public GitHub repositories.

- Looks up the newest commit of each repo (one tiny request). Downloads only when it changed.
- Copies only data / text files (never models or executables) into  github_data/<repo>_<commit>/ .
- A download is used only after it passes _validate(); otherwise the previous good copy stays in use.
- No internet -> last good copy. No copy at all -> the local PBL folders (see config.py).
Nothing in the PBL project folders is ever changed. Run by hand:  python github_sync.py
"""
import fnmatch
import io
import json
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "github_data"
STATE_FILE = DATA_DIR / "state.json"

REPOS = {
    # results + the exact input files they were computed from
    "ml": {"repo": "Bassant120240302/InSAR-Subsidence-ML",
           "files": ["data/processed/all_clusters_*.csv", "data/raw/building_*.csv", "reports/figures/*.png",
                     "src/*.py", "notebooks/*.ipynb", "docs/*.md", "README.md", "params.yaml"]},
    # radar processing scripts + newest time series (used to notice data the ML repo has not processed yet)
    "geo": {"repo": "MaramZamel123/geoSentry",
            "files": ["scripts/*.py", "data/processed/*/building_timeseries_*.csv", "README.md"]},
}
RANKED = "data/processed/all_clusters_final_ranked_buildings.csv"
MASTER = "data/processed/all_clusters_master_report.csv"
NEEDED_COLS = {"building_id", "cluster_id", "unique_ps_id", "ps_ids", "priority_tier", "priority_code", "join_type",
               "min_dist_m", "trend_vel_mm_yr", "vel_last_120d_mm_yr", "net_disp_mm", "neighborhood_z_score",
               "final_risk_score", "cusum_alert", "changepoint_date", "centroid_lat", "centroid_lon", "area_m2"}
_LOCK = threading.Lock()


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def folder(name: str):
    """Folder of the copy in use for 'ml' or 'geo' (None if there is none)."""
    d = load_state().get(name, {}).get("dir")
    p = DATA_DIR / d if d else None
    return p if p and p.is_dir() else None


def version() -> str:
    s = load_state()
    return "+".join(s[n]["sha"][:7] for n in REPOS if n in s and folder(n)) or "local"


def _latest_sha(repo: str) -> str:
    import requests
    r = requests.get(f"https://github.com/{repo}/info/refs?service=git-upload-pack", timeout=8)
    r.raise_for_status()
    sha = r.text.split(" HEAD", 1)[0][-40:]
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("unexpected answer from GitHub")
    return sha


def _validate(name: str, d: Path):
    if name != "ml":
        if not list(d.glob("scripts/*.py")):
            raise ValueError("no scripts found")
        return
    import pandas as pd
    for f in (RANKED, MASTER):
        missing = NEEDED_COLS - set(pd.read_csv(d / f, nrows=5).columns)
        if missing:
            raise ValueError(f"{f}: missing columns {sorted(missing)}")
    ranked = pd.read_csv(d / RANKED)
    if ranked.empty or ranked["building_id"].duplicated().any():
        raise ValueError("ranking file is empty or has duplicated buildings")
    for cid in ranked["cluster_id"].unique():
        for kind in ("features", "timeseries"):
            if not list(d.glob(f"data/raw/building_{kind}_*{cid}.csv")):
                raise ValueError(f"no building_{kind} file for {cid}")


def _download(name: str, sha: str) -> dict:
    import requests
    cfg = REPOS[name]
    r = requests.get(f"https://codeload.github.com/{cfg['repo']}/zip/{sha}", timeout=(8, 120))
    r.raise_for_status()
    final = DATA_DIR / f"{name}_{sha[:7]}"
    tmp = DATA_DIR / f"_tmp_{name}"
    shutil.rmtree(tmp, ignore_errors=True)
    when = ""
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for info in z.infolist():
            rel = info.filename.split("/", 1)[-1]
            if info.is_dir() or ".." in rel or rel.startswith("/") or \
                    not any(fnmatch.fnmatch(rel, p) and rel.count("/") == p.count("/") for p in cfg["files"]):
                continue
            when = when or datetime(*info.date_time).strftime("%Y-%m-%d")
            out = tmp / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(info))
    _validate(name, tmp)
    shutil.rmtree(final, ignore_errors=True)
    tmp.rename(final)
    return {"sha": sha, "dir": final.name, "commit_date": when, "repo": cfg["repo"]}


def sync() -> dict:
    """Returns {"changed": bool, "errors": {repo: message}}. Never raises."""
    with _LOCK:
        state, changed, errors = load_state(), False, {}
        for name, cfg in REPOS.items():
            try:
                sha = _latest_sha(cfg["repo"])
                if state.get(name, {}).get("sha") == sha and folder(name):
                    continue
                DATA_DIR.mkdir(exist_ok=True)
                state[name] = _download(name, sha)
                tmp = STATE_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
                tmp.replace(STATE_FILE)
                changed = True
            except Exception as e:
                errors[name] = f"{type(e).__name__}: {e}"[:200]
        if changed:                                  # remove replaced copies
            keep = {v.get("dir") for v in state.values()}
            for d in DATA_DIR.iterdir():
                if d.is_dir() and d.name not in keep:
                    shutil.rmtree(d, ignore_errors=True)
        return {"changed": changed, "errors": errors}


if __name__ == "__main__":
    t = time.time()
    print(sync(), f"{time.time() - t:.1f} s")
    print(json.dumps(load_state(), indent=1))
