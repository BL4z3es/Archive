"""Integration fixtures: fresh migrated databases on the dev cluster.

Every database is named under the session's `db_prefix`, so the session
teardown in tests/conftest.py drops anything a test leaves behind.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator

import psycopg
import pytest
from psycopg import AsyncConnection, sql

from archive.config import Settings
from archive.store import migrate


async def create_database(settings: Settings, name: str) -> None:
    async with await AsyncConnection.connect(settings.dsn("postgres"), autocommit=True) as conn:
        await conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


async def drop_database(settings: Settings, name: str) -> None:
    """Drop `name`; on a shared dev cluster FORCE cannot end another role's backend
    (an autovacuum worker), so retry briefly and leave it to the session teardown."""
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    async with await AsyncConnection.connect(settings.dsn("postgres"), autocommit=True) as conn:
        for attempt in range(5):
            try:
                await conn.execute(drop)
                return
            except psycopg.errors.InsufficientPrivilege:
                await asyncio.sleep(0.5 * (attempt + 1))


@pytest.fixture
async def fresh_db(test_settings: Settings) -> AsyncIterator[str]:
    """An empty database (extensions from template1, no migrations)."""
    name = f"{test_settings.db_prefix}_x_{secrets.token_hex(4)}"
    await create_database(test_settings, name)
    yield name
    await drop_database(test_settings, name)


@pytest.fixture
async def tenant_conn(test_settings: Settings, fresh_db: str) -> AsyncIterator[AsyncConnection]:
    """Autocommit connection to a database with every tenant migration applied."""
    conn = await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True)
    try:
        await migrate.apply(conn, "tenant")
        yield conn
    finally:
        await conn.close()


def sync_connect(settings: Settings, dbname: str) -> psycopg.Connection:
    return psycopg.connect(settings.dsn(dbname), autocommit=True)
