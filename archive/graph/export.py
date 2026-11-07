"""GraphBundle export (M2): a subgraph of one tenant as versioned JSON (R4: export
is the only way knowledge leaves a person's database; import is M3).

`export_subgraph(conn, entity_ids, depth)` expands from the seed entities with
`graph.traverse.expand` (current facts only, at most `traverse.MAX_DEPTH` hops),
then collects:

- entities in the subgraph, without merged ones (`merged_into IS NOT NULL`);
- the current facts whose subject and (entity) object are both among the
  exported entities, up to `depth` hops;
- provenance summaries for those facts: `episode_count`, never episode text.

A seed that is itself merged is expanded through but not exported. The JSON
shape is documented in context/research/graphbundle-format.md.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from psycopg import AsyncConnection

from archive.contracts import EntityView, FactView, GraphBundle, ProvenanceSummary
from archive.graph import traverse

if TYPE_CHECKING:
    from archive.core import TenantArchive

# traverse.FACT_COLS plus the fact's provenance id, so the bundle can summarise it
FACT_COLS_WITH_PROV = traverse.FACT_COLS + ", provenance_id"
PROV_COLS = (
    "id, source_kind, verified_by, outcome_id, task_id, agent_id, extractor_model, "
    "episode_ids, created_at"
)


def _fact(row: tuple) -> FactView:
    return FactView(
        id=row[0], subject_id=row[1], predicate=row[2], object_id=row[3], object_value=row[4],
        statement=row[5], confidence=row[6], valid_from=row[7], valid_to=row[8],
        recorded_at=row[9], status=row[10], conflict_group=row[11],
    )  # fmt: skip


def _entity(row: tuple) -> EntityView:
    return EntityView(
        id=row[0], kind=row[1], canonical_name=row[2], aliases=list(row[3]), summary=row[4],
        attributes=row[5], importance=row[6], merged_into=row[7], facts=[],
    )  # fmt: skip


def _provenance(row: tuple) -> ProvenanceSummary:
    return ProvenanceSummary(
        id=row[0], source_kind=row[1], verified_by=row[2], outcome_id=row[3], task_id=row[4],
        agent_id=row[5], extractor_model=row[6], episode_count=len(row[7]), created_at=row[8],
    )  # fmt: skip


def _empty(entity_ids: list[UUID], depth: int) -> GraphBundle:
    return GraphBundle(
        exported_at=datetime.now(UTC),
        root_entity_ids=list(entity_ids),
        depth=depth,
        entities=[],
        facts=[],
        provenance=[],
    )


async def export_subgraph(conn: AsyncConnection, entity_ids: list[UUID], depth: int) -> GraphBundle:
    """The subgraph around `entity_ids`, up to `depth` hops of current facts.

    `depth` is clamped to 0..traverse.MAX_DEPTH, and the bundle records the
    clamped value (the hops actually exported).
    """
    depth = max(0, min(depth, traverse.MAX_DEPTH))
    hops = await traverse.expand(conn, entity_ids, depth, None)
    ids = list(hops)
    if not ids:
        return _empty(entity_ids, depth)
    clause, params = traverse.valid_clause(None)
    cur = await conn.execute(
        f"SELECT {FACT_COLS_WITH_PROV} FROM facts "
        f"WHERE (subject_id = ANY(%s) OR object_id = ANY(%s)) AND {clause} "
        "ORDER BY valid_from, id",
        [ids, ids, *params],
    )
    rows = await cur.fetchall()
    ncols = len(traverse.FACT_COLS.split(", "))
    candidates = [(row, _fact(row[:ncols])) for row in rows]
    cur = await conn.execute(
        f"SELECT {traverse.ENTITY_COLS} FROM entities WHERE id = ANY(%s) "
        "AND merged_into IS NULL ORDER BY canonical_name, id",
        (ids,),
    )
    entities = [_entity(r) for r in await cur.fetchall()]
    exported = {e.id for e in entities}
    kept = [
        (row, fact)
        for row, fact in candidates
        if fact.subject_id in exported and (fact.object_id is None or fact.object_id in exported)
    ]
    prov_ids = sorted({row[ncols] for row, _ in kept})
    cur = await conn.execute(
        f"SELECT {PROV_COLS} FROM provenance WHERE id = ANY(%s) ORDER BY created_at, id",
        (prov_ids,),
    )
    provenance = [_provenance(r) for r in await cur.fetchall()]
    return GraphBundle(
        exported_at=datetime.now(UTC),
        root_entity_ids=list(entity_ids),
        depth=depth,
        entities=entities,
        facts=[fact for _, fact in kept],
        provenance=provenance,
    )


async def tenant_export(tenant: TenantArchive, entity_ids: list[UUID], depth: int) -> GraphBundle:
    """Facade entry: export a subgraph of this tenant's database."""
    async with tenant.pool.connection() as conn:
        return await export_subgraph(conn, entity_ids, depth)
