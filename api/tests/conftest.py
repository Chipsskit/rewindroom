"""Shared test parts. The database tests need Postgres: `make db`, or set REWINDROOM_TEST_DATABASE_URL.

Without a database they are skipped on your machine, and fail in CI. They empty the test database.
"""

import os
from collections.abc import AsyncIterator, Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from rewindroom.app import create_app
from rewindroom.auth import Auth
from rewindroom.config import Settings
from rewindroom.db import Pool, migrate, open_pool
from tests.models import BrokenModel
from tests.room import Room

TEST_DATABASE = os.environ.get(
    "REWINDROOM_TEST_DATABASE_URL", "postgresql://rewindroom:rewindroom@localhost:5433/rewindroom_test"
)


def _create_if_missing(url: str) -> None:
    parts = urlsplit(url)
    name = parts.path.removeprefix("/")
    with psycopg.connect(urlunsplit(parts._replace(path="/postgres")), autocommit=True, connect_timeout=3) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(name)))


@pytest.fixture(scope="session")
def database() -> str:
    if not urlsplit(TEST_DATABASE).path.endswith("_test"):
        pytest.exit("These tests empty their database, so its name has to end in _test.")
    try:
        _create_if_missing(TEST_DATABASE)
    except psycopg.OperationalError as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"No test database: {error}")
    return TEST_DATABASE


@pytest.fixture
def settings(database: str) -> Settings:
    settings = Settings(_env_file=None, database_url=SecretStr(database))  # type: ignore[call-arg]
    with psycopg.connect(database) as conn:
        if conn.execute("SELECT to_regclass('runs')").fetchone() != (None,):
            conn.execute("TRUNCATE runs CASCADE")
    return settings


@pytest.fixture
async def pool(settings: Settings) -> AsyncIterator[Pool]:
    async with open_pool(settings.database_url.get_secret_value()) as pool:
        await migrate(pool, settings.migrations_dir)
        await Auth(pool, "x" * 32).add_demo_users()
        yield pool


@pytest.fixture
async def room(pool: Pool) -> Room:
    return await Room.open(pool)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings, model=BrokenModel())) as client:
        yield client
