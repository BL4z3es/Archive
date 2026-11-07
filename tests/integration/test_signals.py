from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import FeedbackSignalIn, Learning, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.signals import service as signals

NOW = datetime.now(UTC)


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(16))
    yield a
    await a.close()


async def a_memory(brain):
    acc = await brain.commit(
        VerifiedOutcome(outcome_id="o", verified_by="user", occurred_at=NOW, summary="",
                        learnings=[Learning(statement="Ece likes tea.", subject="Ece",
                                            predicate="likes", object="tea")])
    )  # fmt: skip
    await commit_jobs.drain(brain)
    return (await brain.commit_status(acc.job_id)).result.created_memory_ids[0]


async def test_log_unknown_ids_warn_and_payload_scrubbed(archive):
    brain = await archive.for_person("sig")
    mid = await a_memory(brain)
    ghost = uuid4()
    ref = await brain.signal(
        FeedbackSignalIn(kind="correction", occurred_at=NOW, task_id="t", memory_ids=[mid, ghost],
                         payload={"said": "no, password: hunter2 is old"})
    )  # fmt: skip
    assert ref.warnings == [f"unknown memory id ignored: {ghost}"]
    async with brain.pool.connection() as c:
        [sig] = await signals.unprocessed(c)
        assert sig.id == ref.id and sig.memory_ids == [mid] and sig.kind == "correction"
        assert "hunter2" not in str(sig.payload)


async def test_unprocessed_and_mark_processed(archive):
    brain = await archive.for_person("sig-proc")
    for i, kind in enumerate(("re_ask", "override", "explicit_positive")):
        await brain.signal(FeedbackSignalIn(kind=kind, occurred_at=NOW + timedelta(seconds=i)))
    async with brain.pool.connection() as c:
        pending = await signals.unprocessed(c)
        assert [s.kind for s in pending] == ["re_ask", "override", "explicit_positive"]
        assert await signals.mark_processed(c, [pending[0].id]) == 1
        assert await signals.mark_processed(c, [pending[0].id]) == 0  # once only
        assert [s.kind for s in await signals.unprocessed(c)] == ["override", "explicit_positive"]
        assert await signals.unprocessed(c, limit=1) == (await signals.unprocessed(c))[:1]
        cur = await c.execute("SELECT count(*) FROM feedback_signals")
        assert (await cur.fetchone())[0] == 3  # append-only: nothing removed


async def test_isolation(archive):
    a = await archive.for_person("sig-a")
    b = await archive.for_person("sig-b")
    await a.signal(FeedbackSignalIn(kind="re_ask", occurred_at=NOW, task_id="shared"))
    async with b.pool.connection() as c:
        assert await signals.unprocessed(c) == []
    async with a.pool.connection() as c:
        assert len(await signals.unprocessed(c)) == 1
