"""
Load stored runs into the home database.

Each run is one transaction: its listings go to temporary tables and are merged
from there. Runs of a source are loaded oldest first, and a run already loaded
is skipped, so loading can be repeated and a dropped database rebuilt from the
raw archive.
"""

import json
import logging
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, LiteralString

import psycopg
from psycopg.types.json import Jsonb

from cuadra.core.catalog import Catalog
from cuadra.core.limits import Limits
from cuadra.core.records import ListingRecord

from ..archive import read_responses
from ..collect import fincaraiz as fincaraiz_search
from ..collect import metrocuadrado as metrocuadrado_search
from ..parse import fincaraiz, metrocuadrado

logger = logging.getLogger(__name__)

Parse = Callable[[dict[str, Any], Catalog], ListingRecord]
SOURCES: dict[str, tuple[Callable[[str], Any], Parse, str]] = {
    "fincaraiz": (fincaraiz_search.parse_search, fincaraiz.parse, "id"),
    "metrocuadrado": (
        metrocuadrado_search.parse_search,
        metrocuadrado.parse,
        "midinmueble",
    ),
}

# Columns of core.listing taken from a record, with their temporary-table type.
COLUMNS = {
    "url": "text",
    "project_code": "text",
    "area_m2": "numeric(8,2)",
    "private_area_m2": "numeric(8,2)",
    "bedrooms": "smallint",
    "bathrooms": "smallint",
    "parking_spaces": "smallint",
    "floor": "smallint",
    "stratum_reported": "smallint",
    "admin_fee_cop": "bigint",
    "age_years": "int4range",
    "build_status": "text",
    "is_remodelled": "boolean",
    "address": "text",
    "address_hidden": "boolean",
    "source_zone": "text",
    "source_barrio": "text",
    "geo_precision": "text",
    "attributes": "jsonb",
    "source_created_at": "timestamptz",
    "source_updated_at": "timestamptz",
}
# A change to one of these is recorded in core.listing_change.
TRACKED = (
    "area_m2",
    "private_area_m2",
    "bedrooms",
    "bathrooms",
    "parking_spaces",
    "floor",
    "stratum_reported",
    "admin_fee_cop",
    "build_status",
    "address",
)


@dataclass
class Rejected:
    external_id: str | None
    reason: str
    raw_ref: str


@dataclass
class Parsed:
    records: dict[str, ListingRecord] = field(default_factory=dict)
    rejected: dict[str, Rejected] = field(default_factory=dict)


@dataclass(frozen=True)
class LoadResult:
    source: str
    run_key: str
    status: str
    listings: int
    quarantined: int


