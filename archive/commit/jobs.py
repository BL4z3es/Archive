"""`commit` job handler and a small drain loop for library use (tests, evals).

The HTTP service's worker (T-016) claims jobs of every kind; `drain` exists so
the library, the eval harness and tests can process commits without it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from psycopg import AsyncConnection

from archive.commit import pipeline
from archive.config import Settings, get_settings
from archive.contracts import CommitResult, Embedder, Extractor
from archive.errors import ValidationFailed
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive

log = logging.getLogger("archive.commit.jobs")


async def handle_commit(
    conn: AsyncConnection,
    payload: dict[str, Any],
    *,
    embedder: Embedder | None = None,
    extractor: Extractor | None = None,
    settings: Settings | None = None,
) -> CommitResult:
    settings = settings or get_settings()
    if embedder is None:
        from archive.embed import load

        embedder = load(settings)
    return await pipeline.run(conn, payload, embedder, extractor, settings)


async def run_job(tenant: TenantArchive, conn: AsyncConnection, job: jobs.Job) -> None:
    """Run one claimed commit job and record its outcome."""
    try:
        result = await handle_commit(
            conn,
            job.payload,
            embedder=tenant.embedder,
            extractor=tenant.extractor,
            settings=tenant.settings,
        )
    except ValidationFailed as exc:
        if not await jobs.fail(conn, job.id, job.lease_token, exc, retry=False):
            log.warning("job %s: lease lost, failure not recorded", job.id)
        return
    except Exception as exc:
        if not await jobs.fail(conn, job.id, job.lease_token, exc, retry=True):
            log.warning("job %s: lease lost, failure not recorded", job.id)
        return
    if not await jobs.complete(conn, job.id, job.lease_token, result.model_dump(mode="json")):
        log.warning("job %s: lease lost, result discarded", job.id)


async def drain(tenant: TenantArchive, limit: int | None = None) -> int:
    """Process queued commit jobs until none are left (or `limit`); return how many ran."""
    ran = 0
    async with tenant.pool.connection() as conn:
        while limit is None or ran < limit:
            job = await jobs.claim(conn, ["commit"], tenant.settings.job_lease_seconds)
            if job is None:
                break
            await run_job(tenant, conn, job)
            ran += 1
    return ran
