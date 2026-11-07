"""Outbox dispatcher (ADR-0006): deliver undelivered events to an EventSink, at least once.

Events are claimed with FOR UPDATE SKIP LOCKED inside one transaction per
batch and marked `delivered_at` only after the sink accepted them, so a crash
redelivers (consumers dedupe on event id). The default sink writes JSON
lines to the `archive.events` logger. Payloads hold ids and counts only (I8).
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from archive.contracts import EventSink, OutboxEvent

if TYPE_CHECKING:
    from archive.core import TenantArchive

log = logging.getLogger("archive.events")

CLAIM = """
SELECT id, type, payload, created_at FROM outbox_events
WHERE delivered_at IS NULL ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED
"""


class LogSink:
    """Default sink: one JSON line per event on the `archive.events` logger."""

    def __init__(self, tenant_label: str = "") -> None:
        self.tenant_label = tenant_label

    async def deliver(self, events: list[OutboxEvent]) -> None:
        for e in events:
            log.info(
                json.dumps(
                    {"id": e.id, "type": e.type, "payload": e.payload, "tenant": self.tenant_label,
                     "created_at": e.created_at.isoformat()},
                    sort_keys=True,
                )
            )  # fmt: skip


async def dispatch(tenant: TenantArchive, sink: EventSink, batch: int = 100) -> int:
    """Deliver up to `batch` events of one tenant; return how many."""
    async with tenant.pool.connection() as conn, conn.transaction():
        cur = await conn.execute(CLAIM, (batch,))
        rows = await cur.fetchall()
        if not rows:
            return 0
        events = [OutboxEvent(id=r[0], type=r[1], payload=r[2], created_at=r[3]) for r in rows]
        await sink.deliver(events)
        await conn.execute(
            "UPDATE outbox_events SET delivered_at = now() WHERE id = ANY(%s)",
            ([e.id for e in events],),
        )
        return len(events)
