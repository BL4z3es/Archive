"""Embedder registry: one `emb_<slug>` table (+ `emb_<slug>_entities`) per embedder (ADR-0004).

Rules (RULES R10):
- Every vector table is bound to exactly one `embedder_id`; vectors of
  different embedders are never compared (`EmbedderMismatch`).
- Switching embedders: register the new one, backfill with `reembed` jobs,
  evaluate (R11), then `activate` (atomic; refuses while active memories lack
  vectors, unless `force=True`), drop the old table in a later deploy.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import class_row

from archive.contracts import Embedder
from archive.errors import ArchiveError, EmbedderMismatch
from archive.store.locks import COMMIT_LOCK

MAX_IDENT = 63
ENTITY_SUFFIX = "_entities"


class RegistryError(ArchiveError):
    code = "embedder_registry_error"


@dataclass
class EmbedderRecord:
    id: str
    model_name: str
    revision: str
    dim: int
    normalized: bool
    table_name: str
    active: bool
    created_at: datetime

    @property
    def entity_table(self) -> str:
        return self.table_name + ENTITY_SUFFIX


COLS = "id, model_name, revision, dim, normalized, table_name, active, created_at"


def parse_embedder_id(embedder_id: str) -> tuple[str, str, int]:
    """`<model_name>@<revision>:<dim>` -> (model_name, revision, dim)."""
    m = re.fullmatch(r"(.+)@([^@:]+):(\d+)", embedder_id)
    if not m:
        raise RegistryError(f"bad embedder_id {embedder_id!r}: expected <model>@<revision>:<dim>")
    return m.group(1), m.group(2), int(m.group(3))


def slug(embedder_id: str) -> str:
    """SQL-safe table name `emb_<readable>_<8 hex>`, short enough for the entities suffix."""
    digest = hashlib.sha256(embedder_id.encode()).hexdigest()[:8]
    readable = re.sub(r"[^a-z0-9]+", "_", embedder_id.lower()).strip("_")
    room = MAX_IDENT - len("emb_") - len("_") - len(digest) - len(ENTITY_SUFFIX)
    return f"emb_{readable[:room].rstrip('_')}_{digest}"


async def get(conn: AsyncConnection, embedder_id: str) -> EmbedderRecord | None:
    cur = conn.cursor(row_factory=class_row(EmbedderRecord))
    await cur.execute(f"SELECT {COLS} FROM embedders WHERE id = %s", (embedder_id,))
    return await cur.fetchone()


async def active(conn: AsyncConnection) -> EmbedderRecord | None:
    cur = conn.cursor(row_factory=class_row(EmbedderRecord))
    await cur.execute(f"SELECT {COLS} FROM embedders WHERE active")
    return await cur.fetchone()


async def register(conn: AsyncConnection, embedder: Embedder, normalized: bool = True) -> str:
    """Create the embedder's tables and row if missing; return its table name. Idempotent."""
    existing = await get(conn, embedder.embedder_id)
    if existing:
        return existing.table_name
    model_name, revision, dim = parse_embedder_id(embedder.embedder_id)
    if dim != embedder.dim:
        raise RegistryError(
            f"{embedder.embedder_id}: id says dim {dim}, embedder has {embedder.dim}"
        )
    table = slug(embedder.embedder_id)
    async with conn.transaction():
        cur = await conn.execute(
            "SELECT id FROM embedders WHERE table_name = %s", (table,)
        )  # collision check: same slug, different id
        clash = await cur.fetchone()
        if clash:
            raise RegistryError(f"table {table} already belongs to {clash[0]}")
        t, te = sql.Identifier(table), sql.Identifier(table + ENTITY_SUFFIX)
        await conn.execute(
            sql.SQL(
                "CREATE TABLE {} (memory_id uuid PRIMARY KEY REFERENCES memories(id) "
                "ON DELETE CASCADE, vec vector({}) NOT NULL)"
            ).format(t, sql.Literal(dim))
        )
        await conn.execute(
            sql.SQL("CREATE INDEX ON {} USING hnsw (vec vector_cosine_ops)").format(t)
        )
        await conn.execute(
            sql.SQL(
                "CREATE TABLE {} (entity_id uuid PRIMARY KEY REFERENCES entities(id) "
                "ON DELETE CASCADE, vec vector({}) NOT NULL)"
            ).format(te, sql.Literal(dim))
        )
        await conn.execute(
            sql.SQL("CREATE INDEX ON {} USING hnsw (vec vector_cosine_ops)").format(te)
        )
        await conn.execute(
            "INSERT INTO embedders (id, model_name, revision, dim, normalized, table_name) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (embedder.embedder_id, model_name, revision, dim, normalized, table),
        )
    return table


