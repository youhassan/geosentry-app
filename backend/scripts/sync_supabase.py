"""One-command CLI script to check or sync processed GeoSentry data to Supabase.

Usage (from project root ``geosentry_app/``):
  python backend/scripts/sync_supabase.py --check
  python backend/scripts/sync_supabase.py
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _ensure_venv_python() -> None:
    """Re-invoke inside ``backend/.venv`` if launched with global system Python."""
    venv_py = (
        BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
        if os.name == "nt"
        else BACKEND_DIR / ".venv" / "bin" / "python"
    )
    if not venv_py.exists():
        return
    current = Path(sys.executable).resolve()
    if current != venv_py.resolve():
        result = subprocess.run([str(venv_py), __file__, *sys.argv[1:]])
        raise SystemExit(result.returncode)


_ensure_venv_python()

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.services.supabase_store import (  # noqa: E402
    check_supabase_tables,
    create_supabase_client,
    has_supabase_credentials,
    load_local_processed_bundle,
    upsert_dataset_to_supabase,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync data/processed/ GeoSentry artifacts into Supabase Postgres."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only verify Supabase credentials, tables, and live row counts.",
    )
    args = parser.parse_args()

    schema_file = BACKEND_DIR / "supabase" / "schema.sql"

    if not has_supabase_credentials():
        print("[ERROR] SUPABASE_URL or SUPABASE_SERVICE_KEY is empty in backend/.env.")
        print("  1. Create a free Supabase project at https://supabase.com")
        print(f"  2. Run {schema_file} in Supabase Dashboard -> SQL Editor")
        print("  3. Paste SUPABASE_URL and SUPABASE_SERVICE_KEY into backend/.env")
        return 1

    try:
        client = create_supabase_client()
        counts = check_supabase_tables(client)
    except Exception as exc:
        print(f"[ERROR] Failed to query Supabase tables: {exc}")
        print(
            f"Make sure you pasted and ran `{schema_file}` inside "
            "Supabase Dashboard -> SQL Editor first."
        )
        return 1

    print(f"[OK] Connected to Supabase ({settings.supabase_url})")
    print(f"     Current live table counts: {counts}")

    if args.check:
        return 0

    clusters, features, ts_by_cluster = load_local_processed_bundle()
    print(
        f"[SYNC] Local processed bundle loaded: "
        f"{len(clusters)} clusters, {len(features)} buildings."
    )

    summary = upsert_dataset_to_supabase(
        clusters=clusters,
        features=features,
        timeseries_by_cluster=ts_by_cluster,
        client=client,
        uploaded_by="sync_supabase_cli",
        on_progress=lambda msg: print(f"  -> {msg}"),
    )
    after_counts = check_supabase_tables(client)
    print(f"[DONE] Upsert summary: {summary}")
    print(f"[DONE] Verified Supabase counts: {after_counts}")
    print(
        "\nNext: set `DATA_SOURCE=supabase` in backend/.env and restart `npm run dev`!"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
