"""DATA_MODEL.md invariants I1 to I9, checked against one tenant database.

`check_invariants(conn)` returns the ids of violated invariants, sorted.
`explain_invariants(conn)` returns {id: [up to 5 offending row descriptions]}.

Interpretations (recorded here so tests and reviewers agree):
- I3 applies to `active` and `superseded` rows; a `retracted` row is exempt
  (retraction is neither supersession nor still-true).
- I5 applies once an embedder is active; with none registered there is nothing to check.
- I6: exactly one `self` entity, except that an empty tenant (no entities at
  all, i.e. migrated but not yet provisioned) passes.
- I7 and I9 need `archive.commit.scrubber` and `archive.graph.casefold`; while
  those modules do not exist they are skipped, not reported.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable

from psycopg import AsyncConnection, sql

Check = Callable[[AsyncConnection], Awaitable[list[str]]]
LIMIT = 5

I1 = """
SELECT 'fact ' || f.id FROM facts f LEFT JOIN provenance p ON p.id = f.provenance_id
WHERE p.id IS NULL
UNION ALL
SELECT 'memory ' || m.id FROM memories m LEFT JOIN provenance p ON p.id = m.provenance_id
WHERE p.id IS NULL
LIMIT 5
"""

I2 = """
SELECT f.subject_id || ' ' || f.predicate || ' x' || count(*)
FROM facts f JOIN predicates p ON p.name = f.predicate AND p.functional
WHERE f.status = 'active' AND f.valid_to IS NULL
GROUP BY f.subject_id, f.predicate HAVING count(*) > 1
LIMIT 5
"""

I3 = """
SELECT t || ' ' || id FROM (
  SELECT 'fact' AS t, id, status, superseded_by, valid_to FROM facts
  UNION ALL
  SELECT 'memory', id, status, superseded_by, valid_to FROM memories
) r
WHERE status <> 'retracted'
  AND NOT ((superseded_by IS NOT NULL) = (status = 'superseded')
       AND (status = 'superseded') = (valid_to IS NOT NULL))
LIMIT 5
"""

I4 = """
SELECT 'memory ' || m.id FROM memories m LEFT JOIN facts f ON f.id = m.fact_id
WHERE m.kind = 'semantic' AND (m.fact_id IS NULL OR f.status IS DISTINCT FROM m.status)
LIMIT 5
"""

I6 = """
SELECT 'self entities: ' || count(*) FILTER (WHERE kind = 'self')
FROM entities
HAVING count(*) > 0 AND count(*) FILTER (WHERE kind = 'self') <> 1
"""

I8 = """
SELECT 'event ' || id FROM outbox_events
WHERE jsonb_path_exists(payload, 'lax $.**.text')
   OR jsonb_path_exists(payload, 'lax $.**.content')
   OR jsonb_path_exists(payload, 'lax $.**.statement')
LIMIT 5
"""

# table, id column, text columns (scrubbed content), I7 and I9
CONTENT_COLUMNS = {
    "episodes": ["content"],
    "facts": ["statement"],
    "memories": ["text"],
    "entities": ["canonical_name", "summary"],
    "working_set_items": ["inline_text"],
    "working_sets": ["goal"],
    "consolidation_runs": ["report"],
}
KEYS = {"working_sets": "task_id"}  # tables whose key is not `id`
FOLDED = [
    ("episodes", "content", "content_folded"),
    ("memories", "text", "text_folded"),
    ("entities", "canonical_name", "name_folded"),
]


def _optional(module: str, name: str):
    try:
        return getattr(importlib.import_module(module), name, None)
    except ModuleNotFoundError:
        return None


async def _rows(conn: AsyncConnection, query: str) -> list[str]:
    cur = await conn.execute(query)
    return [r[0] for r in await cur.fetchall()]


async def _i5(conn: AsyncConnection) -> list[str]:
    cur = await conn.execute("SELECT table_name FROM embedders WHERE active")
    row = await cur.fetchone()
    if not row:
        return []
    q = sql.SQL(
        "SELECT 'memory ' || m.id FROM memories m LEFT JOIN {} e ON e.memory_id = m.id "
        "WHERE m.status = 'active' AND e.memory_id IS NULL LIMIT 5"
    ).format(sql.Identifier(row[0]))
    cur = await conn.execute(q)
    return [r[0] for r in await cur.fetchall()]


async def _i7(conn: AsyncConnection) -> list[str]:
    scrub = _optional("archive.commit.scrubber", "scrub")
    if scrub is None:
        return []
    bad: list[str] = []
    for table, columns in CONTENT_COLUMNS.items():
        key = KEYS.get(table, "id")
        for col in columns:
            q = sql.SQL("SELECT {}::text, {} FROM {} WHERE {} IS NOT NULL").format(
                sql.Identifier(key), sql.Identifier(col), sql.Identifier(table), sql.Identifier(col)
            )
            cur = await conn.execute(q)
            async for rid, text in cur:
                if scrub(text)[1] > 0:
                    bad.append(f"{table}.{col} {rid}")
                    if len(bad) >= LIMIT:
                        return bad
    cur = await conn.execute("SELECT id::text, unnest(aliases) FROM entities")
    async for rid, alias in cur:
        if scrub(alias)[1] > 0:
            bad.append(f"entities.aliases {rid}")
    return bad[:LIMIT]


async def _i9(conn: AsyncConnection) -> list[str]:
    fold = _optional("archive.graph.casefold", "fold")
    if fold is None:
        return []
    bad: list[str] = []
    for table, src, folded in FOLDED:
        q = sql.SQL("SELECT id::text, {}, {} FROM {}").format(
            sql.Identifier(src), sql.Identifier(folded), sql.Identifier(table)
        )
        cur = await conn.execute(q)
        async for rid, text, got in cur:
            if fold(text) != got:
                bad.append(f"{table}.{folded} {rid}")
    cur = await conn.execute("SELECT id::text, aliases, aliases_folded FROM entities")
    async for rid, aliases, folded in cur:
        if [fold(a) for a in aliases] != list(folded):
            bad.append(f"entities.aliases_folded {rid}")
    return bad[:LIMIT]


def _sql(query: str) -> Check:
    async def run(conn: AsyncConnection) -> list[str]:
        return await _rows(conn, query)

    return run


CHECKS: dict[str, Check] = {
    "I1": _sql(I1),
    "I2": _sql(I2),
    "I3": _sql(I3),
    "I4": _sql(I4),
    "I5": _i5,
    "I6": _sql(I6),
    "I7": _i7,
    "I8": _sql(I8),
    "I9": _i9,
}


async def explain_invariants(conn: AsyncConnection) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for name, check in CHECKS.items():
        rows = await check(conn)
        if rows:
            found[name] = rows
    return found


async def check_invariants(conn: AsyncConnection) -> list[str]:
    return sorted(await explain_invariants(conn))
