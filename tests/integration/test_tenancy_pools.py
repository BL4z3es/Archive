"""Bounded tenant pools: global cap, eviction without PoolClosed, idle close (H-4, H-12)."""

from __future__ import annotations

import asyncio
import contextlib

import pytest
from psycopg import AsyncConnection
from psycopg_pool import PoolClosed

from archive import Archive
from archive.tenancy.pools import PoolExhausted
from archive.tenancy.router import TenantRouter
from archive.worker import Worker


def small(settings, **over):
    base = {
        "tenant_pool_cap": 6,
        "tenant_pool_max_size": 2,
        "tenant_pool_idle_seconds": 30.0,
        "tenant_pool_wait_seconds": 20.0,
    }
    return settings.model_copy(update=base | over)


def names_of(settings, people) -> list[str]:
    """Only the databases of this test's tenants: other tests may leak connections elsewhere."""
    r = TenantRouter(settings)
    return [r.db_name_for(p) for p in people]


async def tenant_conns(settings, names) -> int:
    async with await AsyncConnection.connect(settings.dsn("postgres"), autocommit=True) as c:
        cur = await c.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = ANY(%s) AND usename = current_user",
            (names,),
        )
        return (await cur.fetchone())[0]


class Sampler:
    """Polls pg_stat_activity while a test runs and keeps the maximum seen."""

    def __init__(self, settings, names) -> None:
        self.settings, self.names, self.max, self.rows, self._task = settings, names, 0, [], None

    async def _run(self) -> None:
        async with await AsyncConnection.connect(
            self.settings.dsn("postgres"), autocommit=True
        ) as c:
            while True:
                cur = await c.execute(
                    "SELECT datname, application_name, state, pid, backend_start "
                    "FROM pg_stat_activity WHERE datname = ANY(%s) AND usename = current_user",
                    (self.names,),
                )
                rows = await cur.fetchall()
                if len(rows) > self.max:
                    self.max = len(rows)
                    self.rows = [(r[0][-6:], r[2], r[3], str(r[4])) for r in rows]
                await asyncio.sleep(0.01)

    async def __aenter__(self) -> Sampler:
        self._task = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, *exc) -> None:
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task


async def test_cap_holds_with_more_tenants_than_pools(test_settings):
    settings = small(test_settings)
    archive = await Archive.connect(settings)
    people = [f"cap-{i}" for i in range(8)]
    try:
        for p in people:  # provisioning uses throwaway connections: do it before sampling
            await archive.router.provision(p)
        await archive.router.release("none")  # no-op on an unknown tenant
        seen: list[str] = []

        async def use(person: str) -> None:
            for _ in range(3):
                tenant = await archive.for_person(person)
                async with tenant.pool.connection() as conn:
                    await conn.execute("SELECT pg_sleep(0.02)")
                await asyncio.sleep(0)
            seen.append(person)

        async with Sampler(settings, names_of(settings, people)) as sampler:
            await asyncio.gather(*(use(people[i % 8]) for i in range(40)))  # raises PoolClosed
        assert len(seen) == 40
        assert 0 < sampler.max <= 6, sampler.rows
        assert len(archive.router.cached_pools()) <= 3
    finally:
        await archive.close()


async def test_held_tenant_archive_survives_eviction(test_settings):
    settings = small(test_settings, tenant_pool_cap=4)  # two pools
    archive = await Archive.connect(settings)
    try:
        a = await archive.for_person("held-a")
        for other in ("held-b", "held-c", "held-d"):
            await archive.for_person(other)
        assert archive.router.db_name_for("held-a") not in archive.router.cached_pools()
        assert a.pool.closed  # evicted ...
        async with a.pool.connection() as conn:  # ... and used again: re-opened, no PoolClosed
            cur = await conn.execute("SELECT count(*) FROM entities WHERE kind = 'self'")
            assert (await cur.fetchone())[0] == 1
        assert not a.pool.closed
    except PoolClosed:  # pragma: no cover
        pytest.fail("PoolClosed leaked through a held TenantArchive")
    finally:
        await archive.close()


async def test_pool_in_use_is_never_evicted_and_exhaustion_is_bounded(test_settings):
    settings = small(test_settings, tenant_pool_cap=4, tenant_pool_wait_seconds=0.5)
    archive = await Archive.connect(settings)
    try:
        a, b = await archive.for_person("busy-a"), await archive.for_person("busy-b")
        async with a.pool.connection() as ca, b.pool.connection() as cb:
            c = await archive.router.provision("busy-c")
            assert c.status == "active"
            with pytest.raises(PoolExhausted):  # both slots pinned: wait, then a clear error
                await archive.for_person("busy-c")
            await ca.execute("SELECT 1")  # the pinned pools were not closed meanwhile
            await cb.execute("SELECT 1")
        await archive.for_person("busy-c")  # released: the LRU idle pool made room
    finally:
        await archive.close()


async def test_waiter_proceeds_when_a_slot_frees(test_settings):
    settings = small(test_settings, tenant_pool_cap=2, tenant_pool_max_size=2)  # one pool
    archive = await Archive.connect(settings)
    try:
        a = await archive.for_person("wait-a")
        await archive.router.provision("wait-b")
        order: list[str] = []

        async def hold() -> None:
            async with a.pool.connection() as conn:
                await conn.execute("SELECT 1")
                await asyncio.sleep(0.3)
                order.append("a-done")

        async def other() -> None:
            await asyncio.sleep(0.05)
            b = await archive.for_person("wait-b")  # must wait for a's pool to be released
            order.append("b-open")
            async with b.pool.connection() as conn:
                await conn.execute("SELECT 1")

        await asyncio.gather(hold(), other())
        assert order == ["a-done", "b-open"]
    finally:
        await archive.close()


async def test_idle_connections_and_pools_close_after_timeout(test_settings):
    settings = small(test_settings, tenant_pool_idle_seconds=0.4)
    r = TenantRouter(settings)
    await r.open()
    try:
        people = [f"idle-{i}" for i in range(3)]
        names = names_of(settings, people)
        pools = [await r.pool(p) for p in people]
        for p in pools:
            async with p.connection() as conn:
                await conn.execute("SELECT 1")
        assert await tenant_conns(settings, names) >= 1
        for _ in range(50):
            if await tenant_conns(settings, names) == 0:
                break
            await asyncio.sleep(0.1)
        assert await tenant_conns(settings, names) == 0
        assert r.cached_pools() == []
        async with pools[0].connection() as conn:  # works again after idle close
            await conn.execute("SELECT 1")
    finally:
        await r.close()
    assert await tenant_conns(settings, names) == 0


async def test_worker_sweep_releases_the_tenant_pool(test_settings):
    archive = await Archive.connect(small(test_settings))
    try:
        worker = Worker(archive)
        await archive.router.provision("sweep-1")
        await worker.sweep_tenant("sweep-1")
        assert archive.router.cached_pools() == []
        assert await tenant_conns(archive.settings, names_of(archive.settings, ["sweep-1"])) == 0
    finally:
        await archive.close()
