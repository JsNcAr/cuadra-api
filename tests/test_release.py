"""What a release holds, leaves out and refuses."""

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

from cuadra.core.scrub import scrub_address
from cuadra.pipeline.release import suppression, webfiles
from cuadra.pipeline.release.aggregates import zone_stats
from cuadra.pipeline.release.build import (
    LISTING,
    Blocked,
    build,
    containing,
    redact,
)
from cuadra.pipeline.release.gate import problems

from . import portal_results as results
from .test_load import crawl, load, query

RULES = Path(__file__).resolve().parent.parent / "config/release.toml"


@pytest.mark.parametrize(
    "given,published",
    [
        ("Calle 1 # 2-3", "Calle 1 # 2-3"),
        ("Carrera 7 # 120 - 45 Apto 501 Garaje 12", "Carrera 7 # 120 - 45"),
        ("Cra 9 #80-12, apartamento 302, Torre 2", "Cra 9 #80-12, Torre 2"),
        ("Calle 5, ap. 4 y 5", "Calle 5"),
        ("Calle 5 cel 300 123 4567", "Calle 5"),
        ("Calle 5 alguien@example.test", "Calle 5"),
        ("Apto 101", None),
        ("CR 9 # 1-2 GJ 101", "CR 9 # 1-2"),
        ("CR 9 # 1-2 AP DUPLEX 501", "CR 9 # 1-2"),
        ("Calle 5 apto No. 302", "Calle 5"),
        ("Calle 9#9-99 Apto (501) Edificio El Abra", "Calle 9#9-99 Edificio El Abra"),
        ("Calle 5 parqueadero (12)", "Calle 5"),
        ("Calle 5 3001234567", "Calle 5"),
        ("Calle 5 1234567", "Calle 5"),
        ("DG 9B # 10B - 20 Int 9 :501", "DG 9B # 10B - 20 Int 9"),
        ("kr 99 b 9 a 99 to 9 501", "kr 99 b 9 a 99 to 9"),
        ("CR 100 20 30 TO 9AP 501", "CR 100 20 30 TO 9"),
        ("Calle 80 # 45 - 12 501", "Calle 80 # 45 - 12"),
        ("Carrera 7 501 Torre 2", "Carrera 7 Torre 2"),
        ("Avenida 68 # 100 - 25 Torre 3", "Avenida 68 # 100 - 25 Torre 3"),
        ("Calle 127 # 9 - 33", "Calle 127 # 9 - 33"),
    ],
)
def test_private_details_leave_the_address(given: str, published: str | None) -> None:
    assert scrub_address(given) == published


def listing(number: int, price: int, **changes: object) -> dict[str, object]:
    return {
        "listing_id": str(number),
        "property_id": None,
        "area_m2": 100.0,
        "sale_price_cop": price,
        "rent_price_cop": None,
        "stratum": 4,
        "localidad_code": "01",
        "barrio_code": "a",
        "quality_flags": [],
        **changes,
    }


def test_figures_count_properties_and_skip_flags() -> None:
    listings = [
        listing(1, 100_000_000),
        listing(2, 300_000_000, property_id="p"),
        listing(3, 300_000_000, property_id="p"),
        listing(4, 500_000_000),
        listing(5, 900_000_000, quality_flags=["sale:price_m2_outlier"]),
        listing(6, 900_000_000),  # not active
    ]
    active = {str(n): ["sale"] for n in range(1, 6)}
    rows = zone_stats(listings, active, [("barrio", "empty")], 3)
    found = {(r["level"], r["code"], r["operation"], r["stratum"]): r for r in rows}
    city = found["city", "bogota", "sale", 0]
    assert (city["sample_size"], city["median_price_m2_cop"]) == (3, 3_000_000)
    assert found["barrio", "a", "sale", 4]["status"] == "ok"
    assert found["barrio", "empty", "rent", 0]["median_price_cop"] is None
    small = zone_stats(listings, active, [], 30)[0]
    assert (small["status"], small["median_price_m2_cop"]) == ("small_sample", None)


