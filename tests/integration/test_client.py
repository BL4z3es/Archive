"""T-017: ArchiveClient against the in-process HTTP app (real dev cluster).

Same fixtures as tests/contract/conftest.py: a fresh Archive, the FastAPI app
over httpx.ASGITransport, commit jobs drained by the test (workers=0). The
client is the real archive.client.ArchiveClient, so these cases pin the SDK's
mapping of every method, error body and 404-to-None conversion end to end.

Skipped automatically when the dev cluster is unreachable (tests/conftest.py).
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from archive import Archive
from archive.api.app import create_app
from archive.client import ArchiveClient, JobNotFound, Unauthorized
from archive.commit.jobs import drain
from archive.commit.service import JobNotFound as LibraryJobNotFound
from archive.consolidate.jobs import handle
from archive.contracts import (
    CommitStatus,
    ConsolidateRequest,
    EpisodeIn,
    FeedbackSignalIn,
    ForgetRequest,
    JobStatus,
    Learning,
    RecallQuery,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.embed import FakeEmbedder
from archive.errors import BudgetExceeded, NotConfirmed, WorkingSetNotFound

TOKEN = "client-test-token"
NOW = datetime.now(UTC)


def outcome(oid: str, city: str) -> VerifiedOutcome:
    return VerifiedOutcome(
        outcome_id=oid, verified_by="user", occurred_at=NOW, summary=f"Deniz moved to {city}",
        learnings=[Learning(statement=f"Deniz lives in {city}.", subject="Deniz",
                            predicate="lives_in", object=city)],
    )  # fmt: skip


@pytest.fixture
async def archive(test_settings) -> AsyncIterator[Archive]:
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


@pytest.fixture
async def client(test_settings, archive) -> AsyncIterator[tuple[ArchiveClient, Archive]]:
    settings = test_settings.model_copy(update={"service_tokens": TOKEN})
    app = create_app(settings, archive=archive, workers=0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with ArchiveClient(
            "http://archive.test", TOKEN, transport=transport, retry_backoff=0
        ) as c:  # fmt: skip
            yield c, archive


@pytest.fixture
async def brain(client) -> AsyncIterator[tuple]:
    c, archive = client
    pid = f"client-{secrets.token_hex(3)}"
    tenant = await archive.for_person(pid)  # for draining commit jobs
    yield c.for_person(pid), tenant


async def test_episode_commit_status_recall(brain):
    s, tenant = brain
    ref = await s.log_episode(EpisodeIn(occurred_at=NOW, source="user", actor="user", content="x"))
    assert ref.id
    acc = await s.commit(outcome("o1", "Ankara"))
    assert (await s.commit(outcome("o1", "Ankara"))).duplicate is True
    await drain(tenant)
    status = await s.commit_status(acc.job_id)
    assert status.status == "done" and len(status.result.created_memory_ids) == 2
    job = await s.job_status(acc.job_id)  # a commit job answers CommitStatus (API.md)
    assert isinstance(job, CommitStatus) and job.status == "done"
    await s.commit(outcome("o2", "İzmir"))
    await drain(tenant)
    r = await s.recall(RecallQuery(text="where does Deniz live", k=5))
    texts = [m.text for m in r.memories]
    assert "Deniz lives in İzmir." in texts and "Deniz lives in Ankara." not in texts


async def test_working_set_flow_and_errors(brain):
    s, _ = brain
    ws = await s.open_working_set(WorkingSetOpen(task_id="t", token_budget=5))
    assert ws.task_id == "t" and ws.items == []
    ws = await s.add_to_working_set("t", WorkingSetAdd(inline_text="kısa not", pinned=True))
    assert [i.text for i in ws.items] == ["kısa not"]
    with pytest.raises(BudgetExceeded):
        await s.add_to_working_set("t", WorkingSetAdd(inline_text="x" * 60, pinned=True))
    await s.close_working_set("t")
    with pytest.raises(WorkingSetNotFound):
        await s.get_working_set("t")


async def test_signal(brain):
    s, _ = brain
    ref = await s.signal(FeedbackSignalIn(kind="re_ask", occurred_at=NOW))
    assert ref.id and ref.warnings == []


async def test_entity_none_and_neighbors(brain):
    s, _ = brain
    assert await s.entity("Kim Nadir") is None
    ref = await s.commit(outcome("o3", "Bursa"))
    await drain(brain[1])
    status = await s.commit_status(ref.job_id)
    assert status.status == "done" and status.result.created_fact_ids
    view = await s.entity("Deniz")
    assert view is not None and view.facts
    graph = await s.neighbors(view.id, depth=1)
    assert graph.root_id == view.id and view.id in {e.id for e in graph.entities}


async def test_consolidate_then_latest_report(brain):
    s, tenant = brain
    assert await s.latest_consolidation() is None  # 404 not_found -> None
    ref = await s.consolidate(ConsolidateRequest())
    assert ref.kind == "consolidate" and ref.duplicate is False
    job = await s.job_status(ref.job_id)
    assert isinstance(job, JobStatus) and job.kind == "consolidate" and job.status == "queued"
    async with tenant.pool.connection() as conn:
        await handle(conn, {}, tenant=tenant)
    report = await s.latest_consolidation()
    assert report is not None and report.finished_at is not None
    with pytest.raises(JobNotFound, match="not a commit job"):  # as the library
        await s.commit_status(ref.job_id)
    with pytest.raises(LibraryJobNotFound, match="not a commit job"):  # a different class
        await tenant.commit_status(ref.job_id)


async def test_forget_enqueues_and_refuses_unconfirmed(brain):
    s, _ = brain
    ref = await s.forget(ForgetRequest(text_match="Ankara", confirmed=True))
    assert ref.kind == "forget" and ref.status == "queued"
    with pytest.raises(NotConfirmed):
        await s.forget(ForgetRequest(memory_ids=[uuid4()], confirmed=False))


async def test_export_subgraph_has_no_http_route(brain):
    """API.md lists `export_subgraph` in the library table only; no HTTP route exists."""
    s, _ = brain
    with pytest.raises(NotImplementedError, match="T-019"):
        await s.export_subgraph([uuid4()], 1)


async def test_commit_status_of_unknown_job_raises_job_not_found(brain):
    s, _ = brain
    with pytest.raises(JobNotFound):
        await s.commit_status(uuid4())
    with pytest.raises(JobNotFound):
        await s.job_status(uuid4())


async def test_bad_token_maps_to_unauthorized(test_settings, archive):
    settings = test_settings.model_copy(update={"service_tokens": TOKEN})
    app = create_app(settings, archive=archive, workers=0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with ArchiveClient(
            "http://archive.test", "wrong-token", transport=transport, retry_backoff=0
        ) as c:  # fmt: skip
            with pytest.raises(Unauthorized):
                await c.for_person("p").recall(RecallQuery(text="x"))


async def test_person_path_is_encoded(client):
    """Person ids with reserved characters still route (client percent-encodes; no 404).

    A slash inside a person id cannot route (Starlette decodes %2F before path
    matching, so the server would 404); spaces and non-ASCII names must work.
    """
    c, archive = client
    pid = "client İstanbul, with space"
    tenant = await archive.for_person(pid)
    s = c.for_person(pid)
    ref = await s.log_episode(EpisodeIn(occurred_at=NOW, source="user", actor="user", content="x"))
    assert ref.id
    await drain(tenant)
