"""
Metrocuadrado: the search API its website uses (docs/DATA_SOURCES.md).

One query reaches about 10,000 results, so a larger one is split by rooms and
then by bathrooms. The order is not stable, so results are de-duplicated by ID.
"""

import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from scrapy.http import Request, Response, TextResponse

from ..archive import Run
from .base import OPERATIONS, PortalSpider

BASE_URL = "https://www.metrocuadrado.com"
PAGE_SIZE = 50
REACHABLE = 10_000
# Query parameter and the values that together cover every listing.
SPLITS = (("roomList", range(6)), ("bathroomList", range(6)))


@dataclass(frozen=True)
class SearchResult:
    total: int
    listings: list[dict[str, Any]]

    @property
    def ids(self) -> list[str]:
        return [str(listing["midinmueble"]) for listing in self.listings]


def parse_search(body: str) -> SearchResult:
    data = json.loads(body)
    return SearchResult(data["totalHits"], data["results"] or [])


class MetrocuadradoSpider(PortalSpider):
    name = "metrocuadrado"

    def __init__(
        self,
        run: Run,
        base_url: str,
        max_pages: int | None = None,
        *,
        api_key: str,
    ):
        super().__init__(run, base_url, max_pages)
        self.api_key = api_key

    def search_request(
        self, operation: str, filters: tuple[tuple[str, int], ...], start: int
    ) -> Request:
        query = {
            "realEstateTypeList": "apartamento",
            "realEstateBusinessList": OPERATIONS[operation],
            "city": "bogot\u00e1",
            "from": start,
            "size": PAGE_SIZE,
            **dict(filters),
        }
        return Request(
            f"{self.base_url}/rest-search/search?{urlencode(query)}",
            headers={"X-Api-Key": self.api_key, "Accept": "application/json"},
            callback=self.parse_result,
            errback=self.failed,
            cb_kwargs={"operation": operation, "filters": filters, "start": start},
        )

    async def start(self) -> AsyncIterator[Request]:
        for operation in OPERATIONS:
            yield self.search_request(operation, (), 0)

    def parse_result(
        self,
        response: Response,
        operation: str,
        filters: tuple[tuple[str, int], ...],
        start: int,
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
        if start > 0:
            return
        if not filters:
            count.portal_total = result.total

        if result.total > REACHABLE and len(filters) < len(SPLITS):
            name, values = SPLITS[len(filters)]
            for value in values:
                yield self.search_request(operation, (*filters, (name, value)), 0)
            return
        if result.total > REACHABLE:
            self.run.warnings.append(
                f"{operation} {dict(filters)}: {result.total} results, "
                f"only {REACHABLE} reachable"
            )
        starts = range(PAGE_SIZE, min(result.total, REACHABLE), PAGE_SIZE)
        if self.max_pages is not None:
            starts = starts[: self.max_pages - 1]
        for offset in starts:
            yield self.search_request(operation, filters, offset)
