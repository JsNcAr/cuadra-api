"""
Load the newest release into the server database.

The tables are built in a new schema and swapped for `api` in one transaction,
so requests keep being answered from the old release until the new one is whole.
"""

import hashlib
import json
import logging
import shutil
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import psycopg
import pyarrow.parquet as pq
from psycopg import sql
from psycopg.types.json import Jsonb

from cuadra.core.releases import month_revision, releases

logger = logging.getLogger(__name__)

SCHEMA_SQL = Path(__file__).with_name("schema.sql")
NEXT = "api_next"


def _metadata(release: Path) -> dict[str, Any]:
    text = (release / "metadata.json").read_text(encoding="utf-8")
    metadata: dict[str, Any] = json.loads(text)
    return metadata


def verify(release: Path) -> None:
    """Every file is present and is the one the release was built with."""
    for entry in _metadata(release)["files"]:
        with (release / entry["name"]).open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"{release.name}/{entry['name']}: checksum differs")


def _batches(path: Path) -> Iterator[list[dict[str, Any]]]:
    for batch in pq.ParquetFile(path).iter_batches(batch_size=5000):
        yield batch.to_pylist()


def _copy(
    cursor: psycopg.Cursor[Any],
    table: str,
    columns: Sequence[str],
    batches: Iterator[list[dict[str, Any]]],
) -> None:
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(NEXT, table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
    )
    with cursor.copy(statement) as copy:
        for rows in batches:
            for row in rows:
                copy.write_row([row[name] for name in columns])


def _load(cursor: psycopg.Cursor[Any], current: Path, listed: list[Path]) -> None:
    for name in ("listings", "price_history"):
        path = current / f"{name}.parquet"
        table = "listing" if name == "listings" else name
        _copy(cursor, table, pq.read_schema(path).names, _batches(path))
    for level in ("city", "localidad", "barrio"):
        path = current / f"market_{level}.parquet"
        columns = [c for c in pq.read_schema(path).names if c != "name"]
        _copy(cursor, "zone_stat", columns, _batches(path))

    insert_zone = sql.SQL(
        "INSERT INTO {} (level, code, name, geom) VALUES (%s, %s, %s,"
        " ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))"
    ).format(sql.Identifier(NEXT, "zone"))
    for level, filename in (("barrio", "barrios"), ("localidad", "localidades")):
        path = current / f"zones_{filename}.geojson"
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            zone = feature["properties"]
            geometry = json.dumps(feature["geometry"])
            cursor.execute(insert_zone, (level, zone["code"], zone["name"], geometry))

    insert_release = sql.SQL("INSERT INTO {} VALUES (%s, %s, %s, %s, %s, %s)").format(
        sql.Identifier(NEXT, "release")
    )
    for release in listed:
        metadata = _metadata(release)
        files = [*metadata["files"]]
        path = release / "metadata.json"
        files.append(
            {
                "name": path.name,
                "size": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        cursor.execute(
            insert_release,
            (
                release.name,
                metadata["built_at"],
                metadata["licence"],
                metadata["flag_rules_version"],
                release == current,
                Jsonb(files),
            ),
        )


def _point_to(directory: Path, release: Path) -> None:
    """
    Name the served release where the web server can send it (FR-53), so the
    website finds its files while the API is down.
    """
    content = {"release": release.name, "built_at": _metadata(release)["built_at"]}
    partial = directory / ".latest.json.part"
    partial.write_text(json.dumps(content), encoding="utf-8")
    partial.replace(directory / "latest.json")


def import_releases(url: str, directory: Path) -> str:
    """
    Serve the newest release in `directory` and list the newest build of each
    month. Older builds of a month are deleted: they were replaced, and may hold
    listings that had to be removed (FR-25). Returns the served release's name.
    """
    found = releases(directory)
    if not found:
        raise FileNotFoundError(f"no release in {directory}")
    newest = {month_revision(path.name)[0]: path for path in found}
    listed = sorted(newest.values(), key=lambda p: month_revision(p.name))
    for release in listed:
        verify(release)
    current = listed[-1]

    # The statements come from schema.sql; only the schema name is filled in.
    ddl = SCHEMA_SQL.read_text(encoding="utf-8").replace("{schema}", NEXT)
    with psycopg.connect(url) as connection, connection.cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        cursor.execute("DROP SCHEMA IF EXISTS api_next CASCADE")
        cursor.execute(ddl)
        _load(cursor, current, listed)
        cursor.execute("ANALYZE")
        cursor.execute("DROP SCHEMA IF EXISTS api CASCADE")
        cursor.execute("ALTER SCHEMA api_next RENAME TO api")

    _point_to(directory, current)
    for release in found:
        if release not in listed:
            logger.info("deleting replaced build %s", release.name)
            shutil.rmtree(release)
    logger.info("serving %s", current.name)
    return current.name
