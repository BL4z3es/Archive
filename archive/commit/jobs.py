"""`commit` job handler and a small drain loop for library use (tests, evals).

The HTTP service's worker (T-016) claims jobs of every kind; `drain` exists so
the library, the eval harness and tests can process commits without it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from psycopg import AsyncConnection

from archive.commit import pipeline
from archive.config import Settings, get_settings
from archive.contracts import CommitResult, Embedder, Extractor
from archive.errors import ValidationFailed
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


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
        await jobs.fail(conn, job.id, f"ValidationFailed: {exc.message}", retry=False)
        return
    except Exception as exc:
        await jobs.fail(conn, job.id, f"{type(exc).__name__}: {str(exc)[:500]}", retry=True)
        return
    await jobs.complete(conn, job.id, result.model_dump(mode="json"))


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
