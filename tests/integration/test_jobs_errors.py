"""H-10: a job's stored error (and `GET /jobs/{id}`) never carries row content."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from archive import Archive
from archive.api.app import create_app
from archive.contracts import Learning, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.worker import Worker

TOKEN = "t0ken"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECRET = "Ayşe secret note"


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


@pytest.fixture
async def app_client(test_settings, archive):
    app = create_app(
        test_settings.model_copy(update={"service_tokens": TOKEN}), archive=archive, workers=0
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://a.test"
        ) as c:
            yield c


async def test_psycopg_detail_never_reaches_jobs_error_or_the_api(archive, app_client, monkeypatch):
    async def violate(conn, payload, **kw):
        await conn.execute("CREATE TEMP TABLE IF NOT EXISTS t (name text PRIMARY KEY)")
        await conn.execute("INSERT INTO t VALUES (%s) ON CONFLICT DO NOTHING", (SECRET,))
        await conn.execute("INSERT INTO t VALUES (%s)", (SECRET,))  # DETAIL quotes SECRET

    monkeypatch.setattr("archive.commit.jobs.handle_commit", violate)
    brain = await archive.for_person("err-detail")
    acc = await brain.commit(
        VerifiedOutcome(
            outcome_id="e1",
            verified_by="user",
            occurred_at=datetime.now(UTC),
            summary="s",
            learnings=[
                Learning(statement="Ece likes tea.", subject="Ece", predicate="likes", object="tea")
            ],
        )  # fmt: skip
    )
    await Worker(archive).sweep_tenant("err-detail")
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT error FROM jobs WHERE id = %s", (acc.job_id,))
        (stored,) = await cur.fetchone()
    assert stored and stored.startswith("UniqueViolation") and "23505" in stored
    assert "secret" not in stored and "DETAIL" not in stored and "Key (" not in stored
    r = await app_client.get(f"/v1/persons/err-detail/jobs/{acc.job_id}", headers=AUTH)
    assert r.status_code == 200 and r.json()["error"] == stored
    assert "secret" not in r.text and "DETAIL" not in r.text
