"""Where things are. Read from the environment when asked, not on import."""

import os
from pathlib import Path

# Rule files live in the repository, which the pipeline runs from.
CONFIG_DIR = Path(os.getenv("CUADRA_CONFIG_DIR") or "config")


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set; see .env.example")
    return url
