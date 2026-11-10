from __future__ import annotations

import asyncio
import sys
import time
from datetime import UTC, datetime

import httpx
import pytest

from archive import Archive
from archive.api.app import create_app
from archive.contracts import Learning, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.store import jobs
from archive.worker import Worker, next_run, schedule_due

TOKEN = "t0ken"
NOW = datetime.now(UTC)


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


@pytest.fixture
async def app_client(test_settings, archive):
    settings = test_settings.model_copy(update={"service_tokens": f"other,{TOKEN}"})
    app = create_app(settings, archive=archive, workers=0)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://a.test"
        ) as c:
            yield c


AUTH = {"Authorization": f"Bearer {TOKEN}"}


async def test_health_needs_no_auth_and_leaks_nothing(app_client):
    r = await app_client.get("/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"status", "db", "embedder_id", "commit"} and body["db"] == "ok"


async def test_auth_required_everywhere_else(app_client):
    for path in ("/v1/persons/p/working-sets/x", "/v1/persons/p/consolidation/latest"):
        assert (await app_client.get(path)).status_code == 401
        bad = await app_client.get(path, headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401 and bad.json()["error"] == "unauthorized"


async def test_no_tokens_configured_refuses_all(test_settings, archive):
    app = create_app(
        test_settings.model_copy(update={"service_tokens": ""}), archive=archive, workers=0
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://a"
        ) as c:
            r = await c.post("/v1/persons/p/signals", headers={"Authorization": "Bearer "},
                             json={"kind": "re_ask", "occurred_at": NOW.isoformat()})  # fmt: skip
            assert r.status_code == 401


async def test_validation_error_does_not_echo_input(app_client):
    secret = "my-private-memory-content"
    r = await app_client.post(
        "/v1/persons/p/episodes", headers=AUTH,
        json={"occurred_at": "not-a-date", "source": "fax", "actor": "u", "content": secret},
    )  # fmt: skip
    assert r.status_code == 422 and r.json()["error"] == "validation_failed"
    assert secret not in r.text and "not-a-date" not in r.text


async def test_rehydrate_and_forget_routes_are_live(app_client):
    await app_client.post("/v1/persons/p/signals", headers=AUTH,
                          json={"kind": "re_ask", "occurred_at": NOW.isoformat()})  # fmt: skip
    r = await app_client.post("/v1/persons/p/rehydrate", headers=AUTH,
                              json={"task_id": "t", "token_budget": 100})  # fmt: skip
    assert r.status_code == 404 and r.json()["error"] == "working_set_not_found"  # T-014 built
    forget = {"memory_ids": [], "text_match": "Kars", "confirmed": True}
    r = await app_client.post("/v1/persons/p/forget", headers=AUTH, json=forget)
    assert r.status_code == 202 and r.json()["kind"] == "forget"  # T-019 built
    r = await app_client.post(
        "/v1/persons/p/forget", headers=AUTH, json={**forget, "text_match": "x"}
    )
    assert r.status_code == 422 and r.json()["error"] == "validation_failed"  # too short
    r = await app_client.post(
        "/v1/persons/p/forget", headers=AUTH, json={**forget, "confirmed": False}
    )
    assert r.status_code == 409 and r.json()["error"] == "not_confirmed"


async def test_entity_and_unknown_job_404(app_client):
    await app_client.post("/v1/persons/p/signals", headers=AUTH,
                          json={"kind": "re_ask", "occurred_at": NOW.isoformat()})  # fmt: skip
    r = await app_client.get("/v1/persons/p/entities", params={"name": "nobody"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"] == "not_found"
    r = await app_client.get("/v1/persons/p/entities/nobody", headers=AUTH)
    assert r.status_code == 422 and "?name=" in r.json()["message"]  # ids only (ADR-0011)
    r = await app_client.get(
        "/v1/persons/p/jobs/00000000-0000-0000-0000-000000000000", headers=AUTH
    )
    assert r.status_code == 404 and r.json()["error"] == "job_not_found"


async def test_worker_sweep_commits_and_delivers_outbox(archive, caplog):
    brain = await archive.for_person("worker-sweep")
    acc = await brain.commit(VerifiedOutcome(
        outcome_id="w1", verified_by="user", occurred_at=NOW, summary="s",
        learnings=[Learning(statement="Ece likes tea.", subject="Ece", predicate="likes",
                            object="tea")]))  # fmt: skip
    caplog.set_level("INFO", logger="archive.events")
    totals = await Worker(archive).sweep()
    assert totals["jobs"] >= 1 and totals["events"] >= 1
    assert (await brain.commit_status(acc.job_id)).status == "done"
    lines = [r.getMessage() for r in caplog.records if r.name == "archive.events"]
    assert any('"type": "memory.committed"' in line for line in lines)
    assert all("Ece likes tea" not in line for line in lines)  # ids only
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT count(*) FROM outbox_events WHERE delivered_at IS NULL")
        assert (await cur.fetchone())[0] == 0


async def test_killed_worker_job_resumes_after_lease_and_commits_once(archive):
    brain = await archive.for_person("worker-kill")
    acc = await brain.commit(VerifiedOutcome(
        outcome_id="k1", verified_by="user", occurred_at=NOW, summary="kill test",
        learnings=[Learning(statement="Mert lives in Bursa.", subject="Mert",
                            predicate="lives_in", object="Bursa")]))  # fmt: skip
    async with brain.pool.connection() as c:
        dead = await jobs.claim(c, ["commit"], 60)  # a worker took it, then died
        assert dead and dead.id == acc.job_id
        assert (await Worker(archive).sweep_tenant("worker-kill"))["jobs"] == 0  # still leased
        await c.execute("UPDATE jobs SET lease_until = now() - interval '1 s' WHERE id = %s",
                        (dead.id,))  # fmt: skip
    assert (await Worker(archive).sweep_tenant("worker-kill"))["jobs"] == 1
    status = await brain.commit_status(acc.job_id)
    assert status.status == "done"
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT count(*) FROM provenance WHERE outcome_id = 'k1'")
        assert (await cur.fetchone())[0] == 1
        cur = await c.execute("SELECT attempts FROM jobs WHERE id = %s", (acc.job_id,))
        assert (await cur.fetchone())[0] == 2


async def test_scheduler_enqueues_once_per_day(archive):
    brain = await archive.for_person("sched")
    async with brain.pool.connection() as c:
        assert await schedule_due(c, archive.settings) == []  # created, not due yet
        await c.execute("UPDATE schedules SET next_run_at = now() - interval '1 minute'")
        [day] = await schedule_due(c, archive.settings)
        assert await schedule_due(c, archive.settings) == []  # moved to the next day
        cur = await c.execute("SELECT next_run_at > now(), last_run_at IS NOT NULL FROM schedules")
        assert await cur.fetchone() == (True, True)
        cur = await c.execute("SELECT kind, dedupe_key FROM jobs")
        assert await cur.fetchall() == [("consolidate", f"nightly:{day.isoformat()}")]
    await Worker(archive).sweep_tenant("sched")  # runs the real consolidation (T-018)
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT status, result FROM jobs")
        [(status, result)] = await cur.fetchall()
        assert status == "done" and "run_id" in result and "stats" in result


def test_next_run_dst_and_timezone():
    from datetime import time as t

    after = datetime(2026, 11, 7, 1, 0, tzinfo=UTC)  # 04:00 in Istanbul (UTC+3)
    assert next_run(t(3, 30), "Europe/Istanbul", after) == datetime(2026, 11, 8, 0, 30, tzinfo=UTC)
    before = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)  # 03:00 Istanbul
    assert next_run(t(3, 30), "Europe/Istanbul", before) == datetime(2026, 11, 7, 0, 30, tzinfo=UTC)
    berlin = next_run(t(3, 30), "Europe/Berlin", datetime(2026, 3, 28, 12, tzinfo=UTC))
    assert berlin == datetime(2026, 3, 29, 1, 30, tzinfo=UTC)  # after the DST switch (CEST)


async def test_graceful_shutdown_releases_or_finishes(test_settings, archive):
    settings = test_settings.model_copy(update={"service_tokens": TOKEN})
    app = create_app(settings, archive=archive, workers=2)
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.2)  # workers start sweeping
    # leaving the context stopped both workers without errors


def test_uvicorn_factory_starts_and_health_ok(test_settings, tmp_path):
    import os
    import socket
    import subprocess

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "ARCHIVE_DB_PREFIX": test_settings.db_prefix, "ARCHIVE_WORKERS": "0",
           "ARCHIVE_SERVICE_TOKENS": TOKEN}  # fmt: skip
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "archive.api.app:create_app", "--factory",
         "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )  # fmt: skip
    try:
        deadline = time.monotonic() + 20
        while True:
            try:
                r = httpx.get(f"http://127.0.0.1:{port}/v1/health", timeout=1)
                break
            except httpx.HTTPError:
                if time.monotonic() > deadline or proc.poll() is not None:
                    raise
                time.sleep(0.2)
        assert r.status_code == 200 and r.json()["status"] == "ok"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


async def test_invalid_request_provisions_nothing(app_client, archive):
    r = await app_client.post("/v1/persons/never-made/recall", headers=AUTH, json={"bogus": 1})
    assert r.status_code == 422
    assert await archive.router.tenant("never-made") is None


async def test_auth_checked_before_body_and_no_openapi(app_client):
    r = await app_client.post("/v1/persons/p/recall", content=b"{not json",
                              headers={"Content-Type": "application/json"})  # fmt: skip
    assert r.status_code == 401
    assert (await app_client.get("/openapi.json")).status_code == 404


def test_next_run_fall_back_fold():
    from datetime import time as t

    after = datetime(2026, 10, 25, 1, 15, tzinfo=UTC)  # Berlin falls back at 01:00 UTC
    assert next_run(t(2, 30), "Europe/Berlin", after) > after


async def test_schedule_follows_config_change(archive):
    brain = await archive.for_person("sched-change")
    async with brain.pool.connection() as c:
        await schedule_due(c, archive.settings)
        changed = archive.settings.model_copy(update={"consolidate_at": "05:45"})
        await schedule_due(c, changed)
        cur = await c.execute("SELECT local_time::text FROM schedules")
        assert (await cur.fetchone())[0] == "05:45:00"


async def test_request_log_has_the_route_template_never_the_path(app_client, caplog):
    """T-029 follow-up: method, template and status; person and task ids stay out."""
    import logging

    with caplog.at_level(logging.INFO, logger="archive.api"):
        await app_client.get("/v1/persons/ayse-secret/working-sets/task-secret", headers=AUTH)
    lines = [r.getMessage() for r in caplog.records if r.name == "archive.api"]
    assert any("GET /v1/persons/{pid}/working-sets/{task_id}" in line for line in lines), lines
    assert not any("ayse-secret" in line or "task-secret" in line for line in lines)
