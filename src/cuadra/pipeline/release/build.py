"""
Build an immutable release (FR-20) from the `publish` views.

Every file has an explicit column list (FR-21): a column added to the database
or a view stays private until it is added here too.
"""

import csv
import hashlib
import json
import logging
import shutil
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, LiteralString

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.rows import dict_row

from cuadra.core.releases import NAME, month_revision, releases
from cuadra.core.scrub import scrub_address

from . import suppression, webfiles
from .aggregates import FIGURES, zone_stats
from .gate import problems

logger = logging.getLogger(__name__)

LICENCE = "CC BY-NC-SA 4.0"
ATTRIBUTION = "Cuadra, https://github.com/JsNcAr/cuadra-api"

_text, _int, _float, _bool = pa.string(), pa.int64(), pa.float64(), pa.bool_()
_time = pa.timestamp("us", tz="UTC")
LISTING = pa.schema(
    [
        ("listing_id", _text),
        ("property_id", _text),
        ("dataset", _text),
        ("source", _text),
        ("external_id", _text),
        ("url", _text),
        ("project_code", _text),
        ("property_type", _text),
        ("sale_price_cop", _int),
        ("rent_price_cop", _int),
        ("admin_fee_cop", _int),
        ("area_m2", _float),
        ("private_area_m2", _float),
        ("bedrooms", _int),
        ("bathrooms", _int),
        ("parking_spaces", _int),
        ("floor", _int),
        ("stratum", _int),
        ("age_min_years", _int),
        ("age_max_years", _int),
        ("build_status", _text),
        ("is_remodelled", _bool),
        ("address", _text),
        ("latitude", _float),
        ("longitude", _float),
        ("geo_precision", _text),
        ("portal_zone", _text),
        ("localidad_code", _text),
        ("localidad", _text),
        ("barrio_code", _text),
        ("barrio", _text),
        ("amenities", pa.list_(_text)),
        ("nearby", _text),  # JSON
        ("attributes", _text),  # JSON
        ("first_seen_at", _time),
        ("last_seen_at", _time),
        ("is_active", _bool),
        ("quality_flags", pa.list_(_text)),
        ("data_conflicts", pa.list_(_text)),
    ]
)
HISTORY = pa.schema(
    [
        ("listing_id", _text),
        ("operation", _text),
        ("observed_at", _time),
        ("price_cop", _int),
    ]
)
MARKET = pa.schema(
    [("release", _text), ("level", _text), ("code", _text), ("name", _text)]
    + [("operation", _text), ("stratum", _int), ("sample_size", _int)]
    + [(figure, _int) for figure in FIGURES]
    + [("status", _text)]
)


