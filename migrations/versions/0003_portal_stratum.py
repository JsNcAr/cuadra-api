"""
The stratum shown is the portal's, and the block map's only when the portal gives
none. A point placed slightly wrong picks the neighbouring block's stratum.
"""

from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"

OLD = "COALESCE(l.stratum_official, l.stratum_reported) AS stratum"


def _view(column: str) -> str:
    """The publish.listing view of 0001 with another expression for stratum."""
    sql = Path(__file__).with_name("0001_initial.sql").read_text(encoding="utf-8")
    start = sql.index("CREATE VIEW publish.listing AS")
    view = sql[start : sql.index(";", start)]
    assert OLD in view
    return view.replace("CREATE VIEW", "CREATE OR REPLACE VIEW", 1).replace(OLD, column)


def upgrade() -> None:
    op.execute("""ALTER TABLE core.listing ADD COLUMN stratum smallint
           GENERATED ALWAYS AS (COALESCE(stratum_reported, stratum_official)) STORED""")
    op.execute(_view("l.stratum AS stratum"))


def downgrade() -> None:
    op.execute(_view(OLD))
    op.execute("ALTER TABLE core.listing DROP COLUMN stratum")
