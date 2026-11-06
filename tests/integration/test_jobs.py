from __future__ import annotations

import asyncio

from psycopg import AsyncConnection

from archive.store import jobs


async def _conns(settings, db, n):
    return [await AsyncConnection.connect(settings.dsn(db), autocommit=True) for _ in range(n)]


async def test_enqueue_dedupes_per_kind(tenant_conn):
    a, created = await jobs.enqueue_or_get(tenant_conn, "commit", {"x": 1}, "o1")
    b, again = await jobs.enqueue_or_get(tenant_conn, "commit", {"x": 2}, "o1")
    c = await jobs.enqueue(tenant_conn, "forget", {}, "o1")
    d = await jobs.enqueue(tenant_conn, "commit", {})
    e = await jobs.enqueue(tenant_conn, "commit", {})
    assert a == b and created and not again
    assert len({a, c, d, e}) == 4


async def test_claim_complete_and_fail(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {"n": 1})
    job = await jobs.claim(c, ["commit"], 30)
    assert job and job.id == jid and job.status == "running" and job.attempts == 1
    assert job.payload == {"n": 1}
    assert await jobs.claim(c, ["commit"], 30) is None  # leased
    await jobs.fail(c, jid, "transient", retry=True)
    assert (await jobs.get(c, jid)).status == "queued"
    job = await jobs.claim(c, ["commit"], 30)
    await jobs.complete(c, job.id, {"ok": True})
    done = await jobs.get(c, jid)
    assert done.status == "done" and done.result == {"ok": True} and done.attempts == 2
    assert await jobs.claim(c, ["commit", "forget"], 30) is None


async def test_claim_filters_kinds(tenant_conn):
    await jobs.enqueue(tenant_conn, "forget", {})
    assert await jobs.claim(tenant_conn, ["commit"], 30) is None
    assert (await jobs.claim(tenant_conn, ["forget"], 30)).kind == "forget"


async def test_concurrent_claims_never_share_a_job(test_settings, fresh_db, tenant_conn):
    for i in range(20):
        await jobs.enqueue(tenant_conn, "commit", {"i": i})
    conns = await _conns(test_settings, fresh_db, 8)
    try:

        async def drain(conn):
            got = []
            while job := await jobs.claim(conn, ["commit"], 60):
                got.append(job.id)
            return got

        results = await asyncio.gather(*(drain(c) for c in conns))
        flat = [j for r in results for j in r]
        assert len(flat) == 20 and len(set(flat)) == 20
    finally:
        for c in conns:
            await c.close()


async def test_lease_expiry_requeues_then_fails_after_max_attempts(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        job = await jobs.claim(c, ["commit"], 30)
        assert job and job.id == jid and job.attempts == attempt
        await c.execute(
            "UPDATE jobs SET lease_until = now() - interval '1 s' WHERE id = %s", (jid,)
        )
    assert await jobs.claim(c, ["commit"], 30) is None
    final = await jobs.get(c, jid)
    assert final.status == "failed" and "lease expired" in final.error


async def test_fail_without_retry_and_attempt_cap(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    await jobs.claim(c, ["commit"], 30)
    await jobs.fail(c, jid, "bad input", retry=False)
    assert (await jobs.get(c, jid)).status == "failed"
    jid2 = await jobs.enqueue(c, "commit", {})
    for _ in range(jobs.MAX_ATTEMPTS):
        await jobs.claim(c, ["commit"], 30)
        await jobs.fail(c, jid2, "again", retry=True)
    assert (await jobs.get(c, jid2)).status == "failed"


async def test_release_does_not_count_an_attempt(tenant_conn):
    jid = await jobs.enqueue(tenant_conn, "commit", {})
    await jobs.claim(tenant_conn, ["commit"], 30)
    await jobs.release(tenant_conn, jid)
    job = await jobs.get(tenant_conn, jid)
    assert job.status == "queued" and job.attempts == 0
