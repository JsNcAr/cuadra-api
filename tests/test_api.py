"""The API answers with what the release holds (FR-30 to FR-38)."""

import json
import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from cuadra.api import models
from cuadra.api.__main__ import openapi_document
from cuadra.api.importer import import_releases
from cuadra.api.main import create_app
from cuadra.api.settings import Settings
from cuadra.pipeline.geo.layers import import_layer, read
from cuadra.pipeline.quality.enrich import enrich
from cuadra.pipeline.release import suppression
from cuadra.pipeline.release.build import LISTING, build, redact

from . import portal_results as results
from .test_enrich import esri, layer
from .test_load import crawl, load
from .test_quality import CONFLICTS, MATCHING
from .test_quality import RULES as TIERS

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "config/release.toml"
CODES = {
    "localidad": ("LocCodigo", "LocNombre"),
    "barrio": ("SCACODIGO", "SCANOMBRE"),
}


def barrio(code: str, name: str) -> bytes:
    return esri({"SCACODIGO": code, "SCANOMBRE": name}, 0.05)


def test_the_committed_contract_is_current() -> None:
    committed = (ROOT / "openapi.json").read_text(encoding="utf-8")
    assert committed == openapi_document(), "python -m cuadra.api openapi"


def test_a_listing_has_the_fields_of_the_files() -> None:
    assert list(models.Listing.model_fields) == LISTING.names


@pytest.fixture
def released(database: str, tmp_path: Path) -> Path:
    """A home directory with one release of three invented listings."""
    rent_only = {"mtiponegocio": "arriendo", "mvalorventa": 0}
    crawl(
        tmp_path,
        [
            results.metrocuadrado("M1"),
            results.metrocuadrado("M2", mvalorventa=900_000_000, marea=150.0),
            results.metrocuadrado("M3", estrato=3, **rent_only),
        ],
    )
    load(database, tmp_path)
    with psycopg.connect(database, autocommit=True) as connection:
        for code, content in (
            ("localidad", esri({"LocCodigo": "01", "LocNombre": "USAQUEN"}, 0.05)),
            ("barrio", barrio("005", "CEDRITOS")),
        ):
            chosen = layer(code, format="esri", code_field=CODES[code][0])
            chosen = replace(chosen, name_field=CODES[code][1])
            import_layer(connection, chosen, read(chosen, content), date(2026, 1, 1))
    enrich(database, TIERS, MATCHING, CONFLICTS)
    build(database, "bogota-2027-01", tmp_path, RULES)
    return tmp_path


@pytest.fixture
def client(released: Path, server_database: str) -> Iterator[TestClient]:
    import_releases(server_database, released / "releases")
    settings = Settings(server_database, rate_limit="1000/minute")
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def data(client: TestClient, path: str, **params: Any) -> Any:
    response = client.get(f"/api/v1{path}", params=params)
    assert response.status_code == 200, response.text
    assert response.json()["release"] == "bogota-2027-01"
    return response.json().get("data", response.json())


def ids(rows: list[dict[str, Any]]) -> list[str]:
    return sorted(row["external_id"] for row in rows)


@pytest.mark.parametrize(
    "params,expected",
    [
        ({}, ["M1", "M2", "M3"]),
        ({"operation": "sale"}, ["M1", "M2"]),
        ({"operation": "sale", "min_price": 600_000_000}, ["M2"]),
        ({"operation": "sale", "max_price": 600_000_000}, ["M1"]),
        ({"min_area": 100}, ["M2"]),
        ({"max_area": 100}, ["M1", "M3"]),
        ({"stratum": 3}, ["M3"]),
        ({"bedrooms": 3}, ["M1", "M2", "M3"]),
        ({"bathrooms": 2}, []),
        ({"localidad": "01"}, ["M1", "M2", "M3"]),
        ({"barrio": "005"}, ["M1", "M2", "M3"]),
        ({"barrio": "x"}, []),
        ({"active": False}, []),
    ],
)
def test_listing_filters(
    client: TestClient, params: dict[str, Any], expected: list[str]
) -> None:
    assert ids(data(client, "/listings", **params)) == expected


@pytest.mark.parametrize(
    "link,expected",
    [
        ("{url}", ["M2"]),
        ("  {url}/?utm_source=share#photos ", ["M2"]),
        ("metrocuadrado.com/inmueble/another-title/m2", ["M2"]),
        ("M2", ["M2"]),
        ("https://www.fincaraiz.com.co/apartamento/M2", []),
        ("https://example.org/inmueble/M2", []),
        ("https://www.metrocuadrado.com/", []),
        ("http://[", []),
        ("", []),
    ],
)
def test_a_pasted_link_finds_its_listing(
    client: TestClient, link: str, expected: list[str]
) -> None:
    (url,) = [
        row["url"] for row in data(client, "/listings") if row["external_id"] == "M2"
    ]
    assert ids(data(client, "/listings", link=link.format(url=url))) == expected


def test_paging_visits_each_listing_once(client: TestClient) -> None:
    seen: list[dict[str, Any]] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = client.get("/api/v1/listings", params=params).json()
        seen += page["data"]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert ids(seen) == ["M1", "M2", "M3"]
    for bad in ({"limit": 101}, {"cursor": "x"}, {"min_price": 1}):
        assert client.get("/api/v1/listings", params=bad).status_code == 422


