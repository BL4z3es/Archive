"""Implicit feedback signals (ARCHITECTURE §8): logged for free, acted on nightly (T-018).

Append-only. Unknown memory ids are dropped from the stored row and reported
as a warning in the SignalRef; they never fail the call (the orchestrator
must not block on Archive, R16). The payload is scrubbed like everything
stored (R9). Archive stores and reports signals; it does not decide what to
do with feedback (that is the Strategy Manager, CONTEXT non-goals).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from archive.commit.scrubber import scrub_value
from archive.contracts import FeedbackSignalIn, SignalRef

if TYPE_CHECKING:
    from archive.core import TenantArchive


@dataclass
class Signal:
    id: UUID
    kind: str
    occurred_at: datetime
    task_id: str | None
    memory_ids: list[UUID]
    payload: dict[str, Any]
    processed_at: datetime | None


COLS = "id, kind, occurred_at, task_id, memory_ids, payload, processed_at"


async def signal(tenant: TenantArchive, sig: FeedbackSignalIn) -> SignalRef:
    payload, _ = scrub_value(sig.payload)
    async with tenant.pool.connection() as conn, conn.transaction():
        known: list[UUID] = []
        if sig.memory_ids:
            cur = await conn.execute(
                "SELECT id FROM memories WHERE id = ANY(%s)", (list(sig.memory_ids),)
            )
            found = {r[0] for r in await cur.fetchall()}
            known = [m for m in dict.fromkeys(sig.memory_ids) if m in found]
        unknown = [m for m in dict.fromkeys(sig.memory_ids) if m not in set(known)]
        cur = await conn.execute(
            "INSERT INTO feedback_signals (kind, occurred_at, task_id, memory_ids, payload) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (sig.kind, sig.occurred_at, sig.task_id, known, Jsonb(payload)),
        )
        signal_id = (await cur.fetchone())[0]
    warnings = [f"unknown memory id ignored: {m}" for m in unknown]
    return SignalRef(id=signal_id, warnings=warnings)


async def unprocessed(conn: AsyncConnection, limit: int = 1000) -> list[Signal]:
    """Signals not yet applied by consolidation, oldest first."""
    cur = conn.cursor(row_factory=class_row(Signal))
    await cur.execute(
        f"SELECT {COLS} FROM feedback_signals WHERE processed_at IS NULL "
        "ORDER BY occurred_at, id LIMIT %s",
        (limit,),
    )
    return await cur.fetchall()


async def mark_processed(conn: AsyncConnection, ids: Sequence[UUID]) -> int:
    """Stamp `processed_at`; the only column a signal row ever changes. Returns rows marked."""
    if not ids:
        return 0
    cur = await conn.execute(
        "UPDATE feedback_signals SET processed_at = now() "
        "WHERE id = ANY(%s) AND processed_at IS NULL",
        (list(ids),),
    )
    return cur.rowcount