def advert(number: int, price: int, **changes: object) -> dict[str, object]:
    return {
        **listing(number, price),
        "listing_id": f"id-{number}",
        "url": f"https://example.test/{number}",
        "rent_price_cop": None,
        "admin_fee_cop": None,
        "latitude": 4.6 + number / 1000,
        "longitude": -74.1,
        "bedrooms": 2,
        "bathrooms": 1,
        "parking_spaces": 0,
        "amenities": ["pool"] if number == 2 else [],
        "nearby": '{"transmilenio": {"distance_m": 120}}' if number == 1 else "{}",
        "first_seen_at": datetime(1970, 1, 3, tzinfo=UTC),
        **changes,
    }


def read_json(path: Path) -> Any:
    content = json.loads(path.read_text(encoding="utf-8"))
    packed = path.with_name(f"{path.name}.gz").read_bytes()
    assert json.loads(gzip.decompress(packed)) == content
    return content


def test_the_map_files_hold_what_the_website_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webfiles, "LINKS_PER_FILE", 2)
    adverts = [
        advert(1, 100_000_000, property_id="home"),
        advert(2, 200_000_000, property_id="home"),
        advert(3, 300_000_000, latitude=None, quality_flags=["sale:outlier"]),
        advert(4, 400_000_000, rent_price_cop=2_000_000),
    ]
    zones = [
        {"level": "localidad", "code": "01", "name": "Una"},
        {"level": "barrio", "code": "a", "name": "Barrio A"},
    ]
    active = {"id-1": ["sale"], "id-4": ["rent"]}
    webfiles.write(tmp_path, "bogota-2027-01", adverts, active, zones)

    sale = read_json(tmp_path / "map_sale.json")
    columns = sale["columns"]
    assert sale["rows"] == 4 and {len(v) for v in columns.values()} == {4}
    # The advert without coordinates sorts first; the others follow northwards.
    assert columns["price"] == [300_000_000, 100_000_000, 200_000_000, 400_000_000]
    assert columns["lat"] == [None, 460_100, 100, 200]
    assert columns["group"] == [0, 1, 1, 0]
    assert columns["station_m"] == [None, 120, None, None]
    assert columns["amenities"] == [0, 0, 1, 0] and sale["amenities"] == ["pool"]
    assert columns["first_seen"] == [2, 2, 2, 2]
    assert columns["active"] == [0, 1, 0, 0]
    assert columns["flagged"] == [1, 0, 0, 0]
    assert columns["barrio"] == [0, 0, 0, 0]
    assert read_json(tmp_path / "links_sale_1.json") == {
        "release": "bogota-2027-01",
        "operation": "sale",
        "first_row": 2,
        "id": ["id-2", "id-4"],
        "url": ["https://example.test/2", "https://example.test/4"],
    }
    rent = read_json(tmp_path / "map_rent.json")
    assert (rent["rows"], rent["columns"]["active"]) == (1, [1])

    webfiles.redact(tmp_path, "bogota-2027-01-r2", {"id-1", "id-4"})
    sale = read_json(tmp_path / "map_sale.json")
    assert (sale["release"], sale["rows"]) == ("bogota-2027-01-r2", 2)
    assert sale["columns"]["lat"] == [None, 460_200]
    assert read_json(tmp_path / "links_sale_0.json")["id"] == ["id-3", "id-2"]
    assert not (tmp_path / "links_sale_1.json").exists()
    assert read_json(tmp_path / "map_rent.json")["rows"] == 0
    assert not list(tmp_path.glob("links_rent_*"))