async def missing_vectors(conn: AsyncConnection, record: EmbedderRecord) -> int:
    q = sql.SQL(
        "SELECT count(*) FROM memories m LEFT JOIN {} e ON e.memory_id = m.id "
        "WHERE m.status = 'active' AND e.memory_id IS NULL"
    ).format(sql.Identifier(record.table_name))
    cur = await conn.execute(q)
    return (await cur.fetchone())[0]


async def activate(conn: AsyncConnection, embedder_id: str, force: bool = False) -> None:
    """Make `embedder_id` the one active embedder, atomically."""
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (COMMIT_LOCK,))
        await conn.execute("LOCK TABLE embedders IN SHARE ROW EXCLUSIVE MODE")
        record = await get(conn, embedder_id)
        if record is None:
            raise RegistryError(f"embedder {embedder_id} is not registered")
        missing = await missing_vectors(conn, record)
        if missing and not force:
            raise RegistryError(
                f"{missing} active memories have no vector in {record.table_name}; "
                "backfill with a reembed job first (or force=True)"
            )
        await conn.execute(
            "UPDATE embedders SET active = false WHERE active AND id <> %s", (embedder_id,)
        )
        await conn.execute("UPDATE embedders SET active = true WHERE id = %s", (embedder_id,))


def require_match(record: EmbedderRecord, embedder: Embedder) -> None:
    if record.id != embedder.embedder_id:
        raise EmbedderMismatch(
            f"table {record.table_name} holds {record.id}, not {embedder.embedder_id}"
        )


async def ensure_active(conn: AsyncConnection, embedder: Embedder) -> EmbedderRecord:
    """The active record for `embedder`: registers and activates it on an empty tenant.

    On a tenant whose active embedder differs, raises EmbedderMismatch: the switch
    goes through register + reembed + activate, never implicitly.
    """
    record = await active(conn)
    if record is None:
        await register(conn, embedder)
        await activate(conn, embedder.embedder_id)
        record = await active(conn)
        assert record is not None
    require_match(record, embedder)
    return record


async def write_vectors(
    conn: AsyncConnection,
    record: EmbedderRecord,
    ids: Sequence[UUID],
    vectors: Sequence[Sequence[float]],
    *,
    entities: bool = False,
) -> None:
    """Upsert vectors for memory (or entity) ids into the record's table."""
    if len(ids) != len(vectors):
        raise ValueError("ids and vectors differ in length")
    for v in vectors:
        if len(v) != record.dim:
            raise EmbedderMismatch(f"vector dim {len(v)} does not fit {record.id}")
    table = record.entity_table if entities else record.table_name
    key = "entity_id" if entities else "memory_id"
    q = sql.SQL(
        "INSERT INTO {} ({}, vec) VALUES (%s, %s::vector) "
        "ON CONFLICT ({}) DO UPDATE SET vec = EXCLUDED.vec"
    ).format(sql.Identifier(table), sql.Identifier(key), sql.Identifier(key))
    async with conn.cursor() as cur:
        await cur.executemany(
            q, [(i, list(map(float, v))) for i, v in zip(ids, vectors, strict=True)]
        )


async def nearest(
    conn: AsyncConnection,
    record: EmbedderRecord,
    embedder: Embedder,
    query_vec: Sequence[float],
    k: int,
    *,
    entities: bool = False,
) -> list[tuple[UUID, float]]:
    """(id, cosine distance) of the k nearest rows; EmbedderMismatch if the embedder differs."""
    require_match(record, embedder)
    if len(query_vec) != record.dim:
        raise EmbedderMismatch(f"query dim {len(query_vec)} does not fit {record.id}")
    table = record.entity_table if entities else record.table_name
    key = "entity_id" if entities else "memory_id"
    q = sql.SQL(
        "SELECT {}, vec <=> %s::vector AS d FROM {} ORDER BY vec <=> %s::vector LIMIT %s"
    ).format(sql.Identifier(key), sql.Identifier(table))
    vec = list(map(float, query_vec))
    cur = await conn.execute(q, (vec, vec, k))
    return [(r[0], float(r[1])) for r in await cur.fetchall()]
