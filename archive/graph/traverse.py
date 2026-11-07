"""Graph reads: entity lookup, neighbourhoods, and the expansion recall uses.

Facts are edges. "Valid" means current (`status = 'active' AND valid_to IS
NULL`) unless `as_of` is given, then ARCHITECTURE §5's as-of rule:
`valid_from <= t < coalesce(valid_to, infinity)` and `recorded_at <= t`.
Traversal never goes deeper than 2 hops in recall (ADR-0001).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg import AsyncConnection

from archive.contracts import EntityView, FactView, GraphView
from archive.graph.casefold import fold

if TYPE_CHECKING:
    from archive.core import TenantArchive

FACT_COLS = (
    "id, subject_id, predicate, object_id, object_value, statement, confidence, "
    "valid_from, valid_to, recorded_at, status, conflict_group"
)
ENTITY_COLS = "id, kind, canonical_name, aliases, summary, attributes, importance, merged_into"
MAX_DEPTH = 2


def valid_clause(as_of: datetime | None, alias: str = "") -> tuple[str, list[Any]]:
    p = f"{alias}." if alias else ""
    if as_of is None:
        return f"{p}status = 'active' AND {p}valid_to IS NULL", []
    return (
        f"{p}status <> 'retracted' AND {p}valid_from <= %s "
        f"AND ({p}valid_to IS NULL OR {p}valid_to > %s) AND {p}recorded_at <= %s",
        [as_of, as_of, as_of],
    )


def _fact(row: tuple) -> FactView:
    return FactView(
        id=row[0], subject_id=row[1], predicate=row[2], object_id=row[3], object_value=row[4],
        statement=row[5], confidence=row[6], valid_from=row[7], valid_to=row[8],
        recorded_at=row[9], status=row[10], conflict_group=row[11],
    )  # fmt: skip


def _entity(row: tuple, facts: list[FactView] | None = None) -> EntityView:
    return EntityView(
        id=row[0], kind=row[1], canonical_name=row[2], aliases=list(row[3]), summary=row[4],
        attributes=row[5], importance=row[6], merged_into=row[7], facts=facts or [],
    )  # fmt: skip


async def facts_touching(
    conn: AsyncConnection, entity_ids: Iterable[UUID], as_of: datetime | None
) -> list[FactView]:
    ids = list(entity_ids)
    if not ids:
        return []
    clause, params = valid_clause(as_of)
    cur = await conn.execute(
        f"SELECT {FACT_COLS} FROM facts WHERE (subject_id = ANY(%s) OR object_id = ANY(%s)) "
        f"AND {clause} ORDER BY valid_from, id",
        [ids, ids, *params],
    )
    return [_fact(r) for r in await cur.fetchall()]


async def expand(
    conn: AsyncConnection, seeds: Iterable[UUID], depth: int, as_of: datetime | None
) -> dict[UUID, int]:
    """{entity_id: hops from the nearest seed}, seeds at 0, up to `depth` hops."""
    hops = {s: 0 for s in seeds}
    frontier = set(hops)
    for d in range(1, min(depth, MAX_DEPTH) + 1):
        nxt: set[UUID] = set()
        for f in await facts_touching(conn, frontier, as_of):
            for e in (f.subject_id, f.object_id):
                if e is not None and e not in hops:
                    hops[e] = d
                    nxt.add(e)
        if not nxt:
            break
        frontier = nxt
    return hops


async def neighbors(
    conn: AsyncConnection, entity_id: UUID, depth: int = 1, as_of: datetime | None = None
) -> GraphView:
    hops = await expand(conn, [entity_id], max(depth, 0), as_of)
    facts = [
        f
        for f in await facts_touching(conn, hops, as_of)
        if f.subject_id in hops and (f.object_id is None or f.object_id in hops)
    ]
    cur = await conn.execute(
        f"SELECT {ENTITY_COLS} FROM entities WHERE id = ANY(%s) ORDER BY canonical_name, id",
        (list(hops),),
    )
    entities = [_entity(r) for r in await cur.fetchall()]
    return GraphView(root_id=entity_id, depth=depth, as_of=as_of, entities=entities, facts=facts)


async def find_entity(conn: AsyncConnection, name_or_id: str | UUID) -> UUID | None:
    if isinstance(name_or_id, UUID):
        cur = await conn.execute("SELECT id FROM entities WHERE id = %s", (name_or_id,))
    else:
        try:
            return await find_entity(conn, UUID(str(name_or_id)))
        except ValueError:
            pass
        folded = fold(str(name_or_id).strip())
        cur = await conn.execute(
            "SELECT id FROM entities WHERE name_folded = %s OR %s = ANY(aliases_folded) "
            "ORDER BY (merged_into IS NULL) DESC, importance DESC, created_at LIMIT 1",
            (folded, folded),
        )
    row = await cur.fetchone()
    return row[0] if row else None


async def entity(tenant: TenantArchive, name_or_id: str | UUID) -> EntityView | None:
    """An entity by id, name or alias, with its current facts as subject."""
    async with tenant.pool.connection() as conn:
        eid = await find_entity(conn, name_or_id)
        if eid is None:
            return None
        cur = await conn.execute(f"SELECT {ENTITY_COLS} FROM entities WHERE id = %s", (eid,))
        row = await cur.fetchone()
        clause, params = valid_clause(None)
        cur = await conn.execute(
            f"SELECT {FACT_COLS} FROM facts WHERE subject_id = %s AND {clause} "
            "ORDER BY predicate, valid_from",
            [eid, *params],
        )
        return _entity(row, [_fact(r) for r in await cur.fetchall()])


async def tenant_neighbors(
    tenant: TenantArchive, entity_id: UUID, depth: int = 1, as_of: datetime | None = None
) -> GraphView:
    async with tenant.pool.connection() as conn:
        return await neighbors(conn, entity_id, depth, as_of)
