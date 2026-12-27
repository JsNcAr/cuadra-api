"""A local stand-in for both portals, with invented listings."""

import gzip
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


def fincaraiz_page(ids: list[int], total: int, last_page: int) -> str:
    search = {
        "data": [{"id": number} for number in ids],
        "paginatorInfo": {"total": total, "lastPage": last_page},
    }
    data = {"props": {"pageProps": {"fetchResult": {"searchFast": search}}}}
    return f'<script id="__NEXT_DATA__" type="x">{json.dumps(data)}</script>'


class Portal(BaseHTTPRequestHandler):
    api_keys: list[str | None] = []

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        rent = "arriendo" in self.path
        base = 1000 if rent else 0
        if url.path == "/robots.txt":
            self.reply("User-agent: *\nDisallow: /private/\n")
        elif url.path == "/rest-search/search":
            Portal.api_keys.append(self.headers.get("X-Api-Key"))
            start = int(parse_qs(url.query)["from"][0])
            results = [
                {"midinmueble": f"M{base + n}"}
                for n in range(start, min(start + 50, 60))
            ]
            self.reply(json.dumps({"totalHits": 60, "results": results}))
        else:
            page = 2 if url.path.endswith("/pagina2") else 1
            self.reply(fincaraiz_page([base + page * 10, base + page * 10 + 1], 4, 2))

    def reply(self, body: str) -> None:
        data = gzip.compress(body.encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def fake_portal() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Portal)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
