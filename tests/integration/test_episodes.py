from __future__ import annotations

import statistics
import time
from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.contracts import EpisodeIn
from archive.episodes import service as episodes
from archive.graph.casefold import fold
from tests.integration.invariants import check_invariants

T0 = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings)
    yield a
    await a.close()


def ep(content: str, task: str | None = None, minutes: int = 0, **meta) -> EpisodeIn:
    return EpisodeIn(
        occurred_at=T0 + timedelta(minutes=minutes),
        source="email",
        actor="user",
        content=content,
        task_id=task,
        metadata=meta,
    )


async def test_log_scrubs_folds_and_emits(archive):
    brain = await archive.for_person("ep-1")
    ref = await brain.log_episode(
        ep("İSTANBUL ofisi şifre: Kedi1234", "t1", note="key AKIAIOSFODNN7EXAMPLE")
    )
    [got] = await episodes.get_many(brain, [ref.id])
    assert "Kedi1234" not in got.content and "[REDACTED:password]" in got.content
    assert got.metadata == {"note": "key [REDACTED:aws_key]"}
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT content_folded FROM episodes WHERE id = %s", (ref.id,))
        assert (await cur.fetchone())[0] == fold(got.content)
        cur = await c.execute("SELECT type, payload FROM outbox_events")
        assert await cur.fetchall() == [("episode.logged", {"episode_id": str(ref.id)})]
        cur = await c.execute(
            "SELECT count(*) FROM episodes WHERE tsv @@ to_tsquery('simple', %s)",
            (fold("istanbul"),),
        )
        assert (await cur.fetchone())[0] == 1
        assert await check_invariants(c) == []


async def test_reads(archive):
    brain = await archive.for_person("ep-2")
    refs = [await brain.log_episode(ep(f"step {i}", "task-a", minutes=i)) for i in range(5)]
    await brain.log_episode(ep("other", "task-b"))
    recent = await episodes.recent_for_task(brain, "task-a", limit=3)
    assert [e.content for e in recent] == ["step 4", "step 3", "step 2"]
    many = await episodes.get_many(brain, [refs[3].id, refs[0].id])
    assert [e.content for e in many] == ["step 0", "step 3"]
    assert await episodes.get_many(brain, []) == []


async def test_isolation_between_tenants(archive):
    a = await archive.for_person("ep-iso-a")
    b = await archive.for_person("ep-iso-b")
    ref = await a.log_episode(ep("A's secret plan", "shared-task-id"))
    assert await episodes.get_many(b, [ref.id]) == []
    assert await episodes.recent_for_task(b, "shared-task-id") == []
    assert len(await episodes.recent_for_task(a, "shared-task-id")) == 1


async def test_log_episode_latency_p95(archive):
    brain = await archive.for_person("ep-latency")
    await brain.log_episode(ep("warm-up"))
    times = []
    for i in range(200):
        start = time.perf_counter()
        await brain.log_episode(ep(f"Deniz bugün {i}. toplantıya katıldı, Ankara."))
        times.append((time.perf_counter() - start) * 1000)
    p95 = statistics.quantiles(times, n=100)[94]
    print(f"\nlog_episode p50={statistics.median(times):.2f} ms p95={p95:.2f} ms (n=200)")
    assert p95 < 30
