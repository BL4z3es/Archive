"""TenantRouter: the only component that maps a person to a database (RULES R4, ADR-0002).

- Database names: `<prefix>_control`, and `<prefix>_p_<first 16 hex of sha256(person_id)>`.
- Provisioning is race-safe across processes: a session advisory lock on the
  control database, keyed by the database name, serialises everyone who
  provisions the same person; the steps are idempotent, so a crash halfway
  (status left at `provisioning`) is finished by the next caller.
- Pools are per tenant, autocommit, lazily created, LRU-evicted at
  `settings.pool_cache`. An evicted pool is closed (a connection already checked
  out keeps working; new checkouts raise PoolClosed): hold a TenantArchive for
  one request or one job, then ask `for_person` again.
- A `deleted` tenant stays unavailable: the same person_id is not silently
  re-provisioned after the person was deleted (manager decision, BOARD).
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from psycopg import AsyncConnection, sql
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool

from archive.config import Settings
from archive.errors import ArchiveError, TenantNotFound, TenantUnavailable
from archive.store import migrate

ADVISORY_NAMESPACE = 0x5445  # "TE": provisioning locks


@dataclass
class Tenant:
    person_id: str
    db_name: str
    status: str
    schema_version: int
    active_embedder: str | None


class TenantUpgradeError(ArchiveError):
    code = "tenant_upgrade_failed"

    def __init__(self, failures: dict[str, str], applied: dict[str, list[int]]) -> None:
        names = ", ".join(sorted(failures))
        super().__init__(f"tenant migrations failed for: {names}")
        self.failures = failures
        self.applied = applied


TENANT_COLS = "person_id, db_name, status, schema_version, active_embedder"


async def _configure(conn: AsyncConnection) -> None:
    try:
        from pgvector.psycopg import register_vector_async
    except ImportError:  # pragma: no cover - pgvector is a runtime dependency
        return
    await register_vector_async(conn)


def _lock_key(db_name: str) -> int:
    return int.from_bytes(hashlib.sha256(db_name.encode()).digest()[:4], "big", signed=True)


class TenantRouter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._control: AsyncConnectionPool | None = None
        self._pools: OrderedDict[str, AsyncConnectionPool] = OrderedDict()
        self._pools_lock = asyncio.Lock()
        self._local_locks: dict[str, asyncio.Lock] = {}

    # ------------------------------------------------------------ names ---

    def db_name_for(self, person_id: str) -> str:
        digest = hashlib.sha256(person_id.encode("utf-8")).hexdigest()[:16]
        return f"{self.settings.db_prefix}_p_{digest}"

    @property
    def control_db(self) -> str:
        return self.settings.control_db

    # -------------------------------------------------------- lifecycle ---

    async def open(self, *, migrate_control: bool = True) -> None:
        """Create the control database if missing (dev/test), migrate it, open its pool."""
        if self._control is not None:
            return
        await self._create_database_if_missing(self.control_db)
        pool = AsyncConnectionPool(
            self.settings.dsn(self.control_db),
            min_size=1,
            max_size=max(self.settings.pool_max, 4),
            kwargs={"autocommit": True},
            open=False,
        )
        await pool.open(wait=True)
        if migrate_control:
            async with pool.connection() as conn:
                await migrate.apply(conn, "control")
        self._control = pool

    async def close(self) -> None:
        async with self._pools_lock:
            pools = list(self._pools.values())
            self._pools.clear()
        for pool in pools:
            await pool.close()
        if self._control is not None:
            await self._control.close()
            self._control = None

    @property
    def control(self) -> AsyncConnectionPool:
        if self._control is None:
            raise ArchiveError("TenantRouter is not open")
        return self._control

    # ---------------------------------------------------------- tenants ---

    async def tenant(self, person_id: str) -> Tenant | None:
        async with self.control.connection() as conn:
            cur = conn.cursor(row_factory=class_row(Tenant))
            await cur.execute(
                f"SELECT {TENANT_COLS} FROM tenants WHERE person_id = %s", (person_id,)
            )
            return await cur.fetchone()

    async def tenants(self, status: str | None = "active") -> list[Tenant]:
        async with self.control.connection() as conn:
            cur = conn.cursor(row_factory=class_row(Tenant))
            if status is None:
                await cur.execute(f"SELECT {TENANT_COLS} FROM tenants ORDER BY person_id")
            else:
                await cur.execute(
                    f"SELECT {TENANT_COLS} FROM tenants WHERE status = %s ORDER BY person_id",
                    (status,),
                )
            return await cur.fetchall()

    async def provision(self, person_id: str) -> Tenant:
        """Return the person's active tenant, creating and migrating its database if needed."""
        existing = await self.tenant(person_id)
        if existing and existing.status == "active":
            return existing
        local = self._local_locks.setdefault(person_id, asyncio.Lock())
        async with local, self.control.connection() as conn, conn.transaction():
            key = _lock_key(self.db_name_for(person_id))
            # transaction-scoped: released on commit, rollback or a dropped connection
            await conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (ADVISORY_NAMESPACE, key))
            return await self._provision_locked(conn, person_id)

    async def _provision_locked(self, conn: AsyncConnection, person_id: str) -> Tenant:
        cur = conn.cursor(row_factory=class_row(Tenant))
        await cur.execute(f"SELECT {TENANT_COLS} FROM tenants WHERE person_id = %s", (person_id,))
        row = await cur.fetchone()
        if row and row.status == "active":
            return row
        if row and row.status != "provisioning":
            raise TenantUnavailable(f"tenant status is {row.status}")
        if row is None:
            if not self.settings.auto_provision:
                raise TenantNotFound("person is not provisioned and auto-provision is off")
            await conn.execute(
                "INSERT INTO tenants (person_id, db_name, status) VALUES (%s, %s, 'provisioning')",
                (person_id, self.db_name_for(person_id)),
            )
        db_name = self.db_name_for(person_id)
        await self._create_database_if_missing(db_name)
        version = await self._migrate_tenant(db_name)
        await cur.execute(
            f"UPDATE tenants SET status = 'active', schema_version = %s, updated_at = now() "
            f"WHERE person_id = %s RETURNING {TENANT_COLS}",
            (version, person_id),
        )
        tenant = await cur.fetchone()
        assert tenant is not None
        return tenant

    async def _migrate_tenant(self, db_name: str, directory: Path | None = None) -> int:
        async with await AsyncConnection.connect(
            self.settings.dsn(db_name), autocommit=True
        ) as tconn:
            await migrate.apply(tconn, "tenant", directory)
            await tconn.execute(
                "INSERT INTO entities (kind, canonical_name, name_folded) "
                "SELECT 'self', 'self', 'self' "
                "WHERE NOT EXISTS (SELECT 1 FROM entities WHERE kind = 'self')"
            )  # invariant I6; fold('self') == 'self'
            return await migrate.current_version(tconn)

    async def _create_database_if_missing(self, db_name: str) -> None:
        async with await AsyncConnection.connect(
            self.settings.dsn("postgres"), autocommit=True
        ) as conn:
            cur = await conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            if await cur.fetchone():
                return
            try:
                await conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
            except Exception as exc:  # another process created it between check and create
                cur = await conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                if not await cur.fetchone():
                    raise exc from None

    # ------------------------------------------------------------ pools ---

    async def pool(self, person_id: str) -> AsyncConnectionPool:
        """The person's connection pool; provisions on first use (or raises TenantNotFound)."""
        db_name = self.db_name_for(person_id)
        async with self._pools_lock:
            pool = self._pools.get(db_name)
            if pool is not None:
                self._pools.move_to_end(db_name)
                return pool
        tenant = await self.provision(person_id)
        async with self._pools_lock:
            pool = self._pools.get(db_name)
            if pool is None:
                pool = AsyncConnectionPool(
                    self.settings.dsn(tenant.db_name),
                    min_size=self.settings.pool_min,
                    max_size=self.settings.pool_max,
                    kwargs={"autocommit": True},
                    configure=_configure,
                    open=False,
                )
                await pool.open()
                self._pools[db_name] = pool
            self._pools.move_to_end(db_name)
            evicted = []
            while len(self._pools) > max(self.settings.pool_cache, 1):
                _, old = self._pools.popitem(last=False)
                evicted.append(old)
        for old in evicted:
            await old.close(timeout=5)
        return pool

    def cached_pools(self) -> list[str]:
        return list(self._pools)

    # ------------------------------------------------------- operations ---

    async def drop(self, person_id: str) -> None:
        """DROP the person's database and record it in control. Callers export first if needed."""
        db_name = self.db_name_for(person_id)
        async with self.control.connection() as conn:
            await conn.execute(
                "UPDATE tenants SET status = 'deleting', updated_at = now() WHERE person_id = %s",
                (person_id,),
            )
        async with self._pools_lock:
            pool = self._pools.pop(db_name, None)
        if pool is not None:
            await pool.close(timeout=5)
        async with await AsyncConnection.connect(
            self.settings.dsn("postgres"), autocommit=True
        ) as conn:
            await conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
            )
        async with self.control.connection() as conn:
            await conn.execute(
                "UPDATE tenants SET status = 'deleted', updated_at = now() WHERE person_id = %s",
                (person_id,),
            )

    async def upgrade_all(self, directory: Path | None = None) -> dict[str, list[int]]:
        """Apply pending tenant migrations to every active or suspended tenant, one at a time.

        Every tenant is attempted; if any fails, TenantUpgradeError names them
        (and carries what was applied elsewhere).
        """
        applied: dict[str, list[int]] = {}
        failures: dict[str, str] = {}
        targets = await self.tenants("active") + await self.tenants("suspended")
        for tenant in targets:
            try:
                async with await AsyncConnection.connect(
                    self.settings.dsn(tenant.db_name), autocommit=True
                ) as conn:
                    applied[tenant.person_id] = await migrate.apply(conn, "tenant", directory)
                    version = await migrate.current_version(conn)
                async with self.control.connection() as conn:
                    await conn.execute(
                        "UPDATE tenants SET schema_version = %s, updated_at = now() "
                        "WHERE person_id = %s",
                        (version, tenant.person_id),
                    )
            except Exception as exc:
                failures[tenant.person_id] = f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
        if failures:
            raise TenantUpgradeError(failures, applied)
        return applied