class Blocked(Exception):
    """The release failed the quality gate and nothing was written."""

    def __init__(self, reasons: Sequence[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


@dataclass
class Snapshot:
    """Everything read from the database, at one moment."""

    listings: list[dict[str, Any]]
    history: list[dict[str, Any]]
    operations: dict[str, list[str]]  # listing id -> active operations
    zones: list[dict[str, Any]]
    last_full_crawl: dict[str, str | None]
    quarantined: dict[str, int]
    layers: dict[str, str]
    rules_version: str | None


def _rows(
    connection: psycopg.Connection[Any], query: LiteralString, *values: Any
) -> list[dict[str, Any]]:
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchall()


def _listing(row: dict[str, Any]) -> dict[str, Any]:
    """A view row as published: allowed columns, plain types, clean address."""
    published = {name: row[name] for name in LISTING.names}
    for name, value in published.items():
        if isinstance(value, Decimal):
            published[name] = float(value)
    for name in ("listing_id", "property_id"):
        published[name] = None if row[name] is None else str(row[name])
    published["address"] = scrub_address(row["address"])
    for name in ("nearby", "attributes"):
        published[name] = json.dumps(row[name], ensure_ascii=False, sort_keys=True)
    return published


def read_snapshot(connection: psycopg.Connection[Any], simplify: float) -> Snapshot:
    listings = [
        _listing(row)
        for row in _rows(connection, "SELECT * FROM publish.listing ORDER BY 1")
    ]
    history = _rows(connection, "SELECT * FROM publish.price_history ORDER BY 1, 2, 3")
    for row in history:
        row["listing_id"] = str(row["listing_id"])
    operations: dict[str, list[str]] = {}
    for row in _rows(
        connection,
        """SELECT l.public_id::text AS id, o.operation FROM core.listing l
             JOIN core.listing_offer o ON o.listing_id = l.id
            WHERE l.dataset = 'live' AND o.is_active ORDER BY 1, 2""",
    ):
        operations.setdefault(row["id"], []).append(row["operation"])
    zones = _rows(
        connection,
        """SELECT level, code, name, ST_AsGeoJSON(
                  ST_SimplifyPreserveTopology(geom, %s), 5) AS geometry
             FROM core.zone WHERE level IN ('localidad', 'barrio')
            ORDER BY level, code""",
        simplify,
    )
    crawls = _rows(
        connection,
        """SELECT s.code, max(r.finished_at) FILTER (WHERE r.status = 'complete')
                  AS finished
             FROM core.crawl_run r JOIN core.source s ON s.id = r.source_id
            GROUP BY 1 ORDER BY 1""",
    )
    quarantined = _rows(
        connection,
        """SELECT s.code, count(q.id) AS rows FROM private.quarantine q
             JOIN core.crawl_run r ON r.id = q.crawl_run_id
             JOIN core.source s ON s.id = r.source_id GROUP BY 1 ORDER BY 1""",
    )
    layers = _rows(
        connection,
        """SELECT code, version::text FROM core.poi_layer
           UNION SELECT level, max(version)::text FROM core.zone GROUP BY level
           ORDER BY 1""",
    )
    rules = _rows(
        connection, "SELECT max(rules_version) AS version FROM core.listing_flag"
    )
    return Snapshot(
        listings,
        history,
        operations,
        zones,
        {
            row["code"]: row["finished"] and row["finished"].isoformat()
            for row in crawls
        },
        {row["code"]: row["rows"] for row in quarantined},
        {row["code"]: row["version"] for row in layers},
        rules[0]["version"],
    )


def _stats(snapshot: Snapshot, market: list[dict[str, Any]]) -> dict[str, Any]:
    """The figures the next release is compared with."""
    total = len(snapshot.listings)
    active: dict[str, int] = {}
    for row in snapshot.listings:
        if row["listing_id"] in snapshot.operations:
            active[row["source"]] = active.get(row["source"], 0) + 1
    return {
        "listings": total,
        "price_changes": len(snapshot.history),
        "active_listings": active,
        "empty_rate": {
            name: sum(row[name] is None for row in snapshot.listings) / total
            for name in LISTING.names
        },
        "flagged_share": sum(bool(r["quality_flags"]) for r in snapshot.listings)
        / total,
        "city_median_price_m2_cop": {
            row["operation"]: row["median_price_m2_cop"]
            for row in market
            if row["level"] == "city" and row["stratum"] == 0
        },
        "last_full_crawl": snapshot.last_full_crawl,
        "quarantined_rows": snapshot.quarantined,
    }


def _write_table(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> None:
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path, compression="zstd")


def _write_market(directory: Path, level: str, rows: list[dict[str, Any]]) -> None:
    _write_table(directory / f"market_{level}.parquet", rows, MARKET)
    path = directory / f"market_{level}.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, MARKET.names)
        writer.writeheader()
        writer.writerows(rows)


def _write_map(
    path: Path,
    zones: list[dict[str, Any]],
    market: list[dict[str, Any]],
    release: str,
) -> None:
    """Boundaries with their figures, enough to draw the price map (FR-28)."""
    figures = {
        (row["level"], row["code"], row["operation"]): row
        for row in market
        if row["stratum"] == 0 and row["release"] == release
    }
    features = []
    for zone in zones:
        properties = {"code": zone["code"], "name": zone["name"]}
        for operation in ("sale", "rent"):
            row = figures[zone["level"], zone["code"], operation]
            for name in ("median_price_m2_cop", "sample_size", "status"):
                properties[f"{operation}_{name}"] = row[name]
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(zone["geometry"]),
                "properties": properties,
            }
        )
    collection = {
        "type": "FeatureCollection",
        "release": release,
        "licence": LICENCE,
        "attribution": f"{ATTRIBUTION}. Boundaries: IDECA, CC BY 4.0",
        "features": features,
    }
    path.write_text(json.dumps(collection, ensure_ascii=False), encoding="utf-8")


