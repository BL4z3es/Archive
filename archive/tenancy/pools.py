"""Bounded tenant connection pools (H-4, H-12).

One psycopg pool per tenant database, but the *total* number of connections the
tenant pools may hold is capped, and a TenantArchive never holds a closed pool.

- `TenantPool` is the thin proxy the router hands out (it is `TenantArchive.pool`).
  Each `.connection()` call resolves the live pool through the manager, re-opening
  it if it was evicted, and pins it (a use count) until the connection is
  returned, so a pool is never closed under a checked-out or waiting connection.
- Budget: every open pool reserves its `max_size` slots of the global cap, so the
  connections of all tenant pools together never exceed the cap (a pool cannot
  grow past its own max_size). Opening a pool when the budget is full closes the
  least recently used *idle* pool first; if every pool is in use the caller waits,
  bounded by the wait timeout, and then gets `PoolExhausted` (503) instead of
  exceeding the cap.
- Idle connections close after `max_idle` (psycopg), and a reaper task closes and
  drops pools unused for the idle timeout.

Tunables are module constants, overridable with `getattr(settings, NAME, DEFAULT)`:
`tenant_pool_cap`, `tenant_pool_max_size`, `tenant_pool_idle_seconds`,
`tenant_pool_wait_seconds`. The pre-existing `pool_cache` setting still caps how
many pools are open at once.

Limits of the design: a caller that holds a connection from tenant A while asking
for tenant B when every slot is busy waits for the timeout (never deadlocks
forever); the worker and the API are separate processes, each with its own cap.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import os
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from archive.config import Settings
from archive.errors import ArchiveError, TenantUnavailable

log = logging.getLogger("archive.tenancy.pools")

DEFAULT_TENANT_POOL_CAP = 30  # connections across all tenant pools of one process
DEFAULT_TENANT_POOL_MAX_SIZE = 4  # connections per tenant pool
DEFAULT_TENANT_POOL_IDLE_SECONDS = 30.0  # idle connection / idle pool timeout
DEFAULT_TENANT_POOL_WAIT_SECONDS = 30.0  # how long to wait for budget before PoolExhausted


class PoolExhausted(ArchiveError):
    """Every slot of the global tenant-connection cap is in use and none freed in time."""

    http_status = 503
    code = "tenant_pool_exhausted"


async def _configure(conn: AsyncConnection) -> None:
    try:
        from pgvector.psycopg import register_vector_async
    except ImportError:  # pragma: no cover - pgvector is a runtime dependency
        return
    await register_vector_async(conn)


class _Entry:
    """One tenant database: its DSN, its pool while open, and how many uses pin it."""

    def __init__(self, db_name: str, dsn: str) -> None:
        self.db_name = db_name
        self.dsn = dsn
        self.pool: AsyncConnectionPool | None = None
        self.active = 0
        self.last_used = time.monotonic()
        self.dropped = False


class TenantPool:
    """What `TenantArchive.pool` is: same `.connection()` as a psycopg pool, never closed."""

    def __init__(self, manager: PoolManager, entry: _Entry) -> None:
        self._manager = manager
        self._entry = entry

    @contextlib.asynccontextmanager
    async def connection(
        self,
        timeout: float | None = None,  # noqa: ASYNC109 - same signature as psycopg's pool
    ) -> AsyncIterator[AsyncConnection]:
        entry = self._entry
        pool = await self._manager.acquire(entry)
        try:
            async with pool.connection(timeout) as conn:
                yield conn
        finally:
            self._manager.release(entry)

    @property
    def closed(self) -> bool:
        """True while the underlying pool is not open (evicted or idle-closed)."""
        pool = self._entry.pool
        return pool is None or pool.closed

    @property
    def db_name(self) -> str:
        return self._entry.db_name

    def __repr__(self) -> str:
        return f"<TenantPool {self._entry.db_name} {'closed' if self.closed else 'open'}>"


DRAIN_SECONDS = 2.0  # how long a closed pool's backends get to leave pg_stat_activity

_manager_ids = itertools.count(1)


class PoolManager:
    def __init__(
        self,
        settings: Settings,
        probe: Callable[[], AsyncConnectionPool | None] | None = None,
    ) -> None:
        self.settings = settings
        # a pool for the drain check (the router's control pool); None skips the check
        self._probe = probe
        # tells this manager's backends apart from other processes' in pg_stat_activity
        self.app_name = f"archive-pool-{os.getpid()}-{next(_manager_ids)}"
        self.total_cap = max(int(getattr(settings, "tenant_pool_cap", DEFAULT_TENANT_POOL_CAP)), 1)
        self.max_size = min(
            max(int(getattr(settings, "tenant_pool_max_size", DEFAULT_TENANT_POOL_MAX_SIZE)), 1),
            self.total_cap,
        )
        self.idle_seconds = max(
            float(getattr(settings, "tenant_pool_idle_seconds", DEFAULT_TENANT_POOL_IDLE_SECONDS)),
            0.05,
        )
        self.wait_seconds = float(
            getattr(settings, "tenant_pool_wait_seconds", DEFAULT_TENANT_POOL_WAIT_SECONDS)
        )
        # each open pool reserves max_size slots, so this bounds pools, hence connections
        self.max_open = max(min(self.total_cap // self.max_size, max(settings.pool_cache, 1)), 1)
        self._entries: dict[str, _Entry] = {}
        self._open: OrderedDict[str, _Entry] = OrderedDict()  # LRU first
        self._lock = asyncio.Lock()
        self._changed = asyncio.Event()  # replaced on every release/close: wakes waiters
        self._reaper: asyncio.Task[None] | None = None
        self._closed = False

    # ---------------------------------------------------------- handles ---

    def handle(self, db_name: str, dsn: str) -> TenantPool:
        entry = self._entries.get(db_name)
        if entry is None:
            entry = self._entries[db_name] = _Entry(db_name, dsn)
        return TenantPool(self, entry)

    def cached(self) -> list[str]:
        return list(self._open)

    # ------------------------------------------------------ acquire/release ---

    def _notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    async def acquire(self, entry: _Entry, *, pin: bool = True) -> AsyncConnectionPool:
        """The entry's live pool, pinned (use count + 1) when `pin`; opens it within the cap."""
        deadline = time.monotonic() + self.wait_seconds
        while True:
            pool = self._fast(entry, pin)
            if pool is not None:
                return pool
            async with self._lock:
                pool = self._fast(entry, pin) or await self._open_locked(entry, pin)
                if pool is not None:
                    return pool
                changed = self._changed
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PoolExhausted(
                    f"all {self.total_cap} tenant connection slots stayed in use for "
                    f"{self.wait_seconds:g}s"
                )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(changed.wait(), remaining)

    def _fast(self, entry: _Entry, pin: bool) -> AsyncConnectionPool | None:
        # no await between the check and the pin, so eviction cannot interleave
        if self._closed:
            raise ArchiveError("TenantRouter is closed")
        if entry.dropped:
            raise TenantUnavailable("tenant database was deleted")
        pool = entry.pool
        if pool is None or pool.closed:
            return None
        self._touch(entry)
        if pin:
            entry.active += 1
        return pool

    def release(self, entry: _Entry) -> None:
        entry.active -= 1
        self._touch(entry)
        self._notify()

    def _touch(self, entry: _Entry) -> None:
        entry.last_used = time.monotonic()
        if entry.db_name in self._open:
            self._open.move_to_end(entry.db_name)

    async def _open_locked(self, entry: _Entry, pin: bool) -> AsyncConnectionPool | None:
        while len(self._open) >= self.max_open:
            victim = next((e for e in self._open.values() if e.active == 0), None)
            if victim is None:
                return None  # everything is in use: the caller waits
            await self._close_entry(victim)
        pool = AsyncConnectionPool(
            entry.dsn,
            min_size=0,
            max_size=self.max_size,
            max_idle=self.idle_seconds,
            kwargs={"autocommit": True, "application_name": self.app_name},
            configure=_configure,
            open=False,
        )
        await pool.open()
        entry.pool = pool
        self._open[entry.db_name] = entry
        self._touch(entry)
        if pin:
            entry.active += 1
        self._ensure_reaper()
        return pool

    async def _close_entry(self, entry: _Entry) -> None:
        pool, entry.pool = entry.pool, None
        self._open.pop(entry.db_name, None)
        if pool is not None:
            await pool.close(timeout=5)
            await self._drain(entry.db_name)
        self._notify()

    async def _drain(self, db_name: str) -> None:
        """Wait until the server has really dropped the closed pool's backends.

        `pool.close()` returns when the client side is closed; the server backend
        (or one still being connected when the pool closed) can outlive it for a
        moment, and opening the next pool right then would overshoot the cap.
        """
        control = self._probe() if self._probe else None
        if control is None:
            return
        deadline = time.monotonic() + DRAIN_SECONDS
        try:
            while True:
                async with control.connection() as conn:
                    cur = await conn.execute(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE datname = %s AND application_name = %s",
                        (db_name, self.app_name),
                    )
                    row = await cur.fetchone()
                if not row or row[0] == 0 or time.monotonic() >= deadline:
                    return
                await asyncio.sleep(0.01)
        except Exception as exc:  # the check is best effort; never fail a close over it
            log.warning("pool drain check: %s", type(exc).__name__)

    # ------------------------------------------------------------ release ---

    async def release_idle(self, db_name: str) -> bool:
        """Close the tenant's pool now if nothing uses it (worker sweep). True if closed."""
        async with self._lock:
            entry = self._open.get(db_name)
            if entry is None or entry.active > 0:
                return False
            await self._close_entry(entry)
            return True

    async def drop(self, db_name: str) -> None:
        """The database is going away: close its pool whatever uses it, refuse reopening."""
        async with self._lock:
            entry = self._entries.pop(db_name, None)
            if entry is None:
                return
            entry.dropped = True
            await self._close_entry(entry)

    # --------------------------------------------------------------- reaper ---

    def _ensure_reaper(self) -> None:
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.get_running_loop().create_task(self._reap_forever())

    async def _reap_forever(self) -> None:
        interval = min(max(self.idle_seconds / 4, 0.05), 5.0)
        while not self._closed:
            await asyncio.sleep(interval)
            try:
                await self.reap()
            except Exception as exc:  # never let the reaper die
                log.warning("pool reaper: %s", type(exc).__name__)

    async def reap(self) -> int:
        """Close and drop pools idle for the idle timeout. Returns how many."""
        n = 0
        async with self._lock:
            now = time.monotonic()
            for entry in list(self._open.values()):
                if entry.active == 0 and now - entry.last_used >= self.idle_seconds:
                    await self._close_entry(entry)
                    n += 1
        return n

    async def close(self) -> None:
        self._closed = True
        reaper, self._reaper = self._reaper, None
        if reaper is not None:
            reaper.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await reaper
        async with self._lock:
            for entry in list(self._open.values()):
                await self._close_entry(entry)
        self._notify()


__all__ = ["PoolExhausted", "PoolManager", "TenantPool"]
