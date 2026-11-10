"""Job worker and nightly scheduler: `python -m archive.worker` (ADR-0009, ARCHITECTURE §9).

One sweep visits every active tenant, one at a time (never two tenant
databases in one query, R4):
1. scheduler: create the tenant's `schedules` row if missing; if it is due,
   enqueue one `consolidate` job (dedupe key = the local date) and move
   `next_run_at` to the next `ARCHIVE_CONSOLIDATE_AT` in `ARCHIVE_TIMEZONE`;
2. jobs: claim and run at most `per_tenant` jobs (so one backlog cannot
   starve other people);
3. outbox: deliver pending events to the EventSink.

Handlers: `commit` (T-011), `reembed` (T-007), `consolidate` (T-018, a logged
no-op until it lands), `forget` (T-019; left queued until it lands, never
reported done without deleting anything). A job whose worker dies is
re-claimed after its lease expires. On shutdown, in-flight jobs finish; a job
interrupted by cancellation is released without counting as an attempt.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg import AsyncConnection

from archive.api.outbox import LogSink, dispatch
from archive.config import Settings, get_settings
from archive.contracts import EventSink
from archive.core import Archive, TenantArchive, load
from archive.store import jobs

log = logging.getLogger("archive.worker")


def next_run(local_time: time, tz: str, after: datetime) -> datetime:
    """The first `local_time` in `tz` strictly after `after` (UTC result)."""
    zone = ZoneInfo(tz)
    local_after = after.astimezone(zone)
    candidate = datetime.combine(local_after.date(), local_time, tzinfo=zone)
    if candidate.astimezone(UTC) <= after.astimezone(UTC):  # compare in UTC: DST folds
        candidate = datetime.combine(
            local_after.date() + timedelta(days=1), local_time, tzinfo=zone
        )
    return candidate.astimezone(UTC)


def parse_local_time(value: str) -> time:
    hh, mm = value.strip().split(":")
    return time(int(hh), int(mm))


async def schedule_due(conn: AsyncConnection, settings: Settings) -> list[date]:
    """Ensure the consolidate schedule exists; enqueue it if due. Returns local dates enqueued."""
    at = parse_local_time(settings.consolidate_at)
    now = datetime.now(UTC)
    await conn.execute(
        "INSERT INTO schedules (kind, local_time, timezone, next_run_at) "
        "VALUES ('consolidate', %s, %s, %s) ON CONFLICT (kind) DO UPDATE "
        "SET local_time = EXCLUDED.local_time, timezone = EXCLUDED.timezone, "
        "next_run_at = EXCLUDED.next_run_at "
        "WHERE (schedules.local_time, schedules.timezone) "
        "IS DISTINCT FROM (EXCLUDED.local_time, EXCLUDED.timezone)",  # config changes apply
        (at, settings.timezone, next_run(at, settings.timezone, now)),
    )
    enqueued: list[date] = []
    async with conn.transaction():
        cur = await conn.execute(
            "SELECT local_time, timezone, next_run_at FROM schedules "
            "WHERE kind = 'consolidate' AND next_run_at <= now() FOR UPDATE SKIP LOCKED"
        )
        row = await cur.fetchone()
        if row is None:
            return enqueued
        local_time, tz, due = row
        local_date = due.astimezone(ZoneInfo(tz)).date()
        await jobs.enqueue(conn, "consolidate", {"scheduled_for": due.isoformat()},
                           dedupe_key=f"nightly:{local_date.isoformat()}")  # fmt: skip
        await conn.execute(
            "UPDATE schedules SET last_run_at = now(), next_run_at = %s WHERE kind = 'consolidate'",
            (next_run(local_time, tz, max(due, now)),),
        )
        enqueued.append(local_date)
    return enqueued


def available_kinds() -> list[str]:
    kinds = ["commit", "reembed", "consolidate"]
    try:
        load("archive.forget.jobs", "handle", "T-019")
        kinds.append("forget")
    except NotImplementedError:
        pass
    return kinds


async def run_job(tenant: TenantArchive, conn: AsyncConnection, job: jobs.Job) -> None:
    if job.kind == "commit":
        from archive.commit.jobs import run_job as run_commit

        await run_commit(tenant, conn, job)
        return
    try:
        if job.kind == "reembed":
            from archive.embed.jobs import handle_reembed

            result = await handle_reembed(conn, job.payload, tenant.embedder)
        elif job.kind == "consolidate":
            try:
                handle = load("archive.consolidate.jobs", "handle", "T-018")
            except NotImplementedError:
                log.info("consolidate job %s: no-op until T-018", job.id)
                result = {"noop": "T-018"}
            else:
                report = await handle(conn, job.payload, tenant=tenant)
                result = report.model_dump(mode="json") if hasattr(report, "model_dump") else report
        else:  # forget
            handle = load("archive.forget.jobs", "handle", "T-019")
            result = await handle(conn, job.payload, tenant=tenant)
    except Exception as exc:
        if not await jobs.fail(conn, job.id, job.lease_token, exc, retry=True):
            log.warning("job %s: lease lost, failure not recorded", job.id)
        return
    if not await jobs.complete(conn, job.id, job.lease_token, result):
        log.warning("job %s: lease lost, result discarded", job.id)


class Worker:
    def __init__(
        self, archive: Archive, sink: EventSink | None = None, per_tenant: int = 5
    ) -> None:
        self.archive = archive
        self.settings = archive.settings
        self.sink = sink
        self.per_tenant = per_tenant
        self.stopping = asyncio.Event()

    async def sweep_tenant(self, person_id: str) -> dict[str, int]:
        try:
            return await self._sweep_tenant(person_id)
        finally:  # idle connections of swept tenants must not pile up (H-4)
            with contextlib.suppress(Exception):
                await self.archive.router.release(person_id)

    async def _sweep_tenant(self, person_id: str) -> dict[str, int]:
        tenant = await self.archive.for_person(person_id)
        done = 0
        async with tenant.pool.connection() as conn:
            await schedule_due(conn, self.settings)
            kinds = available_kinds()
            while done < self.per_tenant and not self.stopping.is_set():
                job = await jobs.claim(conn, kinds, self.settings.job_lease_seconds)
                if job is None:
                    break
                try:
                    await run_job(tenant, conn, job)
                except asyncio.CancelledError:
                    with contextlib.suppress(Exception):
                        await asyncio.shield(jobs.release(conn, job.id, job.lease_token))
                    raise
                done += 1
        sink = self.sink or LogSink(self.archive.router.db_name_for(person_id))
        delivered = await dispatch(tenant, sink)
        return {"jobs": done, "events": delivered}

    async def sweep(self) -> dict[str, int]:
        totals = {"jobs": 0, "events": 0}
        for t in await self.archive.router.tenants("active"):
            if self.stopping.is_set():
                break
            try:
                stats = await self.sweep_tenant(t.person_id)
            except Exception as exc:  # one tenant's failure never stops the others
                log.warning("sweep of %s failed: %s", t.db_name, type(exc).__name__)
                continue
            for k, v in stats.items():
                totals[k] += v
        return totals

    async def run_forever(self, idle_seconds: float = 1.0) -> None:
        while not self.stopping.is_set():
            totals = await self.sweep()
            if totals["jobs"] == 0 and totals["events"] == 0:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.stopping.wait(), idle_seconds)

    def stop(self) -> None:
        self.stopping.set()


async def amain(settings: Settings) -> int:
    archive = await Archive.connect(settings)
    worker = Worker(archive)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, worker.stop)
    try:
        await worker.run_forever()
    finally:
        await archive.close()
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    return asyncio.run(amain(get_settings()))


if __name__ == "__main__":
    sys.exit(main())
