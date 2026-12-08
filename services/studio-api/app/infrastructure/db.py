"""Postgres connection pool + migrations."""
from __future__ import annotations

import logging
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from .. import config

log = logging.getLogger("studio.db")
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"

_pool: AsyncConnectionPool | None = None


def pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("database not initialised")
    return _pool


async def init() -> None:
    global _pool
    _pool = AsyncConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=False,
                                kwargs={"row_factory": dict_row, "autocommit": True})
    await _pool.open(wait=True, timeout=60)
    await migrate()


async def close() -> None:
    if _pool:
        await _pool.close()


async def migrate() -> None:
    async with pool().connection() as conn:
        await conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, "
                           "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        done = {r["name"] for r in await (await conn.execute("SELECT name FROM schema_migrations")).fetchall()}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                continue
            async with conn.transaction():
                await conn.execute(f.read_text())
                await conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
            log.info("applied migration %s", f.name)


def jsonb(v) -> Jsonb:
    return Jsonb(v)
