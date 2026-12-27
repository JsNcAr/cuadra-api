"""A throwaway database per test that asks for one."""

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv
from psycopg import sql

from cuadra.pipeline.cli import upgrade

load_dotenv(find_dotenv(usecwd=True))


@pytest.fixture
def database() -> Iterator[str]:
    """The URL of an empty, migrated database."""
    server = os.getenv("CUADRA_TEST_DATABASE_URL")
    if not server:
        pytest.skip("CUADRA_TEST_DATABASE_URL is not set")
    name = f"cuadra_test_{uuid.uuid4().hex[:12]}"
    url = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    with psycopg.connect(server, autocommit=True) as admin:
        create = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
        admin.execute(create)
        try:
            upgrade(url)
            yield url
        finally:
            drop = sql.SQL("DROP DATABASE {} WITH (FORCE)")
            admin.execute(drop.format(sql.Identifier(name)))
