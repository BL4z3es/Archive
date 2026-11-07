"""Consolidation entry points behind TenantArchive (API.md): enqueue, and read the latest report."""

from __future__ import annotations

from typing import TYPE_CHECKING

from archive.consolidate.jobs import _report_row
from archive.contracts import ConsolidateRequest, ConsolidationReport, JobRef
from archive.store import jobs

if TYPE_CHECKING:
    from archive.core import TenantArchive


async def consolidate(tenant: TenantArchive, request: ConsolidateRequest) -> JobRef:
    """Enqueue one consolidation job; the same explicit window is enqueued once."""
    payload = request.model_dump(mode="json", exclude_none=True)
    key = None
    if request.window_from and request.window_to:
        key = f"window:{request.window_from.isoformat()}:{request.window_to.isoformat()}"
    async with tenant.pool.connection() as conn:
        job_id, created = await jobs.enqueue_or_get(conn, "consolidate", payload, key)
    return JobRef(job_id=job_id, kind="consolidate", duplicate=not created)


async def latest(tenant: TenantArchive) -> ConsolidationReport | None:
    async with tenant.pool.connection() as conn:
        return await _report_row(conn, "finished_at IS NOT NULL", ())
