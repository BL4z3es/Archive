"""The tenant's job queue: `jobs` table, claimed with FOR UPDATE SKIP LOCKED.

- `enqueue` is idempotent per (kind, dedupe_key): the second call returns the first job's id.
- `claim` takes the oldest queued job, or a running job whose lease expired
  (its worker died), and leases it for `lease_seconds`.
- A job is attempted at most MAX_ATTEMPTS times; after that it is `failed`,
  whether it failed loudly (`fail`) or its worker vanished (lease expiry).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

MAX_ATTEMPTS = 5


@dataclass
class Job:
    id: UUID
    kind: str
    dedupe_key: str | None
    payload: dict[str, Any]
    status: str
    attempts: int
    lease_until: datetime | None
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    updated_at: datetime


COLUMNS = (
    "id, kind, dedupe_key, payload, status, attempts, lease_until, result, error, "
    "created_at, updated_at"
)

INSERT = """
INSERT INTO jobs (kind, dedupe_key, payload) VALUES (%s, %s, %s)
ON CONFLICT (kind, dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING
RETURNING id
"""

EXPIRE_EXHAUSTED = """
UPDATE jobs SET status = 'failed', lease_until = NULL, updated_at = now(),
       error = coalesce(error, 'lease expired after the last attempt')
WHERE status = 'running' AND lease_until < now() AND attempts >= %s AND kind = ANY(%s)
"""

CLAIM = f"""
UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = now(),
       lease_until = now() + make_interval(secs => %s)
WHERE id = (
  SELECT id FROM jobs
  WHERE kind = ANY(%s) AND attempts < %s
    AND (status = 'queued' OR (status = 'running' AND lease_until < now()))
  ORDER BY created_at, id
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
RETURNING {COLUMNS}
"""


async def enqueue_or_get(
    conn: AsyncConnection,
    kind: str,
    payload: dict[str, Any],
    dedupe_key: str | None = None,
) -> tuple[UUID, bool]:
    """(job id, created). `created` is False when (kind, dedupe_key) already had a job."""
    cur = await conn.execute(INSERT, (kind, dedupe_key, Jsonb(payload)))
    row = await cur.fetchone()
    if row:
        return row[0], True
    cur = await conn.execute(
        "SELECT id FROM jobs WHERE kind = %s AND dedupe_key = %s", (kind, dedupe_key)
    )
    existing = await cur.fetchone()
    assert existing is not None  # the conflict proves it exists
    return existing[0], False


async def enqueue(
    conn: AsyncConnection,
    kind: str,
    payload: dict[str, Any],
    dedupe_key: str | None = None,
) -> UUID:
    job_id, _ = await enqueue_or_get(conn, kind, payload, dedupe_key)
    return job_id


async def claim(conn: AsyncConnection, kinds: Sequence[str], lease_seconds: float) -> Job | None:
    """Lease the next runnable job of one of `kinds`, or None."""
    kinds = list(kinds)
    async with conn.transaction():
        await conn.execute(EXPIRE_EXHAUSTED, (MAX_ATTEMPTS, kinds))
        cur = conn.cursor(row_factory=class_row(Job))
        await cur.execute(CLAIM, (lease_seconds, kinds, MAX_ATTEMPTS))
        return await cur.fetchone()


async def complete(conn: AsyncConnection, job_id: UUID, result: dict[str, Any]) -> None:
    """Mark a running job done. A job no longer running (finished elsewhere) is left alone."""
    await conn.execute(
        "UPDATE jobs SET status = 'done', result = %s, error = NULL, lease_until = NULL, "
        "updated_at = now() WHERE id = %s AND status = 'running'",
        (Jsonb(result), job_id),
    )


async def fail(conn: AsyncConnection, job_id: UUID, error: str, retry: bool) -> None:
    """Record a failure; requeue it if `retry` and attempts remain, else mark it failed."""
    await conn.execute(
        """
        UPDATE jobs SET error = %s, lease_until = NULL, updated_at = now(),
               status = CASE WHEN %s AND attempts < %s THEN 'queued' ELSE 'failed' END
        WHERE id = %s AND status = 'running'
        """,
        (error[:2000], retry, MAX_ATTEMPTS, job_id),
    )


async def release(conn: AsyncConnection, job_id: UUID) -> None:
    """Give a leased job back unfinished (graceful shutdown): it does not count as an attempt."""
    await conn.execute(
        "UPDATE jobs SET status = 'queued', lease_until = NULL, updated_at = now(), "
        "attempts = greatest(attempts - 1, 0) WHERE id = %s AND status = 'running'",
        (job_id,),
    )


async def extend_lease(conn: AsyncConnection, job_id: UUID, lease_seconds: float) -> None:
    await conn.execute(
        "UPDATE jobs SET lease_until = now() + make_interval(secs => %s), updated_at = now() "
        "WHERE id = %s AND status = 'running'",
        (lease_seconds, job_id),
    )


async def get(conn: AsyncConnection, job_id: UUID) -> Job | None:
    cur = conn.cursor(row_factory=class_row(Job))
    await cur.execute(f"SELECT {COLUMNS} FROM jobs WHERE id = %s", (job_id,))
    return await cur.fetchone()
