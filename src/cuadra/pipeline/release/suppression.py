"""
Removal requests (FR-25).

They are kept in a file beside the raw archive, so a rebuilt database does not
forget them, and copied into the database when a release is built.
"""

import csv
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

FIELDS = ("source", "external_id", "requested_on", "note")
SOURCES = ("fincaraiz", "metrocuadrado", "habi")


def _path(data_dir: Path) -> Path:
    return data_dir / "suppression.csv"


def requests(data_dir: Path) -> list[dict[str, str]]:
    if not _path(data_dir).exists():
        return []
    with _path(data_dir).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def add(data_dir: Path, source: str, external_id: str, note: str = "") -> None:
    if source not in SOURCES:
        raise ValueError(f"unknown source: {source}")
    path = _path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        if new:
            writer.writerow(FIELDS)
        today = datetime.now(UTC).date().isoformat()
        writer.writerow([source, external_id, today, note])


def sync(connection: psycopg.Connection[Any], data_dir: Path) -> None:
    with connection.cursor() as cursor:
        for request in requests(data_dir):
            cursor.execute(
                """INSERT INTO core.suppression
                          (source_id, external_id, requested_on, note)
                   SELECT id, %(external_id)s, %(requested_on)s, %(note)s
                     FROM core.source WHERE code = %(source)s
                   ON CONFLICT (source_id, external_id) DO NOTHING""",
                request,
            )
