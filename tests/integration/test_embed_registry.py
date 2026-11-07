from __future__ import annotations

import pytest
from psycopg import sql

from archive.embed import FakeEmbedder, jobs, registry
from archive.errors import EmbedderMismatch
from tests.integration.invariants import check_invariants


async def _prov(conn):
    cur = await conn.execute(
        "INSERT INTO provenance (source_kind, verified_by) VALUES ('verified_outcome','user') "
        "RETURNING id"
    )
    return (await cur.fetchone())[0]


async def _memories(conn, n: int) -> list:
    p = await _prov(conn)
    cur = await conn.execute(
        "INSERT INTO memories (kind, text, text_folded, valid_from, provenance_id) "
        "SELECT 'episodic', 'memory ' || g, 'memory ' || g, now(), %s "
        "FROM generate_series(1, %s) g RETURNING id",
        (p, n),
    )
    return [r[0] for r in await cur.fetchall()]


async def _count(conn, table: str) -> int:
    cur = await conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table)))
    return (await cur.fetchone())[0]


async def test_register_two_embedders_two_tables(tenant_conn):
    c = tenant_conn
    a, b = FakeEmbedder(16), FakeEmbedder(32)
    ta = await registry.register(c, a)
    tb = await registry.register(c, b)
    assert ta != tb and await registry.register(c, a) == ta  # idempotent
    cur = await c.execute(
        "SELECT tablename FROM pg_tables WHERE tablename LIKE 'emb\\_%%' ORDER BY 1"
    )
    assert {r[0] for r in await cur.fetchall()} == {ta, tb, ta + "_entities", tb + "_entities"}
    cur = await c.execute(
        "SELECT count(*) FROM pg_indexes WHERE tablename = ANY(%s) AND indexdef ILIKE "
        "'%%hnsw%%vector_cosine_ops%%'",
        ([ta, tb, ta + "_entities", tb + "_entities"],),
    )
    assert (await cur.fetchone())[0] == 4


async def test_mismatched_embedder_raises(tenant_conn):
    c = tenant_conn
    a, b = FakeEmbedder(16), FakeEmbedder(32)
    rec = await registry.ensure_active(c, a)
    with pytest.raises(EmbedderMismatch):
        await registry.nearest(c, rec, b, await b.embed_query("x"), 5)
    with pytest.raises(EmbedderMismatch):
        await registry.ensure_active(c, b)
    with pytest.raises(EmbedderMismatch):
        await registry.nearest(c, rec, a, [0.0] * 8, 5)  # wrong dimension


async def test_activation_refuses_without_vectors_and_is_atomic(tenant_conn):
    c = tenant_conn
    a, b = FakeEmbedder(16), FakeEmbedder(24)
    await registry.ensure_active(c, a)
    ids = await _memories(c, 5)
    await registry.write_vectors(
        c, await registry.active(c), ids, await a.embed_documents(["m"] * 5)
    )
    await registry.register(c, b)
    with pytest.raises(registry.RegistryError, match="5 active memories"):
        await registry.activate(c, b.embedder_id)
    assert (await registry.active(c)).id == a.embedder_id
    await jobs.handle_reembed(c, {"embedder_id": b.embedder_id})
    await registry.activate(c, b.embedder_id)
    assert (await registry.active(c)).id == b.embedder_id
    cur = await c.execute("SELECT count(*) FROM embedders WHERE active")
    assert (await cur.fetchone())[0] == 1
    await registry.activate(c, a.embedder_id, force=True)
    assert (await registry.active(c)).id == a.embedder_id


class CrashAfter(FakeEmbedder):
    def __init__(self, dim: int, batches: int) -> None:
        super().__init__(dim)
        self.left = batches

    async def embed_documents(self, texts):
        if self.left == 0:
            raise RuntimeError("simulated crash")
        self.left -= 1
        return await super().embed_documents(texts)


async def test_reembed_1000_memories_resumes_after_crash(tenant_conn):
    c = tenant_conn
    await _memories(c, 1000)
    emb = FakeEmbedder(16)
    table = await registry.register(c, emb)
    with pytest.raises(RuntimeError, match="simulated crash"):
        await jobs.handle_reembed(
            c, {"embedder_id": emb.embedder_id, "batch": 100}, CrashAfter(16, 3)
        )
    assert await _count(c, table) == 300  # committed batches survive the crash
    result = await jobs.handle_reembed(c, {"embedder_id": emb.embedder_id, "batch": 100})
    assert result["memories"] == 700 and await _count(c, table) == 1000
    assert result["entities"] == 0
    rec = await registry.get(c, emb.embedder_id)
    hits = await registry.nearest(c, rec, emb, await emb.embed_query("memory 42"), 3)
    assert len(hits) == 3
    await registry.activate(c, emb.embedder_id)
    assert "I5" not in await check_invariants(c)
