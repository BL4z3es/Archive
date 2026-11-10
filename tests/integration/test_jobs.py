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
    assert await jobs.fail(c, jid, job.lease_token, "transient", retry=True)
    assert (await jobs.get(c, jid)).status == "queued"
    job = await jobs.claim(c, ["commit"], 30)
    assert await jobs.complete(c, job.id, job.lease_token, {"ok": True})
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
    job = await jobs.claim(c, ["commit"], 30)
    await jobs.fail(c, jid, job.lease_token, "bad input", retry=False)
    assert (await jobs.get(c, jid)).status == "failed"
    jid2 = await jobs.enqueue(c, "commit", {})
    for _ in range(jobs.MAX_ATTEMPTS):
        job = await jobs.claim(c, ["commit"], 30)
        await jobs.fail(c, jid2, job.lease_token, "again", retry=True)
    assert (await jobs.get(c, jid2)).status == "failed"


async def test_release_does_not_count_an_attempt(tenant_conn):
    jid = await jobs.enqueue(tenant_conn, "commit", {})
    job = await jobs.claim(tenant_conn, ["commit"], 30)
    assert await jobs.release(tenant_conn, jid, job.lease_token)
    job = await jobs.get(tenant_conn, jid)
    assert job.status == "queued" and job.attempts == 0


async def _expire(conn, jid):
    await conn.execute("UPDATE jobs SET lease_until = now() - interval '1 s' WHERE id = %s", (jid,))


async def test_claim_sets_a_fresh_token_each_time(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    first = await jobs.claim(c, ["commit"], 30)
    await _expire(c, jid)
    second = await jobs.claim(c, ["commit"], 30)
    assert first.lease_token and second.lease_token and first.lease_token != second.lease_token


async def test_stale_worker_cannot_complete_a_reclaimed_job(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    first = await jobs.claim(c, ["commit"], 30)
    await _expire(c, jid)
    second = await jobs.claim(c, ["commit"], 30)
    assert second.id == jid
    assert await jobs.complete(c, jid, first.lease_token, {"who": "first"}) is False
    running = await jobs.get(c, jid)
    assert running.status == "running" and running.result is None
    assert await jobs.complete(c, jid, second.lease_token, {"who": "second"}) is True
    done = await jobs.get(c, jid)
    assert done.status == "done" and done.result == {"who": "second"}
    assert await jobs.complete(c, jid, second.lease_token, {"who": "again"}) is False


async def test_stale_worker_cannot_fail_release_or_extend(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    first = await jobs.claim(c, ["commit"], 30)
    await _expire(c, jid)
    second = await jobs.claim(c, ["commit"], 30)
    assert await jobs.fail(c, jid, first.lease_token, "late", retry=False) is False
    assert await jobs.release(c, jid, first.lease_token) is False
    assert await jobs.extend_lease(c, jid, first.lease_token, 600) is False
    job = await jobs.get(c, jid)
    assert job.status == "running" and job.error is None and job.attempts == 2
    assert job.lease_token == second.lease_token and job.lease_until == second.lease_until
    assert await jobs.extend_lease(c, jid, second.lease_token, 600) is True
    assert await jobs.fail(c, jid, second.lease_token, "real", retry=False) is True
    assert (await jobs.get(c, jid)).status == "failed"


async def test_stale_worker_fail_does_not_requeue_over_the_new_holder(tenant_conn):
    c = tenant_conn
    jid = await jobs.enqueue(c, "commit", {})
    first = await jobs.claim(c, ["commit"], 30)
    await _expire(c, jid)
    await jobs.claim(c, ["commit"], 30)
    await jobs.fail(c, jid, first.lease_token, "late", retry=True)  # would have requeued it
    assert await jobs.claim(c, ["commit"], 30) is None  # still leased to the second worker


def _pg_error_with_detail(conn_kwargs=None):
    import psycopg

    return psycopg.errors.UniqueViolation(
        'duplicate key value violates unique constraint "t_pkey"\n'
        "DETAIL:  Key (name)=(Ayse secret note) already exists."
    )


async def test_error_text_has_no_row_values(tenant_conn):
    import psycopg

    c = tenant_conn
    await c.execute("CREATE TEMP TABLE t (name text PRIMARY KEY)")
    await c.execute("INSERT INTO t VALUES ('Ayşe secret note')")
    try:
        await c.execute("INSERT INTO t VALUES ('Ayşe secret note')")
    except psycopg.Error as exc:
        assert "Ayşe secret note" in str(exc)  # the premise: str(exc) leaks the value
        real = exc
    jid = await jobs.enqueue(c, "commit", {"text": "payload secret"})
    job = await jobs.claim(c, ["commit"], 30)
    await jobs.fail(c, jid, job.lease_token, real, retry=False)
    stored = (await jobs.get(c, jid)).error
    assert stored.startswith("UniqueViolation") and "23505" in stored and "t_pkey" in stored
    assert "secret" not in stored and "DETAIL" not in stored


def test_clean_error_strings_and_cap():
    leaky = _pg_error_with_detail()
    assert "secret" not in jobs.clean_error(leaky)
    text = jobs.clean_error(
        'boom\nDETAIL:  Key (x)=(secret) bad\nCONTEXT:  SQL statement "INSERT ... secret"'
    )
    assert text == "boom"
    assert "secret" not in jobs.clean_error(RuntimeError("bad\nDETAIL:  Key (x)=(secret)"))
    assert jobs.clean_error(RuntimeError("x" * 5000)) == "RuntimeError: " + "x" * (
        jobs.ERROR_MAX_CHARS - len("RuntimeError: ")
    )
    assert len(jobs.clean_error("y" * 5000)) == jobs.ERROR_MAX_CHARS


def test_clean_error_pydantic_drops_input_values():
    from pydantic import BaseModel

    class M(BaseModel):
        n: int

    try:
        M(n="private text")
    except Exception as exc:
        assert "private text" in str(exc)
        stored = jobs.clean_error(exc)
    assert "private" not in stored and stored.startswith("ValidationError")
