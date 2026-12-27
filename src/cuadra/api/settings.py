"""Configuration, read from the environment when the app or a command starts."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    files_url: str = "/files"  # where Caddy serves the release files
    rate_limit: str = "60/minute"  # per client address (NFR-03)
    contact: str = ""  # where removal requests go (NFR-10)


def load_settings() -> Settings:
    url = os.getenv("CUADRA_API_DATABASE_URL")
    if not url:
        raise RuntimeError("CUADRA_API_DATABASE_URL is not set; see .env.example")
    return Settings(
        database_url=url,
        files_url=(os.getenv("CUADRA_API_FILES_URL") or "/files").rstrip("/"),
        rate_limit=os.getenv("CUADRA_API_RATE_LIMIT") or "60/minute",
        contact=os.getenv("CUADRA_API_CONTACT") or "",
    )
