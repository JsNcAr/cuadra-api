"""A fixed-window rate limit per client address, in this process (NFR-03)."""

import math
import time

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class RateLimit:
    """
    One budget per client across the whole API.

    Behind a proxy, uvicorn must trust its forwarded headers, or every client
    counts as the proxy. With several workers each keeps its own count.
    """

    def __init__(self, app: ASGIApp, limit: str, path_prefix: str) -> None:
        self.app = app
        self.limit = parse(limit)
        self.prefix = path_prefix
        self.windows = FixedWindowRateLimiter(MemoryStorage())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            await self.app(scope, receive, send)
            return
        client = Request(scope).client
        key = client.host if client else "unknown"
        if self.windows.hit(self.limit, key):
            await self.app(scope, receive, send)
            return
        reset = self.windows.get_window_stats(self.limit, key).reset_time
        wait = max(1, math.ceil(reset - time.time()))
        response = JSONResponse(
            {"detail": f"Too many requests. Try again in {wait} seconds."},
            status_code=429,
            headers={"Retry-After": str(wait)},
        )
        await response(scope, receive, send)
