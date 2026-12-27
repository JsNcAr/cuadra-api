"""Known points give known zones, distances and properties."""

import json
from datetime import date
from pathlib import Path

import psycopg

from cuadra.pipeline.geo.layers import Layer, import_layer, load_layers, read
from cuadra.pipeline.quality.enrich import enrich
from cuadra.pipeline.quality.labels import sample

from . import portal_results as results
from .test_load import crawl, load, query
from .test_quality import RULES

LAYERS = load_layers(Path(__file__).resolve().parent.parent / "config/layers.toml")


def layer(code: str, **changes: object) -> Layer:
    found = next(item for item in LAYERS if item.code == code)
    return Layer(**{**found.__dict__, "crs": "4326", **changes})


def square(size: float) -> list[list[float]]:
    """A clockwise ring around the test point, 4.72 north and 74.04 west."""
    west, east = -74.04 - size, -74.04 + size
    south, north = 4.72 - size, 4.72 + size
    return [[west, south], [west, north], [east, north], [east, south], [west, south]]


def esri(attributes: dict[str, object], size: float) -> bytes:
    geometry = {"rings": [square(size)]}
    return json.dumps(
        {"features": [{"attributes": attributes, "geometry": geometry}]}
    ).encode()


def places(*entries: tuple[str, float, int]) -> bytes:
    """Points north of the test point, by degrees of latitude."""
    features = [
        {
            "properties": {"nom_est": name, "esta_oper": working},
            "geometry": {"type": "Point", "coordinates": [-74.04, 4.72 + north]},
        }
        for name, north, working in entries
    ]
    return json.dumps({"features": features}).encode()


def test_zones_distances_and_properties(database: str, tmp_path: Path) -> None:
    second = results.metrocuadrado("M2", mnrobanos="2")
    crawl(
        tmp_path,
        [
            results.metrocuadrado("M1", mnrobanos="2"),
            second,
            results.metrocuadrado("M3", marea=200.0),
        ],
    )
    load(database, tmp_path)

    contents = {
        "localidad": esri({"LocCodigo": "01", "LocNombre": "USAQUEN"}, 0.05),
        "estrato_block": esri({"CODIGO_MANZANA": "1", "ESTRATO": 6}, 0.001),
        # The closed station is nearer and must not count.
        "transmilenio": places(("Cerrada", 0.001, 2), ("Abierta", 0.01, 1)),
    }
    with psycopg.connect(database, autocommit=True) as connection:
        for code, content in contents.items():
            chosen = layer(code)
            import_layer(connection, chosen, read(chosen, content), date(2026, 1, 1))
            # Importing again replaces the layer.
            import_layer(connection, chosen, read(chosen, content), date(2026, 2, 1))
    enrich(database, RULES)
    enrich(database, RULES)

    assert query(
        database,
        "SELECT DISTINCT localidad, stratum, nearby->'transmilenio'->>'name',"
        " round((nearby->'transmilenio'->>'distance_m')::numeric, -1)"
        " FROM publish.listing",
    ) == [("USAQUEN", 6, "Abierta", 1110)]
    # M1 and M2 are on one portal with the same price and text: a repost.
    assert query(
        database,
        "SELECT external_id, property_id IS NULL FROM publish.listing ORDER BY 1",
    ) == [("M1", False), ("M2", False), ("M3", True)]

    written = sample(database, tmp_path / "labels")
    assert [path.name for path in written] == [
        "flagged.csv",
        "unflagged.csv",
        "matches.csv",
    ]
    assert sample(database, tmp_path / "labels") == []  # verdicts are kept
