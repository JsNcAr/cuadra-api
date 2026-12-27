"""
The raw archive: every response saved before it is parsed (FR-04), and one
record per run (FR-05).

    <data>/raw/<source>/<run_id>/000001.json.gz   one response each
    <data>/raw/<source>/<run_id>/run.json

Responses hold publisher contact details, so the archive never leaves the home
machine and its backups.
"""

import fcntl
import gzip
import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

# A run is complete when it saw at least this share of the portal's own total.
# Listings move between pages while a crawl runs, so 100% is not expected.
COMPLETE_SHARE = 0.98


@dataclass(frozen=True)
class StoredResponse:
    url: str
    status: int
    fetched_at: str
    body: str


@dataclass
class OperationCount:
    portal_total: int | None = None
    listing_ids: set[str] = field(default_factory=set)

    @property
    def share(self) -> float:
        if not self.portal_total:
            return 0.0
        return len(self.listing_ids) / self.portal_total


def code_version() -> str | None:
    """The git commit of the running code, or None outside a clone."""
    try:
        result = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=Path(__file__).parent,
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
    except OSError, subprocess.CalledProcessError:
        return None
    return result.stdout.strip()


@contextmanager
def source_lock(data_dir: Path, source: str) -> Iterator[None]:
    """One crawl per source at a time."""
    directory = data_dir / "raw" / source
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"a {source} crawl is already running") from None
        yield


class Run:
    """One crawl of one source: its directory, counts and record."""

    def __init__(self, data_dir: Path, source: str, *, limited: bool = False):
        self.source = source
        self.limited = limited
        self.started_at = datetime.now(UTC)
        self.run_id = self.started_at.strftime("%Y%m%dT%H%M%S%fZ")
        self.directory = data_dir / "raw" / source / self.run_id
        self.directory.mkdir(parents=True)
        self.responses = 0
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.operations = {"sale": OperationCount(), "rent": OperationCount()}
        # Written at once, so a killed process still leaves a record.
        self._write_record("running", None)

    def save(self, url: str, status: int, body: str) -> None:
        self.responses += 1
        stored = StoredResponse(url, status, datetime.now(UTC).isoformat(), body)
        path = self.directory / f"{self.responses:06d}.json.gz"
        partial = path.with_suffix(".tmp")
        with gzip.open(partial, "wt", encoding="utf-8") as handle:
            json.dump(asdict(stored), handle)
        partial.rename(path)

    def status(self, *, interrupted: bool = False) -> str:
        if not any(count.listing_ids for count in self.operations.values()):
            return "failed"
        complete = not (interrupted or self.limited or self.errors) and all(
            count.share >= COMPLETE_SHARE for count in self.operations.values()
        )
        return "complete" if complete else "partial"

    def finish(self, *, interrupted: bool = False) -> str:
        status = self.status(interrupted=interrupted)
        self._write_record(status, datetime.now(UTC))
        return status

    def _write_record(self, status: str, finished_at: datetime | None) -> None:
        record = {
            "source": self.source,
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "finished_at": finished_at.isoformat() if finished_at else None,
            "status": status,
            "code_version": code_version(),
            "limited": self.limited,
            "responses": self.responses,
            "operations": {
                name: {
                    "portal_total": count.portal_total,
                    "unique_listings": len(count.listing_ids),
                    "share": round(count.share, 4),
                }
                for name, count in self.operations.items()
            },
            "errors": self.errors,
            "warnings": self.warnings,
        }
        partial = self.directory / "run.tmp"
        partial.write_text(json.dumps(record, indent=2), encoding="utf-8")
        partial.rename(self.directory / "run.json")


def read_responses(run_directory: Path) -> Iterator[StoredResponse]:
    """The stored responses of a run, in the order they arrived."""
    for path in sorted(run_directory.glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            yield StoredResponse(**json.load(handle))
