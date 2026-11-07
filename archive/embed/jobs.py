"""`reembed` job: backfill an embedder's tables for memories and entities.

Payload: `{"embedder_id": str, "batch": int = 256}`. Each batch is embedded
and committed on its own, and the next batch starts from rows that still have
no vector, so a crash (or lease expiry) loses at most one batch and the
re-claimed job resumes where it stopped.
"""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection, sql

from archive.contracts import Embedder
from archive.embed import from_spec, registry

MEMORY_BATCH = """
SELECT m.id, m.text FROM memories m LEFT JOIN {} e ON e.memory_id = m.id
WHERE e.memory_id IS NULL AND m.status <> 'retracted'
ORDER BY m.id LIMIT %s
"""
ENTITY_BATCH = """
SELECT n.id, n.canonical_name || CASE WHEN n.summary <> '' THEN '. ' || n.summary ELSE '' END
FROM entities n LEFT JOIN {} e ON e.entity_id = n.id
WHERE e.entity_id IS NULL AND n.merged_into IS NULL
ORDER BY n.id LIMIT %s
"""


async def _backfill(
    conn: AsyncConnection,
    record: registry.EmbedderRecord,
    embedder: Embedder,
    query: str,
    batch: int,
    entities: bool,
) -> int:
    table = record.entity_table if entities else record.table_name
    done = 0
    while True:
        cur = await conn.execute(sql.SQL(query).format(sql.Identifier(table)), (batch,))
        rows = await cur.fetchall()
        if not rows:
            return done
        vectors = await embedder.embed_documents([r[1] for r in rows])
        async with conn.transaction():
            await registry.write_vectors(
                conn, record, [r[0] for r in rows], vectors, entities=entities
            )
        done += len(rows)


async def handle_reembed(
    conn: AsyncConnection, payload: dict[str, Any], embedder: Embedder | None = None
) -> dict[str, Any]:
    """Run (or resume) a backfill; `embedder` defaults to one built from the payload's id."""
    embedder_id = payload["embedder_id"]
    batch = int(payload.get("batch", 256))
    record = await registry.get(conn, embedder_id)
    if record is None:
        raise registry.RegistryError(f"embedder {embedder_id} is not registered")
    if embedder is None:
        embedder = from_spec(payload.get("spec") or _spec_for(record))
    registry.require_match(record, embedder)
    memories = await _backfill(conn, record, embedder, MEMORY_BATCH, batch, entities=False)
    entities = await _backfill(conn, record, embedder, ENTITY_BATCH, batch, entities=True)
    return {"embedder_id": embedder_id, "memories": memories, "entities": entities}


def _spec_for(record: registry.EmbedderRecord) -> str:
    if record.model_name == "fake-hash":
        return f"fake:{record.dim}"
    return f"fastembed:{record.model_name}@{record.revision}:{record.dim}"
