"""`forget` entry point behind TenantArchive (API.md): accept fast, delete async (R16).

`forget` is the only hard delete in Archive (RULES R5). It refuses anything
that is not `confirmed=True` with `NotConfirmed`, then enqueues one `forget`
job (no dedupe key: every confirmed request runs) and returns its JobRef.
A `text_match` the policy refuses (shorter than `forget.min_chars` folded
characters, only `forget.stopwords`, or hitting more than
`forget.max_memories_per_text_match` memories; ADR-0011) is refused with
`ValidationFailed` (it would match too much). The job payload is the
ForgetRequest as JSON (its `text_match` is redacted once the forget runs);
`archive.forget.jobs.handle` performs the deletion in one transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from archive.contracts import ForgetRequest, JobRef
from archive.errors import NotConfirmed
from archive.forget import core
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


async def forget(tenant: TenantArchive, request: ForgetRequest) -> JobRef:
    if not request.confirmed:
        raise NotConfirmed("forget requires confirmed=True (authorization gate)")
    payload = request.model_dump(mode="json")
    async with tenant.pool.connection() as conn:
        if request.text_match is not None:
            rules = await core.load_rules(tenant.settings)
            core.check_needle(request.text_match, rules)
            needle = core.needle_of(request.text_match)
            pattern = core.word_pattern(needle, rules.whole_words)
            core.check_memory_cap(
                len(await core.text_matched_memories(conn, needle, pattern)), rules
            )
        job_id, created = await jobs.enqueue_or_get(conn, "forget", payload, dedupe_key=None)
    return JobRef(job_id=job_id, kind="forget", status="queued", duplicate=not created)
