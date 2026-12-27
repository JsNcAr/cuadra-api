"""
Fincaraiz: search pages carry their results as JSON (docs/DATA_SOURCES.md).

A query serves about 10,000 distinct listings: deeper pages, though they exist,
repeat earlier ones. A larger query is split by stratum, and a stratum that is
still too large by rooms. Listings with no stratum value at all are only seen if
they are among the first 10,000 of the unsplit query (about 0.4% of sales had
none on 2026-12-27).
"""

import json
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

from scrapy.http import Request, Response, TextResponse

from .base import OPERATIONS, PortalSpider

BASE_URL = "https://www.fincaraiz.com.co"
PAGE_SIZE = 21
REACHABLE = 10_000
# The portal's values: 0 is unknown and 110 is another "not given".
STRATA = ("0", "1", "2", "3", "4", "5", "6", "110")
ROOMS = (
    "0-habitaciones",
    "1-habitacion",
    "2-habitaciones",
    "3-habitaciones",
    "4-habitaciones",
    "5-o-mas-habitaciones",
)
_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


@dataclass(frozen=True)
class SearchPage:
    total: int
    last_page: int
    listings: list[dict[str, Any]]

    @property
    def ids(self) -> list[str]:
        return [str(listing["id"]) for listing in self.listings]


def parse_search(html: str) -> SearchPage:
    match = _NEXT_DATA.search(html)
    if match is None:
        raise ValueError("no __NEXT_DATA__ block")
    search = json.loads(match[1])["props"]["pageProps"]["fetchResult"]["searchFast"]
    pages = search["paginatorInfo"]
    return SearchPage(pages["total"], pages["lastPage"], search["data"])


@dataclass(frozen=True)
class Cell:
    """One query of an operation. No stratum and no rooms: everything."""

    stratum: str | None = None
    rooms: str | None = None


class FincaraizSpider(PortalSpider):
    name = "fincaraiz"

    def page_request(self, operation: str, cell: Cell, page: int) -> Request:
        url = f"{self.base_url}/{OPERATIONS[operation]}/apartamentos/bogota/bogota-dc"
        if cell.rooms:
            url += f"/{cell.rooms}"
        if page > 1:
            url += f"/pagina{page}"
        if cell.stratum:
            url += f"?&stratum%5B%5D={cell.stratum}"
        return Request(
            url,
            callback=self.parse_page,
            errback=self.failed,
            cb_kwargs={"operation": operation, "cell": cell, "page": page},
        )

    async def start(self) -> AsyncIterator[Request]:
        for operation in OPERATIONS:
            yield self.page_request(operation, Cell(), 1)

    def parse_page(
        self, response: Response, operation: str, cell: Cell, page: int
    ) -> Iterator[Request]:
        assert isinstance(response, TextResponse)
        try:
            result = parse_search(response.text)
            ids = result.ids
        except (KeyError, TypeError, ValueError) as error:
            self.unexpected(response, error)
            return
        count = self.run.operations[operation]
        count.listing_ids.update(ids)
        if page > 1:
            return
        if cell == Cell():
            count.portal_total = result.total

        if result.total > REACHABLE:
            if cell.stratum is None:
                for stratum in STRATA:
                    yield self.page_request(operation, Cell(stratum), 1)
                return
            if cell.rooms is None:
                for rooms in ROOMS:
                    yield self.page_request(operation, Cell(cell.stratum, rooms), 1)
                return
            self.run.warnings.append(
                f"{operation} {cell}: {result.total} results, "
                f"only {REACHABLE} reachable"
            )
        last = min(result.last_page, REACHABLE // PAGE_SIZE)
        if self.max_pages is not None:
            last = min(last, self.max_pages)
        for number in range(2, last + 1):
            yield self.page_request(operation, cell, number)
