"""The whole command against a local portal: archive, record and re-parse."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cuadra.pipeline.archive import read_responses

from .fake_portal import Portal, fake_portal

SOURCE = Path(__file__).resolve().parent.parent / "src"
KEY = "test-key-that-must-not-be-stored"


def cuadra(data_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    # A process per crawl: Twisted's reactor cannot be restarted.
    return subprocess.run(
        [sys.executable, "-m", "cuadra.pipeline", *args],
        cwd=data_dir,
        env={
            **os.environ,
            "PYTHONPATH": str(SOURCE),
            "METROCUADRADO_API_KEY": KEY,
        },
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


@pytest.mark.parametrize(
    ("source", "responses", "listings"),
    [("fincaraiz", 4, 4), ("metrocuadrado", 4, 60)],
)
def test_crawl_archives_records_and_reparses(
    tmp_path: Path, source: str, responses: int, listings: int
) -> None:
    Portal.api_keys.clear()
    started = time.monotonic()
    with fake_portal() as url:
        done = cuadra(
            tmp_path, "crawl", source, "--base-url", url, "--data-dir", str(tmp_path)
        )
    elapsed = time.monotonic() - started
    assert done.returncode == 0, done.stderr
    assert "DeprecationWarning" not in done.stderr, done.stderr

    (run,) = (path for path in (tmp_path / "raw" / source).iterdir() if path.is_dir())
    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "complete"
    assert record["responses"] == responses
    stored = list(read_responses(run))
    assert len(stored) == responses
    # Stored decompressed, without the key.
    assert all("{" in r.body and KEY not in r.body + r.url for r in stored)
    # One request a second (NFR-08), robots.txt included.
    assert elapsed >= responses
    if source == "metrocuadrado":
        assert set(Portal.api_keys) == {KEY}

    again = cuadra(tmp_path, "recount", str(run))
    assert json.loads(again.stdout) == {"sale": listings, "rent": listings}
