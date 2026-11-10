"""Commit entry points behind TenantArchive (API.md): accept fast, process async (R16).

`commit` validates, scrubs (so the job payload never holds a secret, R9) and
enqueues one job per `outcome_id` (the idempotency key); it never runs the
pipeline itself. The scrub runs in a worker thread (H-1): a large text must not
stall the event loop, and with it every other request.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import UUID

from archive.commit.pipeline import scrub_outcome
from archive.contracts import CommitAccepted, CommitResult, CommitStatus, JobStatus, VerifiedOutcome
from archive.errors import JobNotFound
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


__all__ = ["JobNotFound", "commit", "job_status", "status"]  # JobNotFound: moved to archive.errors


async def commit(tenant: TenantArchive, outcome: VerifiedOutcome) -> CommitAccepted:
    clean, redactions = await asyncio.to_thread(scrub_outcome, outcome)
    payload = {"outcome": clean.model_dump(mode="json"), "redactions": redactions}
    async with tenant.pool.connection() as conn:
        job_id, created = await jobs.enqueue_or_get(conn, "commit", payload, outcome.outcome_id)
    return CommitAccepted(job_id=job_id, duplicate=not created)


async def _job(tenant: TenantArchive, job_id: UUID) -> jobs.Job:
    async with tenant.pool.connection() as conn:
        job = await jobs.get(conn, job_id)
    if job is None:
        raise JobNotFound("unknown job id")
    return job


async def status(tenant: TenantArchive, job_id: UUID) -> CommitStatus:
    job = await _job(tenant, job_id)
    if job.kind != "commit":
        raise JobNotFound("not a commit job")
    result = (
        CommitResult.model_validate(job.result) if job.status == "done" and job.result else None
    )
    return CommitStatus(job_id=job.id, status=job.status, result=result, error=job.error)


async def job_status(tenant: TenantArchive, job_id: UUID) -> JobStatus:
    job = await _job(tenant, job_id)
    return JobStatus(
        job_id=job.id,
        kind=job.kind,
        status=job.status,
        attempts=job.attempts,
        result=job.result,
        error=job.error,
    )
