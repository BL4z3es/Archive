"""Shared test fixtures.

Integration tests (`tests/integration`, `tests/contract`) run against the real
dev cluster (RULES R12). When it is unreachable they are skipped with a clear
message, unless `ARCHIVE_REQUIRE_DB=1` (CI), where they fail.

Every test session gets its own database prefix, `archive_t_<8 hex>`, and drops
every database starting with it at teardown, so parallel workers on the shared
dev cluster never collide. The 8 hex are 4 hex of the UTC day number (days
since 1970-01-01) and 4 random hex: `scripts/drop_test_dbs.py` reads the age of
a leaked database from its name, with no privileges beyond the dev role.
"""

from __future__ import annotations

import os
import secrets
import time
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from archive.config import Settings

DB_TEST_DIRS = ("integration", "contract")
_db_state: dict[str, str | None] = {}


def make_test_prefix(now: float | None = None) -> str:
    day = int((time.time() if now is None else now) // 86400)
    return f"archive_t_{day & 0xFFFF:04x}{secrets.token_hex(2)}"


def _require_db() -> bool:
    return os.environ.get("ARCHIVE_REQUIRE_DB", "").strip().lower() in ("1", "true", "yes")


def base_settings() -> Settings:
    return Settings()


def _db_error() -> str | None:
    """None if the dev cluster answers, else the reason (checked once per session)."""
    if "error" not in _db_state:
        s = base_settings()
        try:
            with psycopg.connect(s.dsn("postgres"), connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            _db_state["error"] = None
        except psycopg.Error as exc:
            first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            _db_state["error"] = f"dev cluster {s.pg_host}:{s.pg_port} unreachable: {first}"
    return _db_state["error"]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        parts = Path(str(item.fspath)).parts
        if any(d in parts for d in DB_TEST_DIRS):
            item.add_marker(pytest.mark.integration)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("integration") is None:
        return
    error = _db_error()
    if error is None:
        return
    if _require_db():
        pytest.fail(f"{error} (ARCHIVE_REQUIRE_DB=1)", pytrace=False)
    pytest.skip(f"{error}; set ARCHIVE_PG_HOST/PORT or start the dev cluster")


def drop_databases(settings: Settings, prefix: str) -> list[str]:
    """Drop every database whose name starts with `prefix` (test prefixes only)."""
    if not prefix.startswith("archive_t_"):
        raise ValueError(f"refusing to drop databases for prefix {prefix!r}")
    dropped: list[str] = []
    with psycopg.connect(settings.dsn("postgres"), autocommit=True) as conn:
        rows = conn.execute(
            "SELECT datname FROM pg_database WHERE starts_with(datname, %s) ORDER BY 1",
            (prefix,),
        ).fetchall()
        for (name,) in rows:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )
            dropped.append(name)
    return dropped


@pytest.fixture(scope="session")
def db_prefix() -> Iterator[str]:
    """`archive_t_<8 hex>` for this session; its databases are dropped at teardown."""
    prefix = make_test_prefix()
    yield prefix
    if _db_error() is None:
        drop_databases(base_settings(), prefix)


@pytest.fixture(scope="session")
def test_settings(db_prefix: str) -> Settings:
    """Settings bound to this session's database prefix."""
    return base_settings().model_copy(update={"db_prefix": db_prefix})
