"""How each spider walks its portal. No network."""

import json
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from scrapy.http import Request, TextResponse

from cuadra.pipeline.archive import Run
from cuadra.pipeline.collect.fincaraiz import Cell, FincaraizSpider, parse_search
from cuadra.pipeline.collect.metrocuadrado import MetrocuadradoSpider

from .fake_portal import fincaraiz_page


def response(url: str, body: str) -> TextResponse:
    return TextResponse(url, body=body.encode(), encoding="utf-8")


def queries(requests: Iterable[Request]) -> list[dict[str, str]]:
    return [
        {k: v[0] for k, v in parse_qs(urlsplit(r.url).query).items()} for r in requests
    ]


def test_fincaraiz_follows_the_page_count_of_the_first_page(tmp_path: Path) -> None:
    spider = FincaraizSpider(Run(tmp_path, "fincaraiz"), "https://portal.test")
    first = response("https://portal.test/a", fincaraiz_page([1, 2], 60, 3))
    requests = list(spider.parse_page(first, "rent", Cell(), 1))
    assert [r.url.rsplit("/", 1)[1] for r in requests] == ["pagina2", "pagina3"]
    assert all("/arriendo/" in r.url for r in requests)
    assert spider.run.operations["rent"].portal_total == 60
    assert not list(spider.parse_page(first, "rent", Cell(), 2))


def test_fincaraiz_splits_a_large_query_by_stratum_then_rooms(
    tmp_path: Path,
) -> None:
    spider = FincaraizSpider(Run(tmp_path, "fincaraiz"), "https://portal.test")
    large = response("https://portal.test/a", fincaraiz_page([1], 21_500, 1024))

    by_stratum = [r.url for r in spider.parse_page(large, "sale", Cell(), 1)]
    assert len(by_stratum) == 8
    assert all("/bogota-dc?&stratum%5B%5D=" in url for url in by_stratum)

    by_rooms = [r.url for r in spider.parse_page(large, "sale", Cell("6"), 1)]
    assert len(by_rooms) == 6
    assert by_rooms[1].endswith("/bogota-dc/1-habitacion?&stratum%5B%5D=6")
    # Only the unsplit query states the portal's total.
    assert spider.run.operations["sale"].portal_total == 21_500

    cell = Cell("6", "3-habitaciones")
    pages = [r.url for r in spider.parse_page(large, "sale", cell, 1)]
    # Deeper pages repeat earlier ones, so they are not asked for.
    assert pages[-1].endswith("/3-habitaciones/pagina476?&stratum%5B%5D=6")
    assert spider.run.warnings


def test_a_changed_page_is_recorded_as_an_error(tmp_path: Path) -> None:
    spider = FincaraizSpider(Run(tmp_path, "fincaraiz"), "https://portal.test")
    changed = response("https://portal.test/a", "<html>redesign</html>")
    assert not list(spider.parse_page(changed, "sale", Cell(), 1))
    assert "unexpected shape" in spider.run.errors[0]
    with pytest.raises(ValueError):
        parse_search("<html></html>")


def metrocuadrado(tmp_path: Path, max_pages: int | None = None) -> MetrocuadradoSpider:
    return MetrocuadradoSpider(
        Run(tmp_path, "metrocuadrado"),
        "https://portal.test",
        max_pages,
        api_key="secret",
    )


def result(total: int, ids: list[str]) -> TextResponse:
    body = {"totalHits": total, "results": [{"midinmueble": i} for i in ids]}
    return response("https://portal.test/s", json.dumps(body))


def test_a_small_query_is_paged_in_steps_of_50(tmp_path: Path) -> None:
    spider = metrocuadrado(tmp_path)
    requests = list(spider.parse_result(result(120, ["a", "b", "a"]), "rent", (), 0))
    assert [q["from"] for q in queries(requests)] == ["50", "100"]
    assert spider.run.operations["rent"].listing_ids == {"a", "b"}


def test_a_large_query_is_split_by_rooms_then_bathrooms(tmp_path: Path) -> None:
    spider = metrocuadrado(tmp_path)
    by_rooms = queries(spider.parse_result(result(28_000, []), "sale", (), 0))
    assert [q["roomList"] for q in by_rooms] == ["0", "1", "2", "3", "4", "5"]

    three = (("roomList", 3),)
    by_bathrooms = queries(spider.parse_result(result(15_000, []), "sale", three, 0))
    assert {q["roomList"] for q in by_bathrooms} == {"3"}
    assert len(by_bathrooms) == 6
    # Only the unsplit query states the portal's total.
    assert spider.run.operations["sale"].portal_total == 28_000


def test_a_cell_still_too_large_warns_and_takes_what_it_can(tmp_path: Path) -> None:
    spider = metrocuadrado(tmp_path)
    cell = (("roomList", 3), ("bathroomList", 2))
    requests = list(spider.parse_result(result(12_000, []), "sale", cell, 0))
    assert len(requests) == 199
    assert spider.run.warnings


def test_a_trial_run_stops_early(tmp_path: Path) -> None:
    spider = metrocuadrado(tmp_path, max_pages=2)
    assert len(list(spider.parse_result(result(500, []), "rent", (), 0))) == 1
