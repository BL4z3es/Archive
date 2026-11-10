"""Short-term memory: one working set per task (ARCHITECTURE §6).

- Token budget enforced on every add: the lowest-score unpinned items are
  evicted first (oldest first on ties); if pinned items alone exceed the
  budget the add is refused with BudgetExceeded and nothing changes.
- Expiry is lazy: an expired set behaves as closed. Re-opening a closed or
  expired task starts it empty.
- Isolation: a task sees only its own items, plus (read-only) the pinned
  items of its `parent_task_id`, and only while that parent is open and
  unexpired: a closed or expired parent contributes nothing. Inherited items
  never count toward the child's `tokens_used` or its eviction.
- Inline notes are scratch, not memories (they never auto-promote, ADR-0005);
  they are scrubbed like everything stored (R9).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from archive.commit.scrubber import scrub
from archive.contracts import (
    RecallResult,
    TokenCounter,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetItem,
    WorkingSetOpen,
)
from archive.errors import BudgetExceeded, ValidationFailed, WorkingSetNotFound
from archive.tokens import CharEstimateCounter

if TYPE_CHECKING:
    from archive.core import TenantArchive

OPEN_CLAUSE = "closed_at IS NULL AND expires_at > now()"

ITEMS = """
SELECT i.id, i.memory_id, i.inline_text, coalesce(m.text, i.inline_text), i.pinned, i.score,
       i.tokens, i.added_at
