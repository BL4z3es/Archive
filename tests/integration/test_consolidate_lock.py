"""P-8: consolidation embeds its summaries outside COMMIT_LOCK and stays correct if a
commit lands in between."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from psycopg import AsyncConnection

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.consolidate.jobs import handle
from archive.contracts import EpisodeIn, Learning, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.store.locks import COMMIT_LOCK

NOW = datetime.now(UTC).replace(microsecond=0)
WINDOW = {
    "window_from": (NOW - timedelta(days=1)).isoformat(),
    "window_to": (NOW + timedelta(hours=1)).isoformat(),
}


class HookedEmbedder(FakeEmbedder):
    """FakeEmbedder that runs `hook()` while embedding consolidation summaries."""

    def __init__(self, dim: int = 32) -> None:
        super().__init__(dim)
        self.hook = None
        self.summary_calls: list[list[str]] = []

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if any(t.startswith("Summary of") for t in texts):
            self.summary_calls.append(list(texts))
            if self.hook is not None:
                await self.hook()
        return await super().embed_documents(texts)


@pytest.fixture
async def embedder():
    return HookedEmbedder()


@pytest.fixture
async def archive(test_settings, embedder):
    a = await Archive.connect(test_settings, embedder=embedder)
    yield a
    await a.close()


async def log(brain, n, content="note"):
    for i in range(n):
        await brain.log_episode(
            EpisodeIn(
                occurred_at=NOW - timedelta(minutes=i),
                source="email",
                actor="user",
                content=f"{content} {i}",
            )
        )


async def run(brain, payload=None):
    async with brain.pool.connection() as c:
        return await handle(c, payload or WINDOW, tenant=brain)


async def rows(brain, q, *args):
    async with brain.pool.connection() as c:
        cur = await c.execute(q, args)
        return await cur.fetchall()


async def lock_is_free(settings, db_name) -> bool:
    async with await AsyncConnection.connect(settings.dsn(db_name), autocommit=True) as c:
        cur = await c.execute("SELECT pg_try_advisory_xact_lock(%s)", (COMMIT_LOCK,))
        return (await cur.fetchone())[0]


async def test_embedding_happens_with_the_commit_lock_free(archive, embedder, test_settings):
    b = await archive.for_person("lock-free")
    await log(b, 3)
    seen: list[bool] = []

    async def hook():
        seen.append(await lock_is_free(test_settings, archive.router.db_name_for("lock-free")))

    embedder.hook = hook
    report = await run(b)
    assert report.stats["summaries_created"] == 1
    assert seen == [True]  # embedded once, the advisory lock was not held meanwhile
    [(vectors,)] = await rows(
        b,
        "SELECT count(*) FROM memories m WHERE m.kind = 'summary' AND EXISTS "
        "(SELECT 1 FROM embedders e WHERE e.active)",
    )
    assert vectors == 1


async def test_a_commit_completes_while_a_slow_embedder_runs(archive, embedder):
    b = await archive.for_person("lock-concurrent")
    await log(b, 2)
    entered, release = asyncio.Event(), asyncio.Event()

    async def hook():
        entered.set()
        await release.wait()

    embedder.hook = hook
    task = asyncio.create_task(run(b))
    await asyncio.wait_for(entered.wait(), 10)
    acc = await b.commit(
        VerifiedOutcome(
            outcome_id="during",
            verified_by="user",
            occurred_at=NOW,
            summary="Ece likes tea.",
            learnings=[
                Learning(statement="Ece likes tea.", subject="Ece", predicate="likes", object="tea")
            ],
        )
    )
    await asyncio.wait_for(commit_jobs.drain(b), 10)  # needs COMMIT_LOCK: must not wait
    assert (await b.commit_status(acc.job_id)).status == "done"
    assert not task.done()  # consolidation is still embedding
    release.set()
    report = await asyncio.wait_for(task, 10)
    assert report.stats["summaries_created"] == 1


async def test_stale_summary_is_recomputed_never_written_twice(archive, embedder):
    b = await archive.for_person("lock-stale")
    await log(b, 2)
    entered, release = asyncio.Event(), asyncio.Event()

    async def hook():
        entered.set()
        await release.wait()

    embedder.hook = hook
    task = asyncio.create_task(run(b))
    await asyncio.wait_for(entered.wait(), 10)
    await log(b, 1, content="late")  # an episode lands in the window while we embed
    embedder.hook = None
    release.set()
    report = await asyncio.wait_for(task, 10)
    assert report.stats["summaries_created"] == 1
    [(text,)] = await rows(b, "SELECT text FROM memories WHERE kind = 'summary'")
    assert "3 episodes" in text  # the final set, not the stale 2
    assert len(embedder.summary_calls) == 2  # the stale texts, then the recomputed one
    assert any("3 episodes" in t for t in embedder.summary_calls[1])
    [(n,)] = await rows(
        b,
        "SELECT count(*) FROM memories m JOIN embedders e ON e.active WHERE m.kind = 'summary'",
    )
    assert n == 1
    again = await run(b)  # idempotent: nothing written, nothing embedded
    assert again.run_id == report.run_id
    assert await rows(b, "SELECT count(*) FROM memories WHERE kind = 'summary'") == [(1,)]
    assert len(embedder.summary_calls) == 2
