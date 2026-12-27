"""What every spider shares: the run record, failures and polite settings."""

from typing import Any, cast

import scrapy
from scrapy.crawler import Crawler
from scrapy.http import Request, Response, TextResponse
from twisted.python.failure import Failure

from ..archive import Run

OPERATIONS = {"sale": "venta", "rent": "arriendo"}


def crawl_settings() -> dict[str, Any]:
    return {
        # NFR-08: at most 1 request a second per source.
        "DOWNLOAD_DELAY": 1.0,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": "cuadra/0.1",
        "DOWNLOAD_MAXSIZE": 20 * 1024 * 1024,
        "DOWNLOAD_TIMEOUT": 60,
        "RETRY_TIMES": 3,
        "TELNETCONSOLE_ENABLED": False,
        # A lower number than HttpCompression (590) so the body is stored
        # decompressed.
        "DOWNLOADER_MIDDLEWARES": {
            "cuadra.pipeline.collect.base.ArchiveMiddleware": 50,
        },
        # An error here would otherwise be silent in the run record.
        "LOG_LEVEL": "INFO",
    }


class ArchiveMiddleware:
    """Save each response before the spider sees it (FR-04)."""

    def __init__(self, crawler: Crawler) -> None:
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> "ArchiveMiddleware":
        return cls(crawler)

    def process_response(self, request: Request, response: Response) -> Response:
        if not request.url.endswith("/robots.txt"):
            assert isinstance(response, TextResponse), response.url
            spider = cast(PortalSpider, self.crawler.spider)
            spider.run.save(response.url, response.status, response.text)
        return response


class PortalSpider(scrapy.Spider):
    run: Run

    def __init__(self, run: Run, base_url: str, max_pages: int | None = None):
        super().__init__()
        self.run = run
        self.base_url = base_url.rstrip("/")
        self.max_pages = max_pages

    def failed(self, failure: Failure) -> None:
        request: Request = failure.request  # type: ignore[attr-defined]
        self.run.errors.append(f"{request.url}: {failure.value!r}"[:300])

    def unexpected(self, response: Response, error: Exception) -> None:
        """The portal answered with something the parser does not know."""
        self.run.errors.append(f"{response.url}: unexpected shape: {error!r}"[:300])
