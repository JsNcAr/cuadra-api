"""The home database."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    # The driver's own connection: it runs a script of many statements.
    connection = op.get_bind().connection.driver_connection
    assert connection is not None
    connection.execute(sql)


def downgrade() -> None:
    op.execute("DROP SCHEMA publish, private, core CASCADE")
