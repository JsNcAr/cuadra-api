"""
The files the website reads from a release (FR-51, FR-52; docs/MAP_FILE.md).

One map file per operation holds what filtering and drawing need, as columns of
equal length. Identifiers and portal links are in separate files that follow the
map file's row order, so the first load stays small.
"""

import gzip
import json
from collections.abc import Mapping, Sequence, Set
from datetime import date
from pathlib import Path
from typing import Any

from .aggregates import excluded

FORMAT = 1
OPERATIONS = ("rent", "sale")
LINKS_PER_FILE = 5000
DEGREES = 100_000  # coordinates are whole numbers of 1/100000 of a degree
MAX_AMENITIES = 53  # one bit each in a number JavaScript holds exactly
EPOCH = date(1970, 1, 1).toordinal()


def compress(path: Path) -> None:
    """A gzip copy beside the file, which the web server sends as it is."""
    # mtime=0: the same content gives the same bytes, and the same checksum.
    data = gzip.compress(path.read_bytes(), mtime=0)
    path.with_name(f"{path.name}.gz").write_bytes(data)


def _write(path: Path, content: dict[str, Any]) -> None:
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()
    path.write_bytes(data)
    compress(path)


def _steps(values: Sequence[int | None]) -> list[int | None]:
    """Each value as its difference from the last one present."""
    steps: list[int | None] = []
    last = 0
    for value in values:
        if value is None:
            steps.append(None)
        else:
            steps.append(value - last)
            last = value
    return steps


def _write_links(
    directory: Path,
    release: str,
    operation: str,
    ids: Sequence[str],
    urls: Sequence[str | None],
) -> None:
    for part, start in enumerate(range(0, len(ids), LINKS_PER_FILE)):
        end = start + LINKS_PER_FILE
        _write(
            directory / f"links_{operation}_{part}.json",
            {
                "release": release,
                "operation": operation,
                "first_row": start,
                "id": list(ids[start:end]),
                "url": list(urls[start:end]),
            },
        )


def write(
    directory: Path,
    release: str,
    listings: Sequence[Mapping[str, Any]],
    operations: Mapping[str, Sequence[str]],
    zones: Sequence[Mapping[str, Any]],
) -> None:
    """
    `listings` are the published rows, `operations` the active operations of
    each listing id, and `zones` the localidades and barrios.
    """
    names = {
        level: sorted(
            (zone["code"], zone["name"]) for zone in zones if zone["level"] == level
        )
        for level in ("localidad", "barrio")
    }
    position = {
        level: {code: i for i, (code, _) in enumerate(found)}
        for level, found in names.items()
    }
    amenities = sorted({a for row in listings for a in row["amenities"]})
    if len(amenities) > MAX_AMENITIES:
        raise ValueError(f"the map file holds at most {MAX_AMENITIES} amenities")
    bit = {name: 1 << i for i, name in enumerate(amenities)}

    for operation in OPERATIONS:
        price = f"{operation}_price_cop"
        # Neighbours next to each other compress far better.
        rows = sorted(
            (row for row in listings if row[price] is not None),
            key=lambda r: (
                r["barrio_code"] or "",
                r["latitude"] or 0,
                r["longitude"] or 0,
                r["listing_id"],
            ),
        )
        groups: dict[str, int] = {}
        columns: dict[str, list[Any]] = {
            # Adverts of one home share a number above 0.
            "group": [
                (
                    groups.setdefault(r["property_id"], len(groups) + 1)
                    if r["property_id"]
                    else 0
                )
                for r in rows
            ],
            **{
                short: _steps(
                    [
                        None if r[long] is None else round(r[long] * DEGREES)
                        for r in rows
                    ]
                )
                for short, long in (("lat", "latitude"), ("lon", "longitude"))
            },
            "price": [r[price] for r in rows],
            "admin_fee": [r["admin_fee_cop"] for r in rows],
            "area": [r["area_m2"] for r in rows],
            "bedrooms": [r["bedrooms"] for r in rows],
            "bathrooms": [r["bathrooms"] for r in rows],
            "parking": [r["parking_spaces"] for r in rows],
            "stratum": [r["stratum"] for r in rows],
            "localidad": [position["localidad"].get(r["localidad_code"]) for r in rows],
            "barrio": [position["barrio"].get(r["barrio_code"]) for r in rows],
            "station_m": [
                json.loads(r["nearby"]).get("transmilenio", {}).get("distance_m")
                for r in rows
            ],
            "amenities": [sum(bit[a] for a in set(r["amenities"])) for r in rows],
            "first_seen": [r["first_seen_at"].toordinal() - EPOCH for r in rows],
            "active": [
                int(operation in operations.get(r["listing_id"], ())) for r in rows
            ],
            "flagged": [int(excluded(r["quality_flags"], operation)) for r in rows],
        }
        _write(
            directory / f"map_{operation}.json",
            {
                "format": FORMAT,
                "release": release,
                "operation": operation,
                "rows": len(rows),
                "links_per_file": LINKS_PER_FILE,
                "localidades": names["localidad"],
                "barrios": names["barrio"],
                "amenities": amenities,
                "columns": columns,
            },
        )
        _write_links(
            directory,
            release,
            operation,
            [r["listing_id"] for r in rows],
            [r["url"] for r in rows],
        )


def redact(directory: Path, release: str, removed: Set[str]) -> None:
    """Rewrite the files of a copied release without some listings (FR-25)."""
    for operation in OPERATIONS:
        path = directory / f"map_{operation}.json"
        if not path.exists():  # a release built before these files
            continue
        content = json.loads(path.read_text(encoding="utf-8"))
        ids: list[str] = []
        urls: list[str | None] = []
        for part in sorted(
            directory.glob(f"links_{operation}_*.json"),
            key=lambda p: int(p.stem.rsplit("_", 1)[1]),
        ):
            links = json.loads(part.read_text(encoding="utf-8"))
            ids += links["id"]
            urls += links["url"]
            part.unlink()
            part.with_name(f"{part.name}.gz").unlink()
        keep = [i for i, listing_id in enumerate(ids) if listing_id not in removed]
        columns = content["columns"]
        for name in ("lat", "lon"):  # back to values before dropping rows
            total = 0
            values: list[int | None] = []
            for step in columns[name]:
                if step is not None:
                    total += step
                values.append(None if step is None else total)
            columns[name] = values
        content["columns"] = {
            name: [values[i] for i in keep] for name, values in columns.items()
        }
        for name in ("lat", "lon"):
            content["columns"][name] = _steps(content["columns"][name])
        content.update(release=release, rows=len(keep))
        _write(path, content)
        _write_links(
            directory,
            release,
            operation,
            [ids[i] for i in keep],
            [urls[i] for i in keep],
        )
