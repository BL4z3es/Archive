"""`forget` entry point behind TenantArchive (API.md): accept fast, delete async (R16).

`forget` is the only hard delete in Archive (RULES R5). It refuses anything
that is not `confirmed=True` with `NotConfirmed`, then enqueues one `forget`
job (no dedupe key: every confirmed request runs) and returns its JobRef.
The job payload is the ForgetRequest as JSON; `archive.forget.jobs.handle`
performs the deletion in one transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from archive.contracts import ForgetRequest, JobRef
from archive.errors import NotConfirmed
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


async def forget(tenant: TenantArchive, request: ForgetRequest) -> JobRef:
    if not request.confirmed:
        raise NotConfirmed("forget requires confirmed=True (authorization gate)")
    payload = request.model_dump(mode="json")
    async with tenant.pool.connection() as conn:
        job_id, created = await jobs.enqueue_or_get(conn, "forget", payload, dedupe_key=None)
    return JobRef(job_id=job_id, kind="forget", status="queued", duplicate=not created)
