"""
Quality flags (FR-17, docs/DATA_QUALITY.md, config/outliers.toml).

A flagged listing stays visible and is left out of aggregates.
"""

import math
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

import psycopg


@dataclass(frozen=True)
class Offer:
    listing_id: int
    operation: str
    price_cop: int | None
    area_m2: float | None
    bedrooms: int | None
    admin_fee_cop: int | None
    barrio_id: int | None
    localidad_id: int | None
    stratum: int | None
    active: bool


@dataclass(frozen=True)
class Flag:
    listing_id: int
    operation: str | None  # None: the whole listing
    rule: str
    score: float | None = None


def load_rules(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def cross_field(offers: Iterable[Offer], rules: dict[str, Any]) -> list[Flag]:
    """Tier 2: values that do not agree with each other."""
    found: dict[tuple[int, str | None, str], Flag] = {}

    def add(offer: Offer, operation: str | None, rule: str, score: float) -> None:
        found[offer.listing_id, operation, rule] = Flag(
            offer.listing_id, operation, rule, round(score, 2)
        )

    for offer in offers:
        area = offer.area_m2
        if area and offer.price_cop:
            per_m2 = offer.price_cop / area
            limits = rules["price_m2_range"]
            low = limits[f"{offer.operation}_min"]
            if not low <= per_m2 <= limits[f"{offer.operation}_max"]:
                add(offer, offer.operation, "price_m2_range", per_m2)
        if area and offer.bedrooms:
            each = area / offer.bedrooms
            if each < rules["area_per_bedroom"]["min_m2"]:
                add(offer, None, "area_per_bedroom", each)
        if (
            rules["admin_fee_over_rent"]["enabled"]
            and offer.operation == "rent"
            and offer.price_cop
            and offer.admin_fee_cop
            and offer.admin_fee_cop > offer.price_cop
        ):
            ratio = offer.admin_fee_cop / offer.price_cop
            add(offer, "rent", "admin_fee_over_rent", ratio)
    return list(found.values())


def _levels(offer: Offer) -> list[tuple[Any, ...]]:
    """The groups an offer can be compared with, narrowest first."""
    if offer.stratum is None:
        return []
    key = (offer.operation, offer.stratum)
    levels: list[tuple[Any, ...]] = []
    if offer.barrio_id is not None:
        levels.append(("barrio", offer.barrio_id, *key))
    if offer.localidad_id is not None:
        levels.append(("localidad", offer.localidad_id, *key))
    return [*levels, ("city", None, *key)]


def outliers(offers: Sequence[Offer], rules: dict[str, Any]) -> list[Flag]:
    """Tier 3: modified z-score of ln(price per m2) among similar offers."""
    limits = rules["price_m2_outlier"]
    priced = [
        (offer, math.log(offer.price_cop / offer.area_m2))
        for offer in offers
        if offer.price_cop and offer.area_m2
    ]
    groups: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    for offer, value in priced:
        if offer.active:
            for key in _levels(offer):
                groups[key].append(value)
    centres = {}
    for key, values in groups.items():
        if len(values) < limits["min_group_size"]:
            continue
        middle = median(values)
        spread = median(abs(value - middle) for value in values)
        if spread > 0:
            centres[key] = (middle, spread)

    flags = []
    for offer, value in priced:
        centre = next((centres[k] for k in _levels(offer) if k in centres), None)
        if centre is None:
            continue
        score = 0.6745 * (value - centre[0]) / centre[1]
        if abs(score) > limits["max_score"]:
            flags.append(
                Flag(
                    offer.listing_id,
                    offer.operation,
                    "price_m2_outlier",
                    round(score, 2),
                )
            )
    return flags


def flag(cursor: psycopg.Cursor[Any], rules: dict[str, Any]) -> int:
    """Replace every flag. Returns how many there are."""
    cursor.execute("""
        SELECT l.id, o.operation, o.price_cop, l.area_m2::float8, l.bedrooms,
               l.admin_fee_cop, l.barrio_id, l.localidad_id,
               COALESCE(l.stratum_official, l.stratum_reported), o.is_active
          FROM core.listing l JOIN core.listing_offer o ON o.listing_id = l.id
         WHERE l.dataset = 'live'
         ORDER BY l.id, o.operation
        """)
    offers = [Offer(*row) for row in cursor.fetchall()]
    flags = cross_field(offers, rules) + outliers(offers, rules)
    cursor.execute("DELETE FROM core.listing_flag")
    with cursor.copy(
        "COPY core.listing_flag (listing_id, operation, rule, score, rules_version)"
        " FROM STDIN"
    ) as copy:
        for item in flags:
            copy.write_row(
                (
                    item.listing_id,
                    item.operation,
                    item.rule,
                    item.score,
                    rules["version"],
                )
            )
    return len(flags)