def public_id(source: str, external_id: str, dataset: str = "live") -> uuid.UUID:
    """The same listing gets the same id in every rebuild."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"cuadra:{dataset}/{source}/{external_id}")


def parse_run(
    run_directory: Path, source: str, catalog: Catalog, limits: Limits
) -> Parsed:
    search, parse, id_field = SOURCES[source]
    parsed = Parsed()
    for number, response in enumerate(read_responses(run_directory), start=1):
        if response.status != 200:
            continue
        for position, listing in enumerate(search(response.body).listings):
            raw_ref = f"{run_directory.name} response {number} item {position}"
            external_id = str(listing.get(id_field) or "") or None
            try:
                record = limits.cleaned(parse(listing, catalog))
                problems = limits.problems(record)
            except (AttributeError, KeyError, TypeError, ValueError) as error:
                problems = [f"unreadable: {error}"[:500]]
            if problems:
                key = external_id or raw_ref
                parsed.rejected[key] = Rejected(
                    external_id, "; ".join(problems), raw_ref
                )
                continue
            known = parsed.records.get(record.external_id)
            parsed.records[record.external_id] = (
                known.merged(record) if known else record
            )
    # Accepted anywhere in the run wins over a rejected copy.
    for external_id in parsed.records:
        parsed.rejected.pop(external_id, None)
    return parsed


def _one(
    cursor: psycopg.Cursor[Any], statement: LiteralString, values: Sequence[Any]
) -> int:
    """The single number a query returns."""
    row = cursor.execute(statement, values).fetchone()
    if row is None:
        raise RuntimeError(f"no row from: {statement}")
    return int(row[0])


def _age(record: ListingRecord) -> str | None:
    if record.age_min_years is None:
        return None
    upper = "" if record.age_max_years is None else str(record.age_max_years)
    return f"[{record.age_min_years},{upper}]"


def _row(record: ListingRecord) -> list[Any]:
    renamed = {
        "stratum_reported": record.stratum,
        "age_years": _age(record),
        "source_zone": record.portal_zone,
        "source_barrio": record.portal_barrio,
        "attributes": Jsonb(record.attributes),
        "geo_precision": (
            "unknown"
            if record.latitude is None or record.longitude is None
            else "approximate" if record.geo_approximate else "portal"
        ),
    }
    return [
        renamed[name] if name in renamed else getattr(record, name) for name in COLUMNS
    ]


def _copy(
    cursor: psycopg.Cursor[Any],
    table: str,
    columns: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> None:
    names = ", ".join(columns)
    statement = f"COPY {table} ({names}) FROM STDIN"
    with cursor.copy(statement) as copy:
        for row in rows:
            copy.write_row(row)


def sync_catalog(connection: psycopg.Connection[Any], catalog: Catalog) -> None:
    """Make the amenity and attribute tables match config/catalog.toml."""
    with connection.transaction(), connection.cursor() as cursor:
        for amenity in catalog.amenities:
            cursor.execute(
                """
                INSERT INTO core.amenity (id, code, category)
                SELECT COALESCE(max(id), 0) + 1, %(code)s, %(category)s
                  FROM core.amenity
                ON CONFLICT (code) DO UPDATE SET category = excluded.category
                """,
                {"code": amenity.code, "category": amenity.category},
            )
        for attribute in catalog.attributes:
            cursor.execute(
                """
                INSERT INTO core.attribute_definition
                       (key, value_type, is_public, description)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET value_type = excluded.value_type,
                       is_public = excluded.is_public,
                       description = excluded.description
                """,
                (
                    attribute.key,
                    attribute.type,
                    attribute.public,
                    attribute.description,
                ),
            )


def load_run(
    connection: psycopg.Connection[Any],
    run_directory: Path,
    catalog: Catalog,
    limits: Limits,
) -> LoadResult | None:
    """Load one run. None when it was loaded before."""
    record = json.loads((run_directory / "run.json").read_text(encoding="utf-8"))
    source: str = record["source"]
    run_key: str = record["run_id"]
    started = datetime.fromisoformat(record["started_at"])
    # A killed run still says "running": what it saved counts as partial.
    status = "partial" if record["status"] == "running" else record["status"]

    with connection.transaction(), connection.cursor() as cursor:
        source_id = _one(
            cursor, "SELECT id FROM core.source WHERE code = %s", (source,)
        )
        cursor.execute(
            """SELECT count(*) FILTER (WHERE run_key = %s), max(started_at)
                 FROM core.crawl_run WHERE source_id = %s""",
            (run_key, source_id),
        )
        loaded, newest = cursor.fetchone() or (0, None)
        if loaded:
            return None
        if newest is not None and started < newest:
            raise RuntimeError(
                f"{source} run {run_key} is older than one already loaded. "
                "Rebuild the database to load in order."
            )

        parsed = parse_run(run_directory, source, catalog, limits)
        run_id = _one(
            cursor,
            """INSERT INTO core.crawl_run (source_id, run_key, started_at,
                      finished_at, status, code_version, stats)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                source_id,
                run_key,
                started,
                record["finished_at"],
                status,
                record["code_version"],
                Jsonb(record),
            ),
        )
        _merge(cursor, source, source_id, run_id, started, parsed)
        if status == "complete":
            _count_missed(cursor, source_id)
    return LoadResult(
        source, run_key, status, len(parsed.records), len(parsed.rejected)
    )


