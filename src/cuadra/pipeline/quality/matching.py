"""
Property matching (FR-14): listings that are the same home.

Precision matters more than recall, so the rule is strict, and every pair in a
group has to satisfy it. New and off-plan homes are never matched: a project
sells many identical units. For the same reason two adverts on one portal are
matched only when one reposts the other.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import psycopg

# Two used homes at most 60 m apart, with the same rooms and stratum, areas
# within 1 m2 and asking prices within 3%.
CANDIDATES = """
SELECT a.id, b.id
  FROM core.listing a
  JOIN core.listing b
    ON b.id > a.id AND ST_DWithin(a.geom_m, b.geom_m, 60)
   AND abs(a.area_m2 - b.area_m2) <= 1
   AND a.bedrooms = b.bedrooms AND a.bathrooms = b.bathrooms
   AND COALESCE(a.stratum_official, a.stratum_reported)
     = COALESCE(b.stratum_official, b.stratum_reported)
 WHERE a.dataset = 'live' AND b.dataset = 'live'
   AND a.property_type_id = b.property_type_id
   AND a.project_code IS NULL AND b.project_code IS NULL
   AND COALESCE(a.build_status, 'used') = 'used'
   AND COALESCE(b.build_status, 'used') = 'used'
   AND COALESCE(upper(a.age_years), 99) > 1
   AND COALESCE(upper(b.age_years), 99) > 1
   -- on one portal: the same prices, and the same floor or the same text
   AND (a.source_id <> b.source_id OR (
        (a.floor = b.floor OR EXISTS (
            SELECT 1 FROM private.listing_detail x
              JOIN private.listing_detail y ON y.description = x.description
             WHERE x.listing_id = a.id AND y.listing_id = b.id))
        AND NOT EXISTS (
            SELECT 1 FROM core.listing_offer x JOIN core.listing_offer y
              ON y.listing_id = b.id AND y.operation = x.operation
             WHERE x.listing_id = a.id AND x.price_cop IS DISTINCT FROM y.price_cop)))
   AND (a.floor = b.floor OR a.floor IS NULL OR b.floor IS NULL)
   AND (a.parking_spaces = b.parking_spaces
        OR a.parking_spaces IS NULL OR b.parking_spaces IS NULL)
   AND (abs(a.admin_fee_cop - b.admin_fee_cop) <= 0.05 * a.admin_fee_cop
        OR a.admin_fee_cop IS NULL OR b.admin_fee_cop IS NULL)
   -- at least one shared operation, and every shared one agrees on price
   AND (SELECT bool_and(abs(x.price_cop - y.price_cop) <= 0.03 * x.price_cop)
          FROM core.listing_offer x JOIN core.listing_offer y
            ON y.listing_id = b.id AND y.operation = x.operation
         WHERE x.listing_id = a.id)
 ORDER BY a.id, b.id
"""


def group(pairs: Iterable[tuple[int, int]]) -> list[list[int]]:
    """
    Join pairs into groups in which every two members are a pair, so a chain of
    near matches cannot link two homes that differ.
    """
    allowed: dict[int, set[int]] = defaultdict(set)
    ordered = sorted((min(a, b), max(a, b)) for a, b in pairs)
    for a, b in ordered:
        allowed[a].add(b)
        allowed[b].add(a)
    member_of: dict[int, list[int]] = {}
    for a, b in ordered:
        left = member_of.get(a, [a])
        right = member_of.get(b, [b])
        if left is right or not all(set(right) <= allowed[one] for one in left):
            continue
        joined = left + right
        for one in joined:
            member_of[one] = joined
    unique = {id(members): sorted(members) for members in member_of.values()}
    return sorted(unique.values())


def match(cursor: psycopg.Cursor[Any]) -> int:
    """Replace every property. Returns how many group two or more listings."""
    pairs = cursor.execute(CANDIDATES).fetchall()
    groups = group((a, b) for a, b in pairs)
    cursor.execute("UPDATE core.listing SET property_id = NULL")
    cursor.execute("DELETE FROM core.property")
    public = dict(
        cursor.execute(
            "SELECT id, public_id FROM core.listing WHERE id = ANY(%s)",
            ([one for members in groups for one in members],),
        ).fetchall()
    )
    for members in groups:
        # The same members give the same id in every rebuild.
        lowest = min(str(public[one]) for one in members)
        row = cursor.execute(
            "INSERT INTO core.property (public_id) VALUES (%s) RETURNING id",
            (uuid.uuid5(uuid.NAMESPACE_URL, f"cuadra:property/{lowest}"),),
        ).fetchone()
        assert row is not None
        cursor.execute(
            "UPDATE core.listing SET property_id = %s WHERE id = ANY(%s)",
            (row[0], members),
        )
    return len(groups)
