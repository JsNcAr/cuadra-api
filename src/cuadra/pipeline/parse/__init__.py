"""
One parser per source: a raw search result becomes a ListingRecord (FR-06).

A parser raises ValueError (pydantic's ValidationError is one) for a result it
cannot turn into a record; the loader quarantines it.
"""

from typing import Any


def positive(value: Any) -> float | None:
    """A number, or None for nothing, zero or text that is not a number."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if number > 0 else None


def whole(value: Any) -> int | None:
    """A count, zero included."""
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def pesos(value: Any) -> int | None:
    number = positive(value)
    return None if number is None else int(number)


def text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    # PostgreSQL rejects NUL, which some descriptions carry.
    return value.replace("\x00", "").strip() or None


def between(value: int | None, low: int, high: int) -> int | None:
    """Portals carry codes and typos in small counts; keep what is plausible."""
    return value if value is not None and low <= value <= high else None