def test_the_gate_reports_what_changed() -> None:
    built = datetime(2027, 2, 1, tzinfo=UTC)
    before = {
        "active_listings": {"a": 100},
        "empty_rate": {"floor": 0.1},
        "city_median_price_m2_cop": {"sale": 100},
        "flagged_share": 0.01,
        "last_full_crawl": {"a": built.isoformat()},
    }
    limits = {
        "max_source_drop": 0.3,
        "max_empty_rate_rise": 0.1,
        "max_median_move": 0.15,
        "max_flagged_rise": 0.02,
        "max_crawl_age_days": 35,
    }
    assert problems(before, before, built, limits) == []
    after = {
        "active_listings": {"a": 69},
        "empty_rate": {"floor": 0.3},
        "city_median_price_m2_cop": {"sale": 120},
        "flagged_share": 0.05,
        "last_full_crawl": {"a": (built - timedelta(days=40)).isoformat()},
    }
    assert len(problems(after, before, built, limits)) == 5


def test_a_release_holds_public_data_only(database: str, tmp_path: Path) -> None:
    crawl(tmp_path, [results.metrocuadrado("M1"), results.metrocuadrado("M2")])
    load(database, tmp_path)
    ((columns,),) = query(
        database,
        "SELECT array_agg(column_name::text ORDER BY ordinal_position)"
        " FROM information_schema.columns"
        " WHERE table_schema = 'publish' AND table_name = 'listing'",
    )
    assert columns == LISTING.names

    first = build(database, "bogota-2027-01", tmp_path, RULES)
    with pytest.raises(FileExistsError):
        build(database, "bogota-2027-01", tmp_path, RULES)
    metadata = json.loads((first / "metadata.json").read_text(encoding="utf-8"))
    assert {f["name"] for f in metadata["files"]} == {
        path.name for path in first.iterdir() if path.name != "metadata.json"
    }
    rows = pq.read_table(first / "listings.parquet").to_pylist()
    assert [row["external_id"] for row in rows] == ["M1", "M2"]
    assert read_json(first / "map_sale.json")["rows"] == 2
    assert len(read_json(first / "links_sale_0.json")["url"]) == 2
    read_json(first / "zones_barrios.geojson")  # the compressed copy matches
    written = json.dumps(rows, default=str)
    for path in first.iterdir():
        if path.suffix == ".gz":
            continue
        if path.suffix != ".parquet":
            written += path.read_text(encoding="utf-8")
        else:
            written += json.dumps(pq.read_table(path).to_pylist(), default=str)
    for private in ("Texto libre", "PHONE-SENTINEL", "Persona", "_p.jpg"):
        assert private not in written

    suppression.add(tmp_path, "metrocuadrado", "M1", "asked")
    assert containing(tmp_path, "metrocuadrado", "M1") == ["bogota-2027-01"]
    # Half of the source is gone, so the gate asks for a person.
    with pytest.raises(Blocked, match="fell from 2 to 1"):
        build(database, "bogota-2027-01-r2", tmp_path, RULES)
    assert not (tmp_path / "releases/bogota-2027-01-r2").exists()
    second = build(database, "bogota-2027-01-r2", tmp_path, RULES, override="removal")
    read_json(second / "zones_localidades.geojson")
    for name in ("listings", "price_history"):
        table = pq.read_table(second / f"{name}.parquet").to_pylist()
        assert {row["listing_id"] for row in table} == {rows[1]["listing_id"]}
    third = build(database, "bogota-2027-02", tmp_path, RULES)
    market = pq.read_table(third / "market_city.parquet").to_pylist()
    assert {row["release"] for row in market} == {
        "bogota-2027-01-r2",
        "bogota-2027-02",
    }
    # An older month is redacted, not rebuilt from today's data.
    suppression.add(tmp_path, "metrocuadrado", "M2", "asked")
    redacted = redact(tmp_path)
    assert [path.name for path in redacted] == [
        "bogota-2027-01-r3",
        "bogota-2027-02-r2",
    ]
    for path in redacted:
        assert pq.read_table(path / "listings.parquet").num_rows == 0
        assert read_json(path / "map_sale.json")["rows"] == 0
        assert not list(path.glob("links_*"))
    assert redact(tmp_path) == []
