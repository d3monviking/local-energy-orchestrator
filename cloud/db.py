"""cloud/db.py — the API's Postgres connection pool, shared by every router."""

from __future__ import annotations

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg


def database_url() -> str:
    """Where the database is. `DATABASE_URL` (a hosted database such as
    Neon gives one URL, with `?sslmode=require`) wins; otherwise the
    POSTGRES_* variables, as in docker-compose."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    return (f"postgresql://{os.environ.get('POSTGRES_USER', 'leo')}:"
            f"{os.environ.get('POSTGRES_PASSWORD', 'leo')}@"
            f"{os.environ.get('POSTGRES_HOST', 'localhost')}:"
            f"{os.environ.get('POSTGRES_PORT', '5432')}/"
            f"{os.environ.get('POSTGRES_DB', 'leo')}")


def _asyncpg_dsn(url: str) -> str:
    """asyncpg passes query parameters it doesn't know to the server as
    settings, and Postgres refuses `channel_binding` (which Neon's URLs
    carry; libpq understands it). Drop it; SSL is still required by
    `sslmode`."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
    return urlunsplit(parts._replace(query=urlencode(query)))


def sync_connect():
    """A psycopg2 connection to the same database (jobs, scripts, and the
    API's few sync helpers)."""
    import psycopg2
    return psycopg2.connect(database_url())


DB_DSN = _asyncpg_dsn(database_url())

_pool: asyncpg.Pool | None = None


async def open_pool() -> None:
    global _pool
    # No prepared-statement cache: the hosted database sits behind a connection pooler,
    # and deploy/push_db.sh recreates every table, which leaves cached plans invalid.
    _pool = await asyncpg.create_pool(DB_DSN, min_size=1, max_size=5, statement_cache_size=0)


async def close_pool() -> None:
    if _pool is not None:
        await _pool.close()


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("database pool not open (the app's lifespan hasn't started)")
    return _pool
