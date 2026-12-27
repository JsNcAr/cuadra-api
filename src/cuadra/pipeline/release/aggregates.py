"""
Price figures by zone (FR-28, FR-34).

Only active, priced, unflagged offers count, and a property listed several
times counts once. Medians and quartiles, never means.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from statistics import median, quantiles
from typing import Any

FIGURES = (
    "median_price_cop",
    "median_price_m2_cop",
    "p25_price_m2_cop",
    "p75_price_m2_cop",
)
KEY = ("level", "code", "operation", "stratum")


def _excluded(flags: Sequence[str], operation: str) -> bool:
    """A flag without an operation is about the whole listing."""
    return any(":" not in f or f.startswith(f"{operation}:") for f in flags)


def zone_stats(
    listings: Iterable[Mapping[str, Any]],
    operations: Mapping[Any, Sequence[str]],
    zones: Iterable[tuple[str, str]],
    min_sample: int,
) -> list[dict[str, Any]]:
    """
    One row per zone, operation and stratum (0: all strata).

    `operations` holds the active operations of each listing id, and `zones` the
    (level, code) pairs that get an all-strata row even without listings.
    """
    groups: dict[tuple[str, str, str, int], dict[Any, list[tuple[float, float]]]]
    groups = defaultdict(lambda: defaultdict(list))
    for listing in listings:
        area = listing["area_m2"]
        for operation in operations.get(listing["listing_id"], ()):
            price = listing[f"{operation}_price_cop"]
            if not price or not area or _excluded(listing["quality_flags"], operation):
                continue
            home = listing["property_id"] or listing["listing_id"]
            places = [("city", "bogota")] if listing["localidad_code"] else []
            places += [
                (level, listing[f"{level}_code"])
                for level in ("localidad", "barrio")
                if listing[f"{level}_code"]
            ]
            for place in places:
                for stratum in {0, listing["stratum"] or 0}:
                    key = (*place, operation, stratum)
                    groups[key][home].append((price, price / float(area)))

    wanted = set(groups) | {
        (level, code, operation, 0)
        for level, code in zones
        for operation in ("sale", "rent")
    }
    rows = []
    for key in sorted(wanted):
        homes = groups.get(key, {})
        prices = [median(p for p, _ in values) for values in homes.values()]
        per_m2 = [median(m for _, m in values) for values in homes.values()]
        row = dict(zip(KEY, key, strict=True), sample_size=len(homes))
        if len(homes) >= max(min_sample, 2):
            low, _, high = quantiles(per_m2, n=4, method="inclusive")
            figures = (median(prices), median(per_m2), low, high)
            row.update(zip(FIGURES, map(round, figures), strict=True), status="ok")
        else:
            row.update(dict.fromkeys(FIGURES), status="small_sample")
        rows.append(row)
    return rows
