"""Client retry behaviour over httpx.MockTransport (no network, no db).

Backoff is 0 in every test; attempts are counted by the handler.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from archive.client import ArchiveClient
from archive.contracts import (
    EpisodeIn,
    FeedbackSignalIn,
    RecallQuery,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.errors import ArchiveError

PID = "p1"


def client_with(handler) -> ArchiveClient:
    return ArchiveClient(
        "http://archive.test", "tok", transport=httpx.MockTransport(handler), retry_backoff=0
    )  # fmt: skip


OK_BODY = {
    # a superset every retried response model parses (outputs ignore extra fields):
    # CommitStatus / JobStatus / WorkingSet / CommitAccepted
    "job_id": "00000000-0000-0000-0000-000000000001",
    "kind": "commit",
    "status": "queued",
    "attempts": 0,
    "duplicate": False,
    "task_id": "t",
    "goal": "",
    "state": {},
    "token_budget": 1,
    "tokens_used": 0,
    "items": [],
}


class Counter:
    """Counts requests; `fail_times` responses fail before the first success."""

    def __init__(self, fail_times: int, failure) -> None:
        self.calls = 0
        self.fail_times = fail_times
        self.failure = failure

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.calls <= self.fail_times:
            if isinstance(self.failure, Exception):
                raise self.failure
            return httpx.Response(self.failure, json={"error": "gateway", "message": "upstream"})
        return httpx.Response(200, json=OK_BODY)


NOW = datetime.now(UTC)
OUTCOME = VerifiedOutcome(
    outcome_id="o1", verified_by="user", occurred_at=NOW, summary="s"
)  # fmt: skip
CONNECT_ERR = httpx.ConnectError("connection refused", request=None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "failure", [CONNECT_ERR, httpx.ReadTimeout("timed out", request=None), 503, 502, 504],
    ids=["connect", "timeout", "503", "502", "504"],
)  # fmt: skip
async def test_retryable_calls_retry_then_succeed(failure):
    for call in (
        lambda b: b.commit_status(uuid4()),
        lambda b: b.job_status(uuid4()),
        lambda b: b.get_working_set("t"),
        lambda b: b.commit(OUTCOME),
    ):
        counter = Counter(2, failure)
        c = client_with(counter)
        async with c:
            result = await call(c.for_person(PID))
        assert counter.calls == 3 and result is not None


def episode() -> EpisodeIn:
    return EpisodeIn(occurred_at=NOW, source="user", actor="user", content="x")


def signal() -> FeedbackSignalIn:
    return FeedbackSignalIn(kind="re_ask", occurred_at=NOW)


@pytest.mark.parametrize(
    "op", [
        lambda b: b.log_episode(episode()),
        lambda b: b.recall(RecallQuery(text="q")),
        lambda b: b.open_working_set(WorkingSetOpen(task_id="t")),
        lambda b: b.add_to_working_set("t", WorkingSetAdd(inline_text="n")),
        lambda b: b.signal(signal()),
    ], ids=["log_episode", "recall", "open_working_set", "add_to_working_set", "signal"],
)  # fmt: skip
async def test_posts_never_retry(op):
    counter = Counter(1, 503)
    c = client_with(counter)
    async with c:
        with pytest.raises(ArchiveError):
            await op(c.for_person(PID))
    assert counter.calls == 1


@pytest.mark.parametrize(
    "op",
    [
        lambda b: b.open_working_set(WorkingSetOpen(task_id="t")),
        lambda b: b.add_to_working_set("t", WorkingSetAdd(inline_text="n")),
    ],
    ids=["open_working_set", "add_to_working_set"],
)
async def test_open_and_add_never_retry_even_on_connection_error(op):
    counter = Counter(1, CONNECT_ERR)
    c = client_with(counter)
    async with c:
        with pytest.raises(httpx.ConnectError):
            await op(c.for_person(PID))
    assert counter.calls == 1


async def test_close_working_set_delete_is_not_retried():
    counter = Counter(1, 503)
    c = client_with(counter)
    async with c:
        with pytest.raises(ArchiveError):
            await c.for_person(PID).close_working_set("t")
    assert counter.calls == 1  # DELETE never retried: an already-closed set answers 404


async def test_retries_stop_after_three_attempts():
    counter = Counter(99, 503)
    c = client_with(counter)
    async with c:
        with pytest.raises(ArchiveError):
            await c.for_person(PID).commit_status(uuid4())
    assert counter.calls == 3


async def test_backoff_is_exponential_and_configurable():
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    import archive.client.client as mod

    original = mod.asyncio.sleep
    mod.asyncio.sleep = fake_sleep
    try:
        counter = Counter(3, 503)
        c = ArchiveClient(
            "http://archive.test", "tok", transport=httpx.MockTransport(counter),
            retry_backoff=0.5,
        )  # fmt: skip
        async with c:
            with pytest.raises(ArchiveError):
                await c.for_person(PID).job_status(uuid4())
    finally:
        mod.asyncio.sleep = original
    assert sleeps == [0.5, 1.0]  # attempt 4 raises; attempt 1 never sleeps


async def test_success_first_try_makes_one_call():
    counter = Counter(0, 503)
    c = client_with(counter)
    async with c:
        await c.for_person(PID).commit_status(uuid4())
    assert counter.calls == 1
