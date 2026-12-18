"""One-command launcher for the GeoSentry FastAPI backend (`python run.py`)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
VENV_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"

os.chdir(BACKEND_DIR)

if VENV_PYTHON.exists() and Path(sys.executable).resolve() != VENV_PYTHON.resolve():
    raise SystemExit(
        subprocess.call(
            [str(VENV_PYTHON), str(__file__), *sys.argv[1:]],
            cwd=str(BACKEND_DIR),
        )
    )

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