def _checksum(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return {"name": path.name, "size": path.stat().st_size, "sha256": digest}


def build(
    url: str,
    name: str,
    data_dir: Path,
    rules_path: Path,
    *,
    override: str | None = None,
    built_at: datetime | None = None,
) -> Path:
    """Write data/releases/<name>. Raises Blocked, and writes nothing then."""
    if not NAME.fullmatch(name):
        raise ValueError("a release is named bogota-YYYY-MM, or -r2 and up")
    directory = data_dir / "releases"
    target = directory / name
    if target.exists():
        raise FileExistsError(f"{name} exists; releases are not rebuilt")
    with rules_path.open("rb") as file:
        rules = tomllib.load(file)
    built_at = built_at or datetime.now(UTC)

    with psycopg.connect(url) as connection:
        suppression.sync(connection, data_dir)
        connection.commit()
        connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        snapshot = read_snapshot(connection, rules["simplify_degrees"])
    if not snapshot.listings:
        raise ValueError("there are no listings to release")

    month = month_revision(name)[0]
    names = {(z["level"], z["code"]): z["name"] for z in snapshot.zones}
    names["city", "bogota"] = "Bogotá"
    market = [
        {"release": name, "name": names.get((row["level"], row["code"])), **row}
        for row in zone_stats(
            snapshot.listings,
            snapshot.operations,
            [("city", "bogota"), *((z["level"], z["code"]) for z in snapshot.zones)],
            rules["min_sample"],
        )
    ]
    earlier = [
        r for r in releases(directory) if month_revision(r.name) < month_revision(name)
    ]
    previous = None
    if earlier:
        text = (earlier[-1] / "metadata.json").read_text(encoding="utf-8")
        previous = json.loads(text)["stats"]

    stats = _stats(snapshot, market)
    reasons = problems(stats, previous, built_at, rules["gate"])
    if reasons and not override:
        raise Blocked(reasons)

    partial = directory / f".{name}.part"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    _write_table(partial / "listings.parquet", snapshot.listings, LISTING)
    _write_table(partial / "price_history.parquet", snapshot.history, HISTORY)
    for level in ("city", "localidad", "barrio"):
        rows = [row for row in market if row["level"] == level]
        if earlier:
            # The series so far (FR-35), without an older build of this month.
            old = pq.read_table(earlier[-1] / f"market_{level}.parquet")
            rows = [
                row
                for row in old.to_pylist()
                if month_revision(row["release"])[0] != month
            ] + rows
        _write_market(partial, level, rows)
    for level, filename in (("barrio", "barrios"), ("localidad", "localidades")):
        _write_map(
            partial / f"zones_{filename}.geojson",
            [zone for zone in snapshot.zones if zone["level"] == level],
            market,
            name,
        )
        webfiles.compress(partial / f"zones_{filename}.geojson")
    webfiles.write(
        partial, name, snapshot.listings, snapshot.operations, snapshot.zones
    )
    metadata = {
        "release": name,
        "built_at": built_at.isoformat(),
        "licence": LICENCE,
        "attribution": ATTRIBUTION,
        "flag_rules_version": snapshot.rules_version,
        "layer_versions": snapshot.layers,
        "min_sample": rules["min_sample"],
        "override": {"reason": override, "problems": reasons} if reasons else None,
        "stats": stats,
        "files": [_checksum(path) for path in sorted(partial.iterdir())],
    }
    (partial / "metadata.json").write_text(
        json.dumps(metadata, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    partial.rename(target)
    logger.info("built %s: %d listings", target, len(snapshot.listings))
    return target


def containing(data_dir: Path, source: str, external_id: str) -> list[str]:
    """Releases that hold a listing, and so need a -rN replacement."""
    found = []
    for path in releases(data_dir / "releases"):
        table = pq.read_table(
            path / "listings.parquet", columns=["source", "external_id"]
        )
        rows = zip(
            table["source"].to_pylist(), table["external_id"].to_pylist(), strict=True
        )
        if (source, external_id) in rows:
            found.append(path.name)
    return found


def redact(data_dir: Path, *, built_at: datetime | None = None) -> list[Path]:
    """
    Take suppressed listings out of the releases already built (FR-25).

    Each month whose newest build holds one gets a new -rN build: the same data
    without those listings. Figures by zone name no listing and stay as they were.
    """
    directory = data_dir / "releases"
    gone = {(r["source"], r["external_id"]) for r in suppression.requests(data_dir)}
    newest = {month_revision(p.name)[0]: p for p in releases(directory)}
    built = []
    for month, path in sorted(newest.items()):
        listings = pq.read_table(path / "listings.parquet").to_pylist()
        removed = {
            row["listing_id"]
            for row in listings
            if (row["source"], row["external_id"]) in gone
        }
        if not removed:
            continue
        name = f"bogota-{month}-r{month_revision(path.name)[1] + 1}"
        partial = directory / f".{name}.part"
        shutil.rmtree(partial, ignore_errors=True)
        shutil.copytree(path, partial)
        history = pq.read_table(path / "price_history.parquet").to_pylist()
        for filename, rows in (
            ("listings.parquet", listings),
            ("price_history.parquet", history),
        ):
            # The columns the release was built with, which may be fewer by now.
            schema = pq.read_schema(path / filename)
            kept = [row for row in rows if row["listing_id"] not in removed]
            _write_table(partial / filename, kept, schema)
        # The series rows of this build carry its new name.
        for level in ("city", "localidad", "barrio"):
            rows = pq.read_table(path / f"market_{level}.parquet").to_pylist()
            for row in rows:
                if row["release"] == path.name:
                    row["release"] = name
            _write_market(partial, level, rows)
        for filename in ("zones_barrios.geojson", "zones_localidades.geojson"):
            zones = json.loads((path / filename).read_text(encoding="utf-8"))
            zones["release"] = name
            (partial / filename).write_text(
                json.dumps(zones, ensure_ascii=False), encoding="utf-8"
            )
            webfiles.compress(partial / filename)
        webfiles.redact(partial, name, removed)
        metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
        metadata.update(
            release=name,
            built_at=(built_at or datetime.now(UTC)).isoformat(),
            redacted_from=path.name,
            removed_listings=len(removed),
            files=[
                _checksum(file)
                for file in sorted(partial.iterdir())
                if file.name != "metadata.json"
            ],
        )
        (partial / "metadata.json").write_text(
            json.dumps(metadata, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        partial.rename(directory / name)
        built.append(directory / name)
    return built
