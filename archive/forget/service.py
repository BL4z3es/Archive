"""`forget` entry point behind TenantArchive (API.md): accept fast, delete async (R16).

`forget` is the only hard delete in Archive (RULES R5). It refuses anything
that is not `confirmed=True` with `NotConfirmed`, then enqueues one `forget`
job (no dedupe key: every confirmed request runs) and returns its JobRef.
A `text_match` shorter than 3 folded characters is refused with
`ValidationFailed` (it would match too much). The job payload is the
ForgetRequest as JSON (its `text_match` is redacted once the forget runs);
`archive.forget.jobs.handle` performs the deletion in one transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from archive.contracts import ForgetRequest, JobRef
from archive.errors import NotConfirmed, ValidationFailed
from archive.forget.core import MIN_TEXT_MATCH, needle_of
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


async def forget(tenant: TenantArchive, request: ForgetRequest) -> JobRef:
    if not request.confirmed:
        raise NotConfirmed("forget requires confirmed=True (authorization gate)")
    if request.text_match is not None and len(needle_of(request.text_match)) < MIN_TEXT_MATCH:
        raise ValidationFailed(f"text_match must be at least {MIN_TEXT_MATCH} characters")
    payload = request.model_dump(mode="json")
    async with tenant.pool.connection() as conn:
        job_id, created = await jobs.enqueue_or_get(conn, "forget", payload, dedupe_key=None)
    return JobRef(job_id=job_id, kind="forget", status="queued", duplicate=not created)
