"""History across crawls, with a real PostGIS."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, LiteralString

import psycopg

from cuadra.core.catalog import load_catalog
from cuadra.core.limits import load_limits
from cuadra.pipeline.archive import Run
from cuadra.pipeline.db.load import LoadResult, load_all

from . import portal_results as results

CONFIG = Path(__file__).resolve().parent.parent / "config"
CATALOG = load_catalog(CONFIG / "catalog.toml")
LIMITS = load_limits(CONFIG / "quarantine.toml")


def crawl(
    data_dir: Path, listings: Sequence[dict[str, Any]], *, complete: bool = True
) -> None:
    """Store a Metrocuadrado run as a crawl would."""
    run = Run(data_dir, "metrocuadrado", limited=not complete)
    body = {"totalHits": len(listings), "results": list(listings)}
    run.save("https://portal.test/s", 200, json.dumps(body))
    for count in run.operations.values():
        count.listing_ids = {item["midinmueble"] for item in listings}
        count.portal_total = len(listings)
    run.finish()


def load(url: str, data_dir: Path) -> list[LoadResult]:
    return load_all(url, data_dir, CATALOG, LIMITS)


def query(url: str, sql: LiteralString) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as connection:
        return connection.execute(sql).fetchall()


OFFERS = """SELECT l.external_id, o.operation, o.price_cop, o.missed_crawls,
                   o.is_active
              FROM core.listing_offer o JOIN core.listing l ON l.id = o.listing_id
             ORDER BY 1, 2"""


def test_prices_changes_and_history(database: str, tmp_path: Path) -> None:
    sale_only: dict[str, Any] = {"mtiponegocio": "venta", "mvalorarriendo": 0}
    crawl(tmp_path, [results.metrocuadrado(**sale_only)])
    crawl(
        tmp_path,
        [results.metrocuadrado(mvalorventa=450_000_000, marea=92.0, **sale_only)],
    )
    assert [r.listings for r in load(database, tmp_path)] == [1, 1]
    assert load(database, tmp_path) == []  # nothing left to load

    assert query(database, OFFERS) == [("M1", "sale", 450_000_000, 0, True)]
    assert query(database, "SELECT count(*) FROM core.price_observation") == [(2,)]
    assert query(database, "SELECT changes FROM core.listing_change") == [
        ({"area_m2": [90, 92]},)
    ]
    assert query(
        database, "SELECT price_cop FROM publish.price_history ORDER BY observed_at"
    ) == [(500_000_000,), (450_000_000,)]


def test_inactive_after_two_complete_crawls_without_it(
    database: str, tmp_path: Path
) -> None:
    both = results.metrocuadrado("M1")
    stays = results.metrocuadrado("M2")
    crawl(tmp_path, [both, stays])
    crawl(tmp_path, [stays])
    crawl(tmp_path, [stays], complete=False)  # marks nothing
    load(database, tmp_path)
    assert query(database, OFFERS)[:2] == [
        ("M1", "rent", 2_500_000, 1, True),
        ("M1", "sale", 500_000_000, 1, True),
    ]
    # The rent offer is gone from M2, and M1 is gone a second time.
    sale = results.metrocuadrado("M2", mtiponegocio="venta")
    crawl(tmp_path, [sale])
    crawl(tmp_path, [sale])
    load(database, tmp_path)
    assert [(row[0], row[1], row[4]) for row in query(database, OFFERS)] == [
        ("M1", "rent", False),
        ("M1", "sale", False),
        ("M2", "rent", False),
        ("M2", "sale", True),
    ]


def test_quarantine_keeps_a_known_listing_present(
    database: str, tmp_path: Path
) -> None:
    crawl(tmp_path, [results.metrocuadrado()])
    crawl(tmp_path, [results.metrocuadrado(marea=9000.0)])
    crawl(tmp_path, [results.metrocuadrado(marea=9000.0)])
    assert [r.quarantined for r in load(database, tmp_path)] == [0, 1, 1]
    assert all(row[3] == 0 for row in query(database, OFFERS))
    assert query(database, "SELECT area_m2 FROM core.listing") == [(90,)]
    assert query(database, "SELECT reason FROM private.quarantine LIMIT 1") == [
        ("area_m2=9000.0 outside limits",)
    ]


def test_private_fields_stay_out_of_the_public_views(
    database: str, tmp_path: Path
) -> None:
    crawl(tmp_path, [results.metrocuadrado()])
    load(database, tmp_path)
    ((row,),) = query(database, "SELECT row_to_json(p) FROM publish.listing p")
    assert "Texto libre" not in json.dumps(row)
    assert row["amenities"] == ["elevator"]
    assert row["attributes"] == {"closets": 2, "view": "Exterior"}
    assert (row["latitude"], row["geo_precision"]) == (4.72, "approximate")
