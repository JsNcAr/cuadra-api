"""Alembic environment. The database is DATABASE_URL (see .env.example)."""

from alembic import context
from sqlalchemy import create_engine, pool

from cuadra.core.settings import database_url


def run() -> None:
    url = context.config.attributes.get("url") or database_url()
    engine = create_engine(
        url.replace("postgresql://", "postgresql+psycopg://", 1),
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


run()
