"""Fields our sources disagree about (docs/DATA_QUALITY.md)."""

from pathlib import Path

from alembic import op

revision = "0004"
down_revision = "0003"


def _view() -> str:
    """The view of 0001, with the stratum of 0003 and the new column last."""
    sql = Path(__file__).with_name("0001_initial.sql").read_text(encoding="utf-8")
    start = sql.index("CREATE VIEW publish.listing AS")
    view = sql[start : sql.index(";", start)]
    old = "COALESCE(l.stratum_official, l.stratum_reported) AS stratum"
    end = "\n  FROM core.listing l\n"
    assert old in view and view.count(end) == 1
    return (
        view.replace("CREATE VIEW", "CREATE OR REPLACE VIEW", 1)
        .replace(old, "l.stratum AS stratum")
        .replace(end, ",\n       l.data_conflicts" + end)
    )


def upgrade() -> None:
    op.execute(
        "ALTER TABLE core.listing"
        " ADD COLUMN data_conflicts text[] NOT NULL DEFAULT '{}'"
    )
    op.execute(_view())


def downgrade() -> None:
    # A view cannot lose a column in place.
    raise NotImplementedError("rebuild the database from the raw archive")
