from __future__ import annotations

import asyncio
import hashlib

import pytest
from psycopg import AsyncConnection

from archive import Archive
from archive.errors import TenantNotFound, TenantUnavailable
from archive.store import migrate
from archive.tenancy.router import TenantRouter
from tests.integration.invariants import check_invariants


@pytest.fixture
async def router(test_settings):
    r = TenantRouter(test_settings)
    await r.open()
    yield r
    await r.close()


async def db_exists(settings, name: str) -> bool:
    async with await AsyncConnection.connect(settings.dsn("postgres")) as c:
        cur = await c.execute("SELECT count(*) FROM pg_database WHERE datname = %s", (name,))
        return (await cur.fetchone())[0] == 1


def test_db_name(test_settings):
    r = TenantRouter(test_settings)
    h = hashlib.sha256(b"person_123").hexdigest()[:16]
    assert r.db_name_for("person_123") == f"{test_settings.db_prefix}_p_{h}"
    assert r.control_db == f"{test_settings.db_prefix}_control"


async def test_provision_creates_migrated_tenant_with_self(router, test_settings):
    t = await router.provision("alice")
    assert t.status == "active" and t.schema_version == migrate.latest_version("tenant")
    assert await db_exists(test_settings, t.db_name)
    pool = await router.pool("alice")
    async with pool.connection() as c:
        cur = await c.execute("SELECT count(*) FROM entities WHERE kind = 'self'")
        assert (await cur.fetchone())[0] == 1
        assert await check_invariants(c) == []
    assert (await router.provision("alice")).db_name == t.db_name  # idempotent


async def test_isolation_between_people(router):
    pa, pb = await router.pool("iso-a"), await router.pool("iso-b")
    async with pa.connection() as c:
        await c.execute(
            "INSERT INTO episodes (occurred_at, source, actor, content, content_folded) "
            "VALUES (now(), 'user', 'user', 'only for A', 'only for a')"
        )
    async with pb.connection() as c:
        cur = await c.execute("SELECT count(*) FROM episodes WHERE content = 'only for A'")
        assert (await cur.fetchone())[0] == 0
    async with pa.connection() as c:
        cur = await c.execute("SELECT count(*) FROM episodes WHERE content = 'only for A'")
        assert (await cur.fetchone())[0] == 1


async def test_concurrent_provision_one_database(test_settings):
    routers = [TenantRouter(test_settings) for _ in range(3)]  # as if 3 processes
    for r in routers:
        await r.open()
    try:
        calls = [routers[i % 3].provision("race-person") for i in range(10)]
        tenants = await asyncio.gather(*calls)
        assert len({t.db_name for t in tenants}) == 1
        async with await AsyncConnection.connect(test_settings.dsn("postgres")) as c:
            cur = await c.execute(
                "SELECT count(*) FROM pg_database WHERE datname = %s", (tenants[0].db_name,)
            )
            assert (await cur.fetchone())[0] == 1
        async with await AsyncConnection.connect(test_settings.dsn(tenants[0].db_name)) as c:
            cur = await c.execute("SELECT count(*) FROM entities WHERE kind = 'self'")
            assert (await cur.fetchone())[0] == 1
    finally:
        for r in routers:
            await r.close()


async def test_auto_provision_off_raises(test_settings):
    r = TenantRouter(test_settings.model_copy(update={"auto_provision": False}))
    await r.open()
    try:
        with pytest.raises(TenantNotFound):
            await r.pool("nobody-yet")
    finally:
        await r.close()


async def test_lru_eviction_closes_pools(test_settings):
    r = TenantRouter(test_settings.model_copy(update={"pool_cache": 2}))
    await r.open()
    try:
        p1 = await r.pool("lru-1")
        p2 = await r.pool("lru-2")
        await r.pool("lru-1")  # touch: lru-2 is now oldest
        await r.pool("lru-3")
        assert p2.closed  # evicted pools are closed
        assert r.cached_pools() == [r.db_name_for("lru-1"), r.db_name_for("lru-3")]
        assert not p1.closed
        p4 = await r.pool("lru-2")  # re-created after eviction
        assert not p4.closed and len(r.cached_pools()) == 2
    finally:
        await r.close()


async def test_upgrade_all_applies_new_migration(router, tmp_path):
    for pid in ("up-1", "up-2"):
        await router.provision(pid)
    migs = migrate.discover("tenant")
    for m in migs:
        (tmp_path / m.path.name).write_text(m.sql)
    nxt = migs[-1].version + 1
    (tmp_path / f"{nxt:04d}_dummy.sql").write_text("CREATE TABLE dummy_upgrade (x int);")
    result = await router.upgrade_all(tmp_path)
    assert result["up-1"] == [nxt] and result["up-2"] == [nxt]
    assert all(v == [nxt] for v in result.values())
    for t in await router.tenants():
        assert t.schema_version == nxt
    assert await router.upgrade_all(tmp_path) == {pid: [] for pid in result}


async def test_drop_then_unavailable(router, test_settings):
    t = await router.provision("drop-me")
    await router.pool("drop-me")
    await router.drop("drop-me")
    assert not await db_exists(test_settings, t.db_name)
    assert (await router.tenant("drop-me")).status == "deleted"
    with pytest.raises(TenantUnavailable):
        await router.pool("drop-me")


async def test_archive_for_person(test_settings):
    archive = await Archive.connect(test_settings)
    try:
        brain = await archive.for_person("facade-person")
        assert brain.person_id == "facade-person"
        async with brain.pool.connection() as c:
            cur = await c.execute("SELECT current_database()")
            assert (await cur.fetchone())[0] == archive.router.db_name_for("facade-person")
    finally:
        await archive.close()
