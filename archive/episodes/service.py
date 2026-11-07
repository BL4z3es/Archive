"""Append-only episode log (ADR-0005): raw evidence, never retrieved as knowledge.

Content and metadata are scrubbed (R9) before storage; `content_folded` is
written with `fold` (R15). Episodes are never updated or deleted, except by
`forget` (T-019).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from archive.commit.scrubber import scrub, scrub_value
from archive.contracts import EpisodeIn, EpisodeRef
from archive.graph.casefold import fold
from archive.store import outbox

if TYPE_CHECKING:
    from archive.core import TenantArchive


@dataclass
class Episode:
    id: UUID
    occurred_at: datetime
    recorded_at: datetime
    source: str
    actor: str
    task_id: str | None
    content: str
    metadata: dict[str, Any]


COLS = "id, occurred_at, recorded_at, source, actor, task_id, content, metadata"

INSERT = """
INSERT INTO episodes (occurred_at, source, actor, task_id, content, content_folded, metadata)
VALUES (%s, %s, %s, %s, %s, %s, %s)
RETURNING id, recorded_at
"""


async def log_episode(tenant: TenantArchive, episode: EpisodeIn) -> EpisodeRef:
    content, _ = scrub(episode.content)
    metadata, _ = scrub_value(episode.metadata)
    actor, _ = scrub(episode.actor)
    async with tenant.pool.connection() as conn, conn.transaction():
        cur = await conn.execute(
            INSERT,
            (
                episode.occurred_at,
                episode.source,
                actor,
                episode.task_id,
                content,
                fold(content),
                Jsonb(metadata),
            ),
        )
        episode_id, recorded_at = await cur.fetchone()
        await outbox.emit(conn, "episode.logged", {"episode_id": episode_id})
    return EpisodeRef(id=episode_id, recorded_at=recorded_at)


async def get_many(tenant: TenantArchive, ids: Sequence[UUID]) -> list[Episode]:
    """Episodes with these ids, oldest first; unknown ids are skipped."""
    if not ids:
        return []
    async with tenant.pool.connection() as conn:
        cur = conn.cursor(row_factory=class_row(Episode))
        await cur.execute(
            f"SELECT {COLS} FROM episodes WHERE id = ANY(%s) ORDER BY occurred_at, id",
            (list(ids),),
        )
        return await cur.fetchall()


async def recent_for_task(tenant: TenantArchive, task_id: str, limit: int = 20) -> list[Episode]:
    """The task's latest `limit` episodes, newest first."""
    async with tenant.pool.connection() as conn:
        cur = conn.cursor(row_factory=class_row(Episode))
        await cur.execute(
            f"SELECT {COLS} FROM episodes WHERE task_id = %s "
            "ORDER BY occurred_at DESC, recorded_at DESC, id DESC LIMIT %s",
            (task_id, limit),
        )
        return await cur.fetchall()
