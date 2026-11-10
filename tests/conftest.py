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

import secrets
import time
import warnings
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
    return base_settings().require_db  # ARCHIVE_REQUIRE_DB from the environment or .env


def base_settings() -> Settings:
    return Settings()


AUTH_HINTS = ("password", "authentication", "role ")


def _db_error() -> str | None:
    """None if the dev cluster answers, else the reason (checked once per session).

    A cluster that answers but refuses us (bad password, missing role) is a
    misconfiguration, not an absent cluster: that fails instead of skipping.
    """
    if "error" not in _db_state:
        s = base_settings()
        try:
            with psycopg.connect(s.dsn("postgres"), connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            _db_state["error"] = None
        except psycopg.Error as exc:
            first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            if any(h in first.lower() for h in AUTH_HINTS) and "connection refused" not in first:
                pytest.exit(f"dev cluster {s.pg_host}:{s.pg_port} refused login: {first}", 1)
            _db_state["error"] = f"dev cluster {s.pg_host}:{s.pg_port} unreachable: {first}"
    return _db_state["error"]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    tests_dir = Path(config.rootpath) / "tests"
    for item in items:
        try:
            parts = Path(str(item.fspath)).resolve().relative_to(tests_dir.resolve()).parts
        except ValueError:
            continue
        if parts and parts[0] in DB_TEST_DIRS:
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
            drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            for attempt in range(5):
                try:
                    conn.execute(drop)
                    dropped.append(name)
                    break
                except psycopg.errors.InsufficientPrivilege:
                    # FORCE cannot end a backend of another role (an autovacuum worker on a
                    # shared dev cluster); it goes away within moments, so wait and retry
                    time.sleep(0.5 * (attempt + 1))
            else:
                warnings.warn(f"could not drop {name}; scripts/drop_test_dbs.py will", stacklevel=2)
    return dropped


def _prefix_taken(settings: Settings, prefix: str) -> bool:
    with psycopg.connect(settings.dsn("postgres")) as conn:
        row = conn.execute(
            "SELECT 1 FROM pg_database WHERE starts_with(datname, %s) LIMIT 1", (prefix,)
        ).fetchone()
    return row is not None


@pytest.fixture(scope="session")
def db_prefix() -> Iterator[str]:
    """`archive_t_<8 hex>` for this session; its databases are dropped at teardown."""
    prefix = make_test_prefix()
    if _db_error() is None:
        while _prefix_taken(base_settings(), prefix):  # 16 random bits a day: check, never share
            prefix = make_test_prefix()
    yield prefix
    if _db_error() is None:
        drop_databases(base_settings(), prefix)


@pytest.fixture(scope="session")
def test_settings(db_prefix: str) -> Settings:
    """Settings bound to this session's database prefix."""
    return base_settings().model_copy(update={"db_prefix": db_prefix})