def _merge(
    cursor: psycopg.Cursor[Any],
    source: str,
    source_id: int,
    run_id: int,
    seen_at: datetime,
    parsed: Parsed,
) -> None:
    columns = ", ".join(COLUMNS)
    definitions = ", ".join(f"{name} {kind}" for name, kind in COLUMNS.items())
    cursor.execute(f"""
        CREATE TEMP TABLE s_listing (external_id text PRIMARY KEY, public_id uuid,
            property_type text, latitude float8, longitude float8, {definitions})
            ON COMMIT DROP;
        CREATE TEMP TABLE s_offer (external_id text, operation text, price_cop bigint)
            ON COMMIT DROP;
        CREATE TEMP TABLE s_amenity (external_id text, code text) ON COMMIT DROP;
        CREATE TEMP TABLE s_detail (external_id text, title text, description text,
            publisher_name text) ON COMMIT DROP;
        CREATE TEMP TABLE s_image (external_id text, position smallint, url text)
            ON COMMIT DROP;
        CREATE TEMP TABLE s_rejected (external_id text, reason text, raw_ref text)
            ON COMMIT DROP;
        """)
    records = parsed.records.values()
    _copy(
        cursor,
        "s_listing",
        ["external_id", "public_id", "property_type", "latitude", "longitude"]
        + list(COLUMNS),
        (
            [
                r.external_id,
                public_id(source, r.external_id),
                r.property_type,
                r.latitude,
                r.longitude,
                *_row(r),
            ]
            for r in records
        ),
    )
    _copy(
        cursor,
        "s_offer",
        ["external_id", "operation", "price_cop"],
        (
            (r.external_id, operation, price)
            for r in records
            for operation, price in r.offers.items()
        ),
    )
    _copy(
        cursor,
        "s_amenity",
        ["external_id", "code"],
        ((r.external_id, code) for r in records for code in r.amenities),
    )
    _copy(
        cursor,
        "s_detail",
        ["external_id", "title", "description", "publisher_name"],
        ((r.external_id, r.title, r.description, r.publisher_name) for r in records),
    )
    _copy(
        cursor,
        "s_image",
        ["external_id", "position", "url"],
        (
            (r.external_id, position, url)
            for r in records
            for position, url in enumerate(r.images[:200])
        ),
    )
    _copy(
        cursor,
        "s_rejected",
        ["external_id", "reason", "raw_ref"],
        ((x.external_id, x.reason, x.raw_ref) for x in parsed.rejected.values()),
    )

    values = {"source": source_id, "run": run_id, "seen": seen_at}
    changes = ", ".join(
        f"'{name}', CASE WHEN l.{name} IS DISTINCT FROM s.{name} "
        f"THEN jsonb_build_array(l.{name}, s.{name}) END"
        for name in TRACKED
    )
    updates = ", ".join(f"{name} = excluded.{name}" for name in COLUMNS)
    statements = [
        "ANALYZE s_listing, s_offer, s_amenity, s_detail, s_image",
        f"""
        INSERT INTO core.listing_change (listing_id, crawl_run_id, changes)
        SELECT id, %(run)s, changes FROM (
            SELECT l.id, jsonb_strip_nulls(jsonb_build_object({changes})) AS changes
              FROM core.listing l JOIN s_listing s USING (external_id)
             WHERE l.dataset = 'live' AND l.source_id = %(source)s) x
         WHERE changes <> '{{}}'
        """,
        f"""
        INSERT INTO core.listing (public_id, source_id, external_id,
               property_type_id, geom, first_seen_at, last_seen_at, {columns})
        SELECT s.public_id, %(source)s, s.external_id, t.id,
               ST_SetSRID(ST_MakePoint(s.longitude, s.latitude), 4326),
               %(seen)s, %(seen)s, {", ".join("s." + name for name in COLUMNS)}
          FROM s_listing s JOIN core.property_type t ON t.code = s.property_type
         ORDER BY s.external_id
        ON CONFLICT (dataset, source_id, external_id) DO UPDATE
           SET {updates}, property_type_id = excluded.property_type_id,
               geom = excluded.geom, last_seen_at = excluded.last_seen_at
        """,
        """
        CREATE TEMP TABLE s_id ON COMMIT DROP AS
        SELECT l.id, s.external_id FROM core.listing l
          JOIN s_listing s USING (external_id)
         WHERE l.dataset = 'live' AND l.source_id = %(source)s
        """,
        "CREATE UNIQUE INDEX ON s_id (external_id)",
        "ANALYZE s_id",
        """
        INSERT INTO core.listing_offer
               (listing_id, operation, price_cop, first_seen_at, last_seen_at)
        SELECT i.id, o.operation, o.price_cop, %(seen)s, %(seen)s
          FROM s_offer o JOIN s_id i USING (external_id)
        ON CONFLICT (listing_id, operation) DO UPDATE
           SET price_cop = excluded.price_cop, last_seen_at = excluded.last_seen_at,
               missed_crawls = 0
        """,
        """
        INSERT INTO core.price_observation
               (listing_id, operation, crawl_run_id, price_cop, observed_at)
        SELECT i.id, o.operation, %(run)s, o.price_cop, %(seen)s
          FROM s_offer o JOIN s_id i USING (external_id)
        """,
        """
        DELETE FROM core.listing_amenity x USING s_id i WHERE x.listing_id = i.id
        """,
        """
        INSERT INTO core.listing_amenity (listing_id, amenity_id)
        SELECT i.id, a.id FROM s_amenity s
          JOIN s_id i USING (external_id) JOIN core.amenity a USING (code)
        """,
        """
        INSERT INTO private.listing_detail
               (listing_id, title, description, publisher_name)
        SELECT i.id, d.title, d.description, d.publisher_name
          FROM s_detail d JOIN s_id i USING (external_id)
        ON CONFLICT (listing_id) DO UPDATE SET title = excluded.title,
               description = excluded.description,
               publisher_name = excluded.publisher_name
        """,
        """
        DELETE FROM private.listing_image x USING s_id i
         WHERE x.listing_id = i.id AND NOT EXISTS (
               SELECT 1 FROM s_image s WHERE s.external_id = i.external_id
                  AND s.position = x.position)
        """,
        """
        INSERT INTO private.listing_image AS x (listing_id, position, url)
        SELECT i.id, s.position, s.url FROM s_image s JOIN s_id i USING (external_id)
        ON CONFLICT (listing_id, position) DO UPDATE SET url = excluded.url
         WHERE x.url <> excluded.url
        """,
        """
        INSERT INTO private.quarantine (crawl_run_id, external_id, reason, raw_ref)
        SELECT %(run)s, external_id, reason, raw_ref FROM s_rejected
        """,
        # A rejected listing was still on the portal: it is not missing.
        """
        UPDATE core.listing_offer o SET missed_crawls = 0, last_seen_at = %(seen)s
          FROM core.listing l JOIN s_rejected r USING (external_id)
         WHERE o.listing_id = l.id AND l.dataset = 'live' AND l.source_id = %(source)s
        """,
    ]
    for statement in statements:
        # Built from this module's constants only; values are parameters.
        cursor.execute(statement, values)


