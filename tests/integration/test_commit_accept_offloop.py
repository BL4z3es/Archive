"""Accept scrubs off the event loop (T-025, H-1): a huge dash-heavy summary must not stall it."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime

import pytest

from archive import Archive
from archive.contracts import VerifiedOutcome
from archive.embed import FakeEmbedder


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


async def test_large_summary_accepts_without_stalling_the_loop(archive):
    brain = await archive.for_person("offloop")
    summary = "aB3-" * 16_000 + " key AKIAIOSFODNN7EXAMPLE " + "-" * 60_000
    outcome = VerifiedOutcome(
        outcome_id="big-1",
        verified_by="user",
        occurred_at=datetime(2026, 11, 1, tzinfo=UTC),
        summary=summary,
        learnings=[],
    )
    worst = 0.0

    async def ticker():
        nonlocal worst
        last = time.perf_counter()
        while True:
            await asyncio.sleep(0.005)
            now = time.perf_counter()
            worst = max(worst, now - last)
            last = now

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.02)
    started = time.perf_counter()
    accepted = await brain.commit(outcome)
    took = time.perf_counter() - started
    task.cancel()
    assert not accepted.duplicate
    assert took < 2.0, took  # was about 8 s when the scrub was quadratic
    assert worst < 0.25, worst  # the loop kept running while the text was scrubbed
    async with brain.pool.connection() as conn:
        cur = await conn.execute("SELECT payload::text FROM jobs WHERE id = %s", (accepted.job_id,))
        payload = (await cur.fetchone())[0]
    assert "AKIAIOSFODNN7EXAMPLE" not in payload and "[REDACTED:aws_key]" in payload
