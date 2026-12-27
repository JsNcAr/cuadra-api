"""
Zones in metres, to find the block nearest a point, and indexes on the columns
that refer to zones, places and properties. Without them, replacing a layer scans
those tables once for every row deleted.
"""

from alembic import op

REFERENCES = {
    "zone_parent_ix": "core.zone (parent_id)",
    "listing_localidad_ix": "core.listing (localidad_id)",
    "listing_poi_poi_ix": "core.listing_poi (poi_id)",
}

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""ALTER TABLE core.zone ADD COLUMN geom_m geometry(MultiPolygon, 9377)
           GENERATED ALWAYS AS (ST_Transform(geom, 9377)) STORED""")
    op.execute("CREATE INDEX zone_geom_m_gix ON core.zone USING gist (geom_m)")
    for name, target in REFERENCES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    for name in REFERENCES:
        op.execute(f"DROP INDEX IF EXISTS core.{name}")
    op.execute("ALTER TABLE core.zone DROP COLUMN geom_m")
