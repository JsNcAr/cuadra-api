"""Zones (FR-15) and nearest places (FR-16, FR-18) of every listing."""

from typing import Any

import psycopg

# Points often fall in the street, outside every block.
BLOCK_REACH_M = 40


def assign(cursor: psycopg.Cursor[Any]) -> None:
    """Recompute from the current layers and listing points."""
    cursor.execute("ANALYZE core.zone, core.poi, core.listing")
    for level, column in (("localidad", "localidad_id"), ("barrio", "barrio_id")):
        cursor.execute(
            f"""
            UPDATE core.listing l SET {column} = (
                SELECT z.id FROM core.zone z
                 WHERE z.level = %s AND ST_Intersects(z.geom, l.geom)
                 ORDER BY z.id LIMIT 1)
            """,
            (level,),
        )
    cursor.execute(
        """
        UPDATE core.listing l SET stratum_official = (
            SELECT z.stratum FROM core.zone z
             WHERE z.level = 'estrato_block' AND z.stratum IS NOT NULL
               AND ST_DWithin(z.geom_m, l.geom_m, %s)
             ORDER BY z.geom_m <-> l.geom_m, z.id LIMIT 1)
        """,
        (BLOCK_REACH_M,),
    )
    cursor.execute("DELETE FROM core.listing_poi")
    cursor.execute("""
        INSERT INTO core.listing_poi (listing_id, layer_id, poi_id, distance_m)
        SELECT l.id, layer.id, near.id, round(ST_Distance(near.geom_m, l.geom_m))
          FROM core.listing l
         CROSS JOIN core.poi_layer layer
         CROSS JOIN LATERAL (
               SELECT p.id, p.geom_m FROM core.poi p
                WHERE p.layer_id = layer.id
                ORDER BY p.geom_m <-> l.geom_m LIMIT 1) near
         WHERE l.geom IS NOT NULL
        """)