def _count_missed(cursor: psycopg.Cursor[Any], source_id: int) -> None:
    """One more complete crawl without these offers (FR-13)."""
    cursor.execute(
        """
        UPDATE core.listing_offer o SET missed_crawls = o.missed_crawls + 1
          FROM core.listing l
         WHERE o.listing_id = l.id AND l.dataset = 'live' AND l.source_id = %s
           AND o.missed_crawls < 2
           AND NOT EXISTS (SELECT 1 FROM s_offer s
                            WHERE s.external_id = l.external_id
                              AND s.operation = o.operation)
           AND NOT EXISTS (SELECT 1 FROM s_rejected r
                            WHERE r.external_id = l.external_id)
        """,
        (source_id,),
    )


def stored_runs(data_dir: Path) -> list[Path]:
    """Every run with a record, oldest first."""
    records = (data_dir / "raw").glob("*/*/run.json")
    return sorted((path.parent for path in records), key=lambda path: path.name)


def load_all(
    url: str, data_dir: Path, catalog: Catalog, limits: Limits
) -> list[LoadResult]:
    results = []
    with psycopg.connect(url, autocommit=True) as connection:
        sync_catalog(connection, catalog)
        for directory in stored_runs(data_dir):
            result = load_run(connection, directory, catalog, limits)
            if result:
                logger.info("loaded %s", result)
                results.append(result)
    return results