FROM working_set_items i LEFT JOIN memories m ON m.id = i.memory_id
WHERE i.task_id = %s {pinned}
ORDER BY i.pinned DESC, i.score DESC, i.added_at, i.id
"""

# Same rows, but only if the owning working set is itself open (parent pins).
PARENT_PINS = ITEMS.format(
    pinned="AND i.pinned AND EXISTS (SELECT 1 FROM working_sets p WHERE p.task_id = i.task_id "
    "AND p.closed_at IS NULL AND p.expires_at > now())"
)


@dataclass
class Item:
    id: UUID
    pinned: bool
    score: float
    tokens: int
    added_at: datetime


def plan_eviction(items: list[Item], budget: int) -> list[UUID]:
    """Ids to evict so the total fits `budget`; BudgetExceeded if pinned alone do not fit."""
    pinned = sum(i.tokens for i in items if i.pinned)
    if pinned > budget:
        raise BudgetExceeded(f"pinned items need {pinned} tokens, budget is {budget}")
    total = sum(i.tokens for i in items)
    evict: list[UUID] = []
    for item in sorted((i for i in items if not i.pinned), key=lambda i: (i.score, i.added_at)):
        if total <= budget:
            break
        evict.append(item.id)
        total -= item.tokens
    return evict


def _counter(tenant: TenantArchive) -> TokenCounter:
    return tenant.counter or CharEstimateCounter()


async def _lock_open(conn: AsyncConnection, task_id: str) -> tuple[int, str | None]:
    cur = await conn.execute(
        f"SELECT token_budget, parent_task_id FROM working_sets "
        f"WHERE task_id = %s AND {OPEN_CLAUSE} FOR UPDATE",
        (task_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise WorkingSetNotFound("unknown, closed or expired task")
    return row[0], row[1]


async def _read(conn: AsyncConnection, task_id: str) -> WorkingSet:
    cur = await conn.execute(
        f"SELECT goal, state, token_budget, parent_task_id FROM working_sets "
        f"WHERE task_id = %s AND {OPEN_CLAUSE}",
        (task_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise WorkingSetNotFound("unknown, closed or expired task")
    goal, state, budget, parent = row
    cur = await conn.execute(ITEMS.format(pinned=""), (task_id,))
    own = [WorkingSetItem(id=r[0], memory_id=r[1], inline_text=r[2], text=r[3] or "",
                          pinned=r[4], score=r[5], tokens=r[6], added_at=r[7])
           for r in await cur.fetchall()]  # fmt: skip
    inherited: list[WorkingSetItem] = []
    if parent is not None:
        cur = await conn.execute(PARENT_PINS, (parent,))
        inherited = [WorkingSetItem(id=r[0], memory_id=r[1], inline_text=r[2], text=r[3] or "",
                                    pinned=r[4], score=r[5], tokens=r[6], added_at=r[7],
                                    inherited_from=parent)
                     for r in await cur.fetchall()]  # fmt: skip
    return WorkingSet(
        task_id=task_id,
        goal=goal,
        state=state,
        token_budget=budget,
        tokens_used=sum(i.tokens for i in own),
        items=own + inherited,
    )


async def open(tenant: TenantArchive, request: WorkingSetOpen) -> WorkingSet:  # noqa: A001
    goal, _ = scrub(request.goal)
    async with tenant.pool.connection() as conn, conn.transaction():
        if request.parent_task_id is not None:
            cur = await conn.execute(
                f"SELECT 1 FROM working_sets WHERE task_id = %s AND {OPEN_CLAUSE}",
                (request.parent_task_id,),
            )
            if await cur.fetchone() is None:
                raise WorkingSetNotFound("parent task is unknown, closed or expired")
        cur = await conn.execute(
            f"SELECT {OPEN_CLAUSE} FROM working_sets WHERE task_id = %s FOR UPDATE",
            (request.task_id,),
        )
        existing = await cur.fetchone()
        if existing and existing[0]:
            return await _read(conn, request.task_id)  # already open: idempotent
        if existing:  # closed or expired: start again, empty
            await conn.execute(
                "DELETE FROM working_set_items WHERE task_id = %s", (request.task_id,)
            )
            await conn.execute(
                "UPDATE working_sets SET parent_task_id = %s, goal = %s, state = %s, "
                "token_budget = %s, opened_at = now(), closed_at = NULL, "
                "expires_at = now() + make_interval(secs => %s) WHERE task_id = %s",
                (request.parent_task_id, goal, Jsonb({}), request.token_budget,
                 request.ttl_seconds, request.task_id),
            )  # fmt: skip
        else:
            await conn.execute(
                "INSERT INTO working_sets "
                "(task_id, parent_task_id, goal, token_budget, expires_at) "
                "VALUES (%s, %s, %s, %s, now() + make_interval(secs => %s))",
                (request.task_id, request.parent_task_id, goal, request.token_budget,
                 request.ttl_seconds),
            )  # fmt: skip
        return await _read(conn, request.task_id)


async def _evict_to_budget(conn: AsyncConnection, task_id: str, budget: int) -> None:
    cur = await conn.execute(
        "SELECT id, pinned, score, tokens, added_at FROM working_set_items WHERE task_id = %s",
        (task_id,),
    )
    items = [Item(*r) for r in await cur.fetchall()]
    evict = plan_eviction(items, budget)  # raises BudgetExceeded: the transaction rolls back
    if evict:
        await conn.execute("DELETE FROM working_set_items WHERE id = ANY(%s)", (evict,))


async def _add_item(
    conn: AsyncConnection, counter: TokenCounter, task_id: str, item: WorkingSetAdd
) -> None:
    if item.memory_id is not None:
        cur = await conn.execute("SELECT text FROM memories WHERE id = %s", (item.memory_id,))
        row = await cur.fetchone()
        if row is None:
            raise ValidationFailed("memory_id does not exist")
        await conn.execute(
            "INSERT INTO working_set_items (task_id, memory_id, pinned, score, tokens) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (task_id, memory_id) WHERE memory_id IS NOT NULL DO UPDATE SET "
            "pinned = working_set_items.pinned OR EXCLUDED.pinned, "
            "score = greatest(working_set_items.score, EXCLUDED.score)",
            (task_id, item.memory_id, item.pinned, item.score, counter.count(row[0])),
        )
    else:
        text, _ = scrub(item.inline_text or "")
        await conn.execute(
            "INSERT INTO working_set_items (task_id, inline_text, pinned, score, tokens) "
            "VALUES (%s, %s, %s, %s, %s)",
            (task_id, text, item.pinned, item.score, counter.count(text)),
        )


async def add(tenant: TenantArchive, task_id: str, item: WorkingSetAdd) -> WorkingSet:
    async with tenant.pool.connection() as conn, conn.transaction():
        budget, _ = await _lock_open(conn, task_id)
        await _add_item(conn, _counter(tenant), task_id, item)
        await _evict_to_budget(conn, task_id, budget)
        return await _read(conn, task_id)


async def add_recalled(tenant: TenantArchive, task_id: str, result: RecallResult) -> WorkingSet:
    """Place recalled memories in the task's working set (recall with `task_id`)."""
    async with tenant.pool.connection() as conn, conn.transaction():
        budget, _ = await _lock_open(conn, task_id)
        counter = _counter(tenant)
        for m in result.memories:
            await _add_item(conn, counter, task_id, WorkingSetAdd(memory_id=m.id, score=m.score))
        await _evict_to_budget(conn, task_id, budget)
        return await _read(conn, task_id)


async def get(tenant: TenantArchive, task_id: str) -> WorkingSet:
    async with tenant.pool.connection() as conn:
        return await _read(conn, task_id)


async def close(tenant: TenantArchive, task_id: str) -> None:
    async with tenant.pool.connection() as conn:
        cur = await conn.execute(
            f"UPDATE working_sets SET closed_at = now() WHERE task_id = %s AND {OPEN_CLAUSE} "
            "RETURNING 1",
            (task_id,),
        )
        if await cur.fetchone() is None:
            raise WorkingSetNotFound("unknown, closed or expired task")
