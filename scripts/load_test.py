"""
Time the API's main requests under concurrent load (NFR-02).

    uv run python scripts/load_test.py http://127.0.0.1:8000 --requests 2000

Run the server with CUADRA_API_RATE_LIMIT set high, or the limit answers most.
"""

import argparse
import json
import random
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from statistics import quantiles


def get(url: str) -> tuple[float, int]:
    started = time.perf_counter()
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310
        response.read()
        status: int = response.status
    return (time.perf_counter() - started) * 1000, status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=10)
    args = parser.parse_args()
    api = f"{args.base}/api/v1"
    with urllib.request.urlopen(f"{api}/listings?limit=100") as response:  # nosec B310
        sample = json.load(response)["data"]
    ids = [row["listing_id"] for row in sample]
    barrios = [row["barrio_code"] for row in sample if row["barrio_code"]]
    paths = {
        "listings": lambda: "/listings?limit=100",
        "filtered": lambda: "/listings?operation=sale&stratum=4&min_area=60"
        "&max_price=600000000",
        "barrio": lambda: f"/listings?barrio={random.choice(barrios)}",
        "rare": lambda: "/listings?operation=rent&min_area=900",
        "one": lambda: f"/listings/{random.choice(ids)}",
        "zones": lambda: "/zones?level=barrio",
        "market": lambda: "/market?level=barrio&operation=sale",
    }
    slow = False
    with ThreadPoolExecutor(args.concurrency) as pool:
        for name, path in paths.items():
            urls = [api + path() for _ in range(args.requests // len(paths))]
            results = list(pool.map(get, urls))
            p95 = quantiles([ms for ms, _ in results], n=20)[-1]
            slow |= p95 > 500
            print(f"{name:10} {len(results):5} requests  p95 {p95:6.0f} ms")
    return int(slow)


if __name__ == "__main__":
    sys.exit(main())