def test_a_listing_is_the_same_as_in_the_file(
    client: TestClient, released: Path
) -> None:
    path = released / "releases/bogota-2027-01/listings.parquet"
    for row in pq.read_table(path).to_pylist():
        answer = data(client, f"/listings/{row['listing_id']}")
        history = answer.pop("price_history")
        assert history and all(point["price_cop"] for point in history)
        for name in ("nearby", "attributes"):
            row[name] = json.loads(row[name])
        for name in ("first_seen_at", "last_seen_at"):
            answer[name] = datetime.fromisoformat(answer[name])
        assert answer == row
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/v1/listings/{missing}").status_code == 404


def test_market_zones_and_releases(client: TestClient, released: Path) -> None:
    release = released / "releases/bogota-2027-01"
    city = pq.read_table(release / "market_city.parquet").to_pylist()
    served = data(client, "/market")
    by_key = {(r["operation"], r["stratum"]): r for r in served}
    assert by_key == {(r["operation"], r["stratum"]): r for r in city}
    series = data(client, "/market/series", operation="rent")
    assert series == [row for key, row in by_key.items() if key == ("rent", 0)]
    for level, filename in (("localidad", "localidades"), ("barrio", "barrios")):
        path = release / f"zones_{filename}.geojson"
        written = json.loads(path.read_text(encoding="utf-8"))["features"]
        answered = data(client, "/zones", level=level)["features"]
        assert written and [f["properties"] for f in answered] == [
            f["properties"] for f in written
        ]
        assert answered[0]["geometry"] == written[0]["geometry"]
        assert data(client, "/market", level=level)[0]["name"]
    assert client.get("/api/v1/zones", params={"level": "city"}).status_code == 422

    ((listed),) = data(client, "/releases")
    assert listed["is_current"]
    for file in listed["files"]:
        assert file["url"] == f"/files/bogota-2027-01/{file['name']}"
        assert file["size"] == (release / file["name"]).stat().st_size


def test_caching_docs_and_health(client: TestClient) -> None:
    first = client.get("/api/v1/releases")
    etag = first.headers["etag"]
    assert first.headers["cache-control"] == "public, max-age=3600"
    again = client.get("/api/v1/releases", headers={"If-None-Match": etag})
    assert (again.status_code, again.content) == (304, b"")
    assert client.get("/api/v1/docs").status_code == 200
    assert client.get("/health").json() == {
        "status": "healthy",
        "release": "bogota-2027-01",
    }
    assert client.get("/health").headers["x-request-id"]


def test_without_a_release(server_database: str) -> None:
    with TestClient(create_app(Settings(server_database))) as empty:
        assert empty.get("/health").status_code == 503
        assert empty.get("/api/v1/listings").status_code == 503


def test_the_limit_is_per_client_behind_a_proxy(server_database: str) -> None:
    app = create_app(Settings(server_database, rate_limit="2/minute"))
    proxied = ProxyHeadersMiddleware(
        app,  # type: ignore[arg-type]
        trusted_hosts="testclient",
    )
    with TestClient(app), TestClient(proxied) as client:  # type: ignore[arg-type]

        def status(address: str) -> int:
            headers = {"X-Forwarded-For": address}
            return client.get("/api/v1/openapi.json", headers=headers).status_code

        assert [status("192.0.2.1") for _ in range(3)] == [200, 200, 429]
        assert status("192.0.2.2") == 200
        limited = client.get(
            "/api/v1/openapi.json", headers={"X-Forwarded-For": "192.0.2.1"}
        )
        assert int(limited.headers["retry-after"]) > 0
        assert client.get("/health").status_code == 503  # not limited


def test_requests_succeed_during_an_import(
    client: TestClient, released: Path, server_database: str
) -> None:
    done = threading.Event()
    statuses: list[int] = []

    def ask() -> None:
        while not done.is_set():
            statuses.append(client.get("/api/v1/listings").status_code)

    reader = threading.Thread(target=ask)
    reader.start()
    try:
        for _ in range(5):
            import_releases(server_database, released / "releases")
    finally:
        done.set()
        reader.join()
    assert statuses and set(statuses) == {200}


def test_a_suppressed_listing_leaves_the_server(
    client: TestClient, released: Path, server_database: str
) -> None:
    suppression.add(released, "metrocuadrado", "M1", "asked")
    redact(released)
    directory = released / "releases"
    assert import_releases(server_database, directory) == "bogota-2027-01-r2"
    assert sorted(path.name for path in directory.iterdir()) == [
        "bogota-2027-01-r2",
        "latest.json",
    ]
    latest = (directory / "latest.json").read_text(encoding="utf-8")
    assert json.loads(latest)["release"] == "bogota-2027-01-r2"
    rows = client.get("/api/v1/listings").json()["data"]
    assert ids(rows) == ["M2", "M3"]


def test_a_damaged_file_is_not_imported(released: Path, server_database: str) -> None:
    (released / "releases/bogota-2027-01/market_city.csv").write_text(
        "changed", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="checksum"):
        import_releases(server_database, released / "releases")
