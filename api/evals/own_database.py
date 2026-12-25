"""A database of its own for evals, demos and tests, on the same Postgres server.

A starting API pauses every run it finds, because after a restart nothing can be running. So two programs
must never share a database.
"""

from contextlib import suppress
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql
from pydantic import SecretStr

from rewindroom.config import Settings


def create_if_missing(url: str) -> None:
    parts = urlsplit(url)
    name = parts.path.removeprefix("/")
    with psycopg.connect(urlunsplit(parts._replace(path="/postgres")), autocommit=True, connect_timeout=3) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            with suppress(psycopg.errors.DuplicateDatabase, psycopg.errors.UniqueViolation):  # somebody was faster
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def with_own_database(settings: Settings, suffix: str) -> Settings:
    parts = urlsplit(settings.database_url.get_secret_value())
    url = urlunsplit(parts._replace(path=f"{parts.path}_{suffix}"))
    create_if_missing(url)
    return settings.model_copy(update={"database_url": SecretStr(url)})
