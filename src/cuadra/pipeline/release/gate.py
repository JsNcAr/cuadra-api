"""Reasons not to publish a release (FR-24), from its figures and the last's."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any


def problems(
    stats: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    built_at: datetime,
    limits: Mapping[str, float],
) -> list[str]:
    found = []
    oldest = built_at - timedelta(days=limits["max_crawl_age_days"])
    for source, finished in stats["last_full_crawl"].items():
        if finished is None or datetime.fromisoformat(finished) < oldest:
            found.append(f"{source} has no recent full crawl")
    if previous is None:
        return found

    for source, before in previous["active_listings"].items():
        now = stats["active_listings"].get(source, 0)
        if before and (before - now) / before > limits["max_source_drop"]:
            found.append(f"{source} listings fell from {before} to {now}")
    for name, rate in stats["empty_rate"].items():
        rise = rate - previous["empty_rate"].get(name, rate)
        if rise > limits["max_empty_rate_rise"]:
            found.append(f"{name} is empty in {rise:.0%} more listings")
    for operation, before in previous["city_median_price_m2_cop"].items():
        now = stats["city_median_price_m2_cop"].get(operation)
        if before and now:
            move = abs(now - before) / before
            if move > limits["max_median_move"]:
                found.append(f"city {operation} median moved {move:.0%}")
    rise = stats["flagged_share"] - previous["flagged_share"]
    if rise > limits["max_flagged_rise"]:
        found.append(f"flagged listings rose by {rise:.1%}")
    return found
