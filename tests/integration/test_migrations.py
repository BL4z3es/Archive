from __future__ import annotations

import pytest
from psycopg import AsyncConnection

from archive.store import migrate
from tests.integration.invariants import check_invariants, explain_invariants

TENANT_TABLES = {
    "episodes", "provenance", "entities", "predicates", "facts", "memories", "embedders",
    "working_sets", "working_set_items", "feedback_signals", "consolidation_runs", "jobs",
    "outbox_events", "schedules", "schema_migrations",
}  # fmt: skip


async def tables(conn: AsyncConnection) -> set[str]:
    cur = await conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {r[0] for r in await cur.fetchall()}


async def test_tenant_migrations_create_schema_and_are_idempotent(test_settings, fresh_db):
    async with await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True) as c:
        first = await migrate.apply(c, "tenant")
        assert first == [m.version for m in migrate.discover("tenant")]
        assert await migrate.apply(c, "tenant") == []
        assert await tables(c) == TENANT_TABLES
        cur = await c.execute("SELECT count(*), count(*) FILTER (WHERE functional) FROM predicates")
        total, functional = await cur.fetchone()
        assert total >= 30 and 0 < functional < total
        cur = await c.execute(
            "SELECT functional FROM predicates WHERE name = ANY(%s) ORDER BY name",
            (["likes", "lives_in"],),
        )
        assert [r[0] for r in await cur.fetchall()] == [False, True]


async def test_control_migrations(test_settings, fresh_db):
    async with await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True) as c:
        assert await migrate.apply(c, "control") == [1, 2]
        assert await migrate.apply(c, "control") == []
        assert await tables(c) == {"tenants", "schema_migrations", "policy", "policy_history"}


async def test_concurrent_runners_apply_once(test_settings, fresh_db):
    import asyncio

    conns = [
        await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True)
        for _ in range(4)
    ]
    try:
        results = await asyncio.gather(*(migrate.apply(c, "tenant") for c in conns))
        flat = sorted(v for r in results for v in r)
        assert flat == [m.version for m in migrate.discover("tenant")]
    finally:
        for c in conns:
            await c.close()


async def test_refuses_newer_database(test_settings, fresh_db):
    async with await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True) as c:
        await migrate.apply(c, "tenant")
        await c.execute("INSERT INTO schema_migrations (version, name) VALUES (9999, 'future')")
        with pytest.raises(migrate.MigrationError, match="newer"):
            await migrate.apply(c, "tenant")


async def test_custom_directory(test_settings, fresh_db, tmp_path):
    (tmp_path / "0001_a.sql").write_text("CREATE TABLE a (x int);")
    (tmp_path / "0002_b.sql").write_text("ALTER TABLE a ADD COLUMN y int DEFAULT 0;")
    async with await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True) as c:
        assert await migrate.apply(c, "tenant", tmp_path) == [1, 2]
        assert await migrate.current_version(c) == 2


async def test_failed_migration_rolls_back(test_settings, fresh_db, tmp_path):
    (tmp_path / "0001_ok.sql").write_text("CREATE TABLE ok (x int);")
    (tmp_path / "0002_bad.sql").write_text("CREATE TABLE half (x int); SELECT nope_fn();")
    async with await AsyncConnection.connect(test_settings.dsn(fresh_db), autocommit=True) as c:
        with pytest.raises(Exception, match="nope_fn"):
            await migrate.apply(c, "tenant", tmp_path)
        assert await migrate.current_version(c) == 1
        assert "half" not in await tables(c)


async def test_invariants_clean_on_empty_tenant(tenant_conn):
    assert await check_invariants(tenant_conn) == []


async def _provenance(conn) -> str:
    cur = await conn.execute(
        "INSERT INTO provenance (source_kind, verified_by) VALUES ('verified_outcome','user') "
        "RETURNING id"
    )
    return (await cur.fetchone())[0]


async def _entity(conn, name: str, kind: str = "person") -> str:
    cur = await conn.execute(
        "INSERT INTO entities (kind, canonical_name, name_folded) VALUES (%s, %s, lower(%s)) "
        "RETURNING id",
        (kind, name, name),
    )
    return (await cur.fetchone())[0]


async def test_invariants_detect_i1(tenant_conn):
    c = tenant_conn
    await c.execute("ALTER TABLE memories ALTER COLUMN provenance_id DROP NOT NULL")
    await c.execute(
        "INSERT INTO memories (kind, text, text_folded, valid_from) "
        "VALUES ('episodic','x','x', now())"
    )
    assert "I1" in await check_invariants(c)


async def test_invariants_detect_i2_and_i6(tenant_conn):
    c = tenant_conn
    p = await _provenance(c)
    s = await _entity(c, "Ayla")
    for city in ("Ankara", "Izmir"):
        await c.execute(
            "INSERT INTO facts (subject_id, predicate, object_value, statement, valid_from, "
            "provenance_id) VALUES (%s, 'lives_in', to_jsonb(%s::text), %s, now(), %s)",
            (s, city, f"Ayla lives in {city}", p),
        )
    found = await explain_invariants(c)
    assert "I2" in found and "I6" in found  # two current cities; entities but no self


async def test_invariants_detect_i3_i4(tenant_conn):
    c = tenant_conn
    p = await _provenance(c)
    await _entity(c, "me", "self")
    s = await _entity(c, "Ayla")
    cur = await c.execute(
        "INSERT INTO facts (subject_id, predicate, object_value, statement, valid_from, "
        "valid_to, provenance_id) VALUES (%s, 'likes', '\"tea\"', 'likes tea', now(), now(), %s) "
        "RETURNING id",
        (s, p),
    )
    fact = (await cur.fetchone())[0]
    await c.execute(
        "INSERT INTO memories (kind, text, text_folded, fact_id, valid_from, provenance_id) "
        "VALUES ('semantic', 'likes tea', 'likes tea', %s, now(), %s)",
        (fact, p),
    )
    await c.execute(
        "INSERT INTO memories (kind, text, text_folded, valid_from, provenance_id) "
        "VALUES ('semantic', 'orphan', 'orphan', now(), %s)",
        (p,),
    )
    found = await check_invariants(c)
    assert "I3" in found and "I4" in found and "I6" not in found


async def test_invariants_detect_i8(tenant_conn):
    await tenant_conn.execute(
        'INSERT INTO outbox_events (type, payload) VALUES (\'x\', \'{"ids": [{"text": "leak"}]}\')'
    )
    assert await check_invariants(tenant_conn) == ["I8"]
