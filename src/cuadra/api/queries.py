"""Reading the `api` schema. Every value goes in as a parameter."""

from typing import Any, LiteralString
from urllib.parse import urlsplit
from uuid import UUID

import psycopg

Row = dict[str, Any]
Cursor = psycopg.Cursor[Row]

# Filter name -> condition. The price filters apply to the chosen operation.
FILTERS: dict[str, LiteralString] = {
    "localidad": "localidad_code = %(localidad)s",
    "barrio": "barrio_code = %(barrio)s",
    "min_area": "area_m2 >= %(min_area)s",
    "max_area": "area_m2 <= %(max_area)s",
    "bedrooms": "bedrooms = %(bedrooms)s",
    "bathrooms": "bathrooms = %(bathrooms)s",
    "stratum": "stratum = %(stratum)s",
    "active": "is_active = %(active)s",
    "source": "source = %(source)s",
    "external_id": "external_id = %(external_id)s",
    "cursor": "listing_id > %(cursor)s",
}
PRICE: dict[str, tuple[LiteralString, LiteralString, LiteralString]] = {
    "sale": (
        "sale_price_cop IS NOT NULL",
        "sale_price_cop >= %(min_price)s",
        "sale_price_cop <= %(max_price)s",
    ),
    "rent": (
        "rent_price_cop IS NOT NULL",
        "rent_price_cop >= %(min_price)s",
        "rent_price_cop <= %(max_price)s",
    ),
}


# Host of a portal's links -> source.
PORTALS = {"fincaraiz.com.co": "fincaraiz", "metrocuadrado.com": "metrocuadrado"}


def portal_code(text: str) -> tuple[str | None, str]:
    """
    The source and portal code a pasted link names (FR-47). A portal's links end
    in its code, so the words before it may differ. A bare code names no source;
    another site's link names a source that holds nothing.
    """
    text = text.strip()
    if "/" not in text:
        return None, text.upper()
    try:
        parts = urlsplit(text if "://" in text else f"//{text}")
    except ValueError:
        return "", ""
    host = (parts.hostname or "").removeprefix("www.")
    code = parts.path.rstrip("/").rsplit("/", 1)[-1]
    return PORTALS.get(host, host), code.upper()


def _listing(row: Row) -> Row:
    del row["geom"]
    for name in ("listing_id", "property_id"):
        row[name] = None if row[name] is None else str(row[name])
    return row


def current_release(cursor: Cursor) -> Row | None:
    return cursor.execute(
        "SELECT name, built_at FROM api.release WHERE is_current"
    ).fetchone()


def listings(cursor: Cursor, filters: Row, limit: int) -> list[Row]:
    where: list[LiteralString] = [
        condition
        for name, condition in FILTERS.items()
        if filters.get(name) is not None
    ]
    operation = filters.get("operation")
    if operation:
        priced, low, high = PRICE[operation]
        where.append(priced)
        if filters.get("min_price") is not None:
            where.append(low)
        if filters.get("max_price") is not None:
            where.append(high)
    query: LiteralString = "SELECT * FROM api.listing"
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY listing_id LIMIT %(limit)s"
    rows = cursor.execute(query, {**filters, "limit": limit}).fetchall()
    return [_listing(row) for row in rows]


def listing(cursor: Cursor, listing_id: UUID) -> Row | None:
    row = cursor.execute(
        "SELECT * FROM api.listing WHERE listing_id = %s", (listing_id,)
    ).fetchone()
    if row is None:
        return None
    history = cursor.execute(
        """SELECT operation, observed_at, price_cop FROM api.price_history
            WHERE listing_id = %s ORDER BY operation, observed_at""",
        (listing_id,),
    ).fetchall()
    return {**_listing(row), "price_history": history}


FIGURES: LiteralString = """
SELECT s.*, COALESCE(z.name, CASE WHEN s.level = 'city' THEN 'Bogotá' END) AS name
  FROM api.zone_stat s LEFT JOIN api.zone z USING (level, code)
"""


def market(
    cursor: Cursor,
    release: str | None,
    level: str,
    code: str | None,
    operation: str | None,
    stratum: int | None,
) -> list[Row]:
    """Figures of one release, or of every release when `release` is None."""
    where: list[LiteralString] = ["s.level = %(level)s"]
    for value, condition in (
        (release, "s.release = %(release)s"),
        (code, "s.code = %(code)s"),
        (operation, "s.operation = %(operation)s"),
        (stratum, "s.stratum = %(stratum)s"),
    ):
        if value is not None:
            where.append(condition)
    query = FIGURES + " WHERE " + " AND ".join(where)
    query += " ORDER BY s.code, s.operation, s.stratum, s.release"
    values = {
        "release": release,
        "level": level,
        "code": code,
        "operation": operation,
        "stratum": stratum,
    }
    return cursor.execute(query, values).fetchall()


def zones(cursor: Cursor, release: str, level: str) -> list[Row]:
    return cursor.execute(
        """
        SELECT z.code, z.name, ST_AsGeoJSON(z.geom, 5)::json AS geometry,
               s.median_price_m2_cop AS sale_median_price_m2_cop,
               s.sample_size AS sale_sample_size, s.status AS sale_status,
               r.median_price_m2_cop AS rent_median_price_m2_cop,
               r.sample_size AS rent_sample_size, r.status AS rent_status
          FROM api.zone z
          JOIN api.zone_stat s ON s.release = %(release)s AND s.level = z.level
           AND s.code = z.code AND s.operation = 'sale' AND s.stratum = 0
          JOIN api.zone_stat r ON r.release = %(release)s AND r.level = z.level
           AND r.code = z.code AND r.operation = 'rent' AND r.stratum = 0
         WHERE z.level = %(level)s ORDER BY z.code
        """,
        {"release": release, "level": level},
    ).fetchall()


def releases(cursor: Cursor) -> list[Row]:
    return cursor.execute("SELECT * FROM api.release ORDER BY built_at DESC").fetchall()
