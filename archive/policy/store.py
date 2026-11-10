"""Policy reads, writes and the short in-process cache (ADR-0011).

- `await get(key)` returns the stored value, else the registry default. All rows are
  loaded in one query and kept for `Settings.policy_cache_seconds` (default 30), so a
  change made by any process takes effect here within that time, without a restart.
- Reads never raise for a database problem: an unreachable control database or a missing
  table (migration not applied yet) keeps the last loaded rows, or the defaults, and logs
  a warning. The cache holds configuration, not memory.
- `peek` is the synchronous read for code that cannot await (the scrubber, in a worker
  thread): it answers only from rows the store has already loaded, never from the database.
- Writes validate, then write the row and a history row in one transaction. The control
  database has no outbox (only tenant databases do), so the history table is the record of
  a change; its rows hold the values, while anything that is emitted later carries key names only.
- Which control database: the `settings` argument, else the one bound with `bind`, else
  `get_settings()`. The cache is per control database.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from archive.config import Settings, get_settings
from archive.policy.registry import REGISTRY, PolicyError, key_for

log = logging.getLogger("archive.policy")
DEFAULT_CACHE_SECONDS = 30.0

Ident = tuple[str, int, str]


@dataclass
class _Cache:
    rows: dict[str, Any] = field(default_factory=dict)  # only keys that have a row
    loaded_at: float = float("-inf")


@dataclass
class HistoryRow:
    id: int
    key: str
    old_value: Any
    new_value: Any
    changed_by: str
    changed_at: datetime
    reason: str


@dataclass
class PolicyEntry:
    key: str
    value: Any
    default: Any
    is_default: bool
    kind: str
    description: str


_caches: dict[Ident, _Cache] = {}
_bound: Settings | None = None


def bind(settings: Settings | None) -> None:
    """Make `settings` the ambient control database for reads that pass none."""
    global _bound
    _bound = settings


def _ambient() -> Settings | None:
    if _bound is not None:
        return _bound
    try:
        return get_settings()
    except Exception:  # settings refused to load (not in production shape): defaults only
        return None


def _ident(settings: Settings) -> Ident:
    return (settings.pg_host, settings.pg_port, settings.control_db)


def clear_cache() -> None:
    """Forget every loaded row, so the next read goes to the database (tests, `set`)."""
    _caches.clear()


def _ttl(settings: Settings) -> float:
    """`Settings.policy_cache_seconds` when config.py has it, else ARCHIVE_POLICY_CACHE_SECONDS."""
    configured = getattr(settings, "policy_cache_seconds", None)
    if configured is None:
        try:
            configured = float(os.environ["ARCHIVE_POLICY_CACHE_SECONDS"])
        except (KeyError, ValueError):
            configured = DEFAULT_CACHE_SECONDS
    return float(configured)


async def _connect(settings: Settings) -> AsyncConnection:
    return await AsyncConnection.connect(settings.dsn(settings.control_db), autocommit=True)


async def _refresh(settings: Settings) -> _Cache:
    ident = _ident(settings)
    cache = _caches.setdefault(ident, _Cache())
    try:
        async with await _connect(settings) as conn:
            cur = await conn.execute("SELECT key, value FROM policy")
            rows = {}
            for k, v in await cur.fetchall():
                if k not in REGISTRY:
                    continue
                try:
                    rows[k] = REGISTRY[k].validate(v)
                except PolicyError:  # a direct SQL edit with the wrong type: keep the default
                    log.warning("policy row %s has an invalid value; using the default", k)
        cache.rows = rows
    except (psycopg.Error, OSError) as exc:
        log.warning("policy store unreadable (%s); using the last loaded values or defaults",
                    type(exc).__name__)  # fmt: skip
    cache.loaded_at = time.monotonic()  # a failed load is not retried before the TTL either
    return cache


async def get(key: str, *, settings: Settings | None = None) -> Any:
    """The current value of `key` (PolicyError for an unknown key)."""
    spec = key_for(key)
    settings = settings or _ambient()
    if settings is None:
        return spec.default
    cache = _caches.get(_ident(settings))
    if cache is None or time.monotonic() - cache.loaded_at >= _ttl(settings):
        cache = await _refresh(settings)
    return cache.rows.get(key, spec.default)


def peek(key: str, fallback: Any = None) -> Any:
    """The value last loaded for `key` from a stored row; `fallback` when it has none."""
    key_for(key)
    settings = _bound or _try_settings()
    cache = _caches.get(_ident(settings)) if settings else None
    if cache is None:
        return fallback
    return cache.rows.get(key, fallback)


def _try_settings() -> Settings | None:
    try:
        return get_settings()
    except Exception:
        return None


async def list_all(*, settings: Settings | None = None) -> list[PolicyEntry]:
    """Every known key with its current value (fresh from the database, not the cache)."""
    settings = settings or _ambient()
    assert settings is not None
    async with await _connect(settings) as conn:
        cur = await conn.execute("SELECT key, value FROM policy")
        rows = dict(await cur.fetchall())
    return [
        PolicyEntry(
            k.name,
            rows.get(k.name, k.default),
            k.default,
            k.name not in rows,
            k.kind,
            k.description,
        )  # fmt: skip
        for k in REGISTRY.values()
    ]


async def set_value(
    key: str, value: Any, *, changed_by: str, reason: str, settings: Settings | None = None
) -> tuple[Any, Any, bool]:
    """Validate and store `value`; returns (old, new, changed).

    One transaction writes the row and the history row. Setting the value a key
    already has writes nothing. This process's cache is dropped; others see the
    change within their TTL.
    """
    spec = key_for(key)
    new = spec.validate(value)
    if not reason.strip():
        raise PolicyError("a reason is required for every policy change")
    if not changed_by.strip():
        raise PolicyError("changed_by is required")
    settings = settings or _ambient()
    assert settings is not None
    async with await _connect(settings) as conn, conn.transaction():
        cur = await conn.execute("SELECT value FROM policy WHERE key = %s FOR UPDATE", (key,))
        row = await cur.fetchone()
        old = row[0] if row else spec.default
        if row is not None and old == new:  # pinning a default (no row yet) is a decision
            return old, new, False
        await conn.execute(
            "INSERT INTO policy (key, value, updated_by) VALUES (%s, %s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now(), "
            "updated_by = EXCLUDED.updated_by",
            (key, Jsonb(new), changed_by),
        )
        await conn.execute(
            "INSERT INTO policy_history (key, old_value, new_value, changed_by, reason) "
            "VALUES (%s, %s, %s, %s, %s)",
            (key, Jsonb(old), Jsonb(new), changed_by, reason.strip()),
        )
    _caches.pop(_ident(settings), None)
    return old, new, True


async def history(
    key: str | None = None, *, limit: int = 50, settings: Settings | None = None
) -> list[HistoryRow]:
    """Newest first; `key` narrows to one key (PolicyError if unknown)."""
    if key is not None:
        key_for(key)
    settings = settings or _ambient()
    assert settings is not None
    async with await _connect(settings) as conn:
        cur = await conn.execute(
            "SELECT id, key, old_value, new_value, changed_by, changed_at, reason "
            "FROM policy_history WHERE (%s::text IS NULL OR key = %s) ORDER BY id DESC LIMIT %s",
            (key, key, limit),
        )
        return [HistoryRow(*r) for r in await cur.fetchall()]
