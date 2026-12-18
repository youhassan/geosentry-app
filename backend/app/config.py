"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PROJECT_ROOT / ".env")


def _parse_origins(raw: str | None) -> list[str]:
    default_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    if not raw:
        return default_origins
    parsed = [item.strip() for item in raw.split(",") if item.strip()]
    for origin in default_origins:
        if origin not in parsed:
            parsed.append(origin)
    return parsed


def _resolve_gemini_key() -> str:
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "LLM_API_KEY"):
        val = os.getenv(var, "").strip()
        if val:
            return val
    return ""


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the GeoSentry backend."""

    project_root: Path = PROJECT_ROOT
    processed_dir: Path = PROJECT_ROOT / "data" / "processed"
    data_source: str = field(
        default_factory=lambda: os.getenv("DATA_SOURCE", "local").strip().lower()
    )
    supabase_url: str = field(
        default_factory=lambda: os.getenv("SUPABASE_URL", "").strip()
    )
    supabase_service_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_KEY", "").strip()
    )
    admin_password: str = field(
        default_factory=lambda: os.getenv("ADMIN_PASSWORD", "change-me").strip()
    )
    gemini_api_key: str = field(default_factory=_resolve_gemini_key)
    gemini_model: str = field(
        default_factory=lambda: os.getenv(
            "GEMINI_MODEL", "gemini-flash-latest"
        ).strip()
    )
    gemini_fast_model: str = field(
        default_factory=lambda: os.getenv(
            "GEMINI_FAST_MODEL", "gemini-flash-lite-latest"
        ).strip()
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _parse_origins(os.getenv("CORS_ORIGINS"))
    )


settings = Settings()
