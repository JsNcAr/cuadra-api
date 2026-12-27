"""A throwaway database per test that asks for one."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv
from psycopg import sql

from cuadra.pipeline.cli import upgrade

load_dotenv(find_dotenv(usecwd=True))


@contextmanager
def _database() -> Iterator[str]:
    """The URL of a new, empty database, dropped afterwards."""
    server = os.getenv("CUADRA_TEST_DATABASE_URL")
    if not server:
        pytest.skip("CUADRA_TEST_DATABASE_URL is not set")
    name = f"cuadra_test_{uuid.uuid4().hex[:12]}"
    url = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    with psycopg.connect(server, autocommit=True) as admin:
        create = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
        admin.execute(create)
        try:
            yield url
        finally:
            drop = sql.SQL("DROP DATABASE {} WITH (FORCE)")
            admin.execute(drop.format(sql.Identifier(name)))


@pytest.fixture
def database() -> Iterator[str]:
    """A migrated home database."""
    with _database() as url:
        upgrade(url)
        yield url


@pytest.fixture
def server_database() -> Iterator[str]:
    """An empty database for the API."""
    with _database() as url:
        yield url
