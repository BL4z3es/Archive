from __future__ import annotations

import json
import statistics
import time
from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import (
    EpisodeIn,
    Learning,
    RehydrateRequest,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.embed import FakeEmbedder
from archive.errors import BudgetExceeded, WorkingSetNotFound
from archive.recall import service as recall_service

NOW = datetime.now(UTC).replace(microsecond=0)


@pytest.fixture
async def brain(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    b = await a.for_person("rehydrate")
    learn = [
        Learning(statement=f"Robot arm uses servo model S{i}.", subject="Robot arm",
                 predicate="uses", object=f"S{i}")
        for i in range(30)
    ] + [
        Learning(statement="To calibrate the robot arm, zero every joint first.", kind="procedure"),
        Learning(statement="Ece likes the robot arm.", subject="Ece", predicate="likes",
                 object="Robot arm"),
        Learning(statement="Ece dislikes the robot arm.", subject="Ece", predicate="dislikes",
                 object="Robot arm"),
    ]  # fmt: skip
    await b.commit(VerifiedOutcome(outcome_id="r", verified_by="user", occurred_at=NOW,
                                   summary="robot arm notes", learnings=learn))  # fmt: skip
    await commit_jobs.drain(b)
    await b.open_working_set(WorkingSetOpen(task_id="t", goal="Prepare robot arm standup",
                                            token_budget=4000))  # fmt: skip
    await b.add_to_working_set("t", WorkingSetAdd(inline_text="Deadline Friday", pinned=True))
    for i in range(12):
        await b.log_episode(EpisodeIn(occurred_at=NOW + timedelta(minutes=i), source="agent",
                                      actor="agent:x", content=f"step {i} on the robot arm",
                                      task_id="t"))  # fmt: skip
    yield b
    await recall_service.drain_background()
    await a.close()


async def test_sections_order_and_sources(brain):
    pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000))
    c = pack.content
    heads = ("Task", "Pinned", "Recent", "Facts", "Procedures", "Open conflicts")
    order = [c.index(f"## {h}") for h in heads if f"## {h}" in c]
    assert order == sorted(order) and len(order) >= 5  # every present section in §7 order
    assert "Deadline Friday" in c and "Goal: Prepare robot arm standup" in c
    assert {"task", "pinned", "recent", "facts", "open"} <= set(pack.sections)
    assert pack.tokens <= 4000 and pack.source_ids


async def test_deterministic_five_calls(brain):
    req = RehydrateRequest(task_id="t", token_budget=1000)
    contents = {(await brain.rehydrate(req)).content for _ in range(5)}
    assert len(contents) == 1
    jreq = RehydrateRequest(task_id="t", token_budget=1000, format="json")
    jsons = {(await brain.rehydrate(jreq)).content for _ in range(5)}
    assert len(jsons) == 1 and "task" in json.loads(jsons.pop())


@pytest.mark.parametrize("budget", [256, 1000, 4000, 16000])
async def test_budget_respected_and_pinned_kept(brain, budget):
    for fmt in ("text", "json"):
        pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=budget, format=fmt))
        assert pack.tokens <= budget
        assert "Deadline Friday" in pack.content
    small = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=256))
    big = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=16000))
    assert len(small.content) <= len(big.content)


async def test_facts_fill_before_recent(brain):
    pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=300))
    assert "facts" in pack.sections  # facts fill first
    assert "procedures" not in pack.sections and "open" not in pack.sections  # last to fit
    bigger = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=16000))
    assert {"procedures", "open"} <= set(bigger.sections)


async def test_json_sections_in_order_and_no_access_bump(brain):
    pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000, format="json"))
    keys = list(json.loads(pack.content))
    order = ["task", "pinned", "recent", "facts", "procedures", "open"]
    assert keys == [k for k in order if k in keys]
    await recall_service.drain_background()
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT max(access_count) FROM memories")
        assert (await cur.fetchone())[0] == 0  # rehydrate is a read


async def test_pinned_over_budget_raises_and_unknown_task(brain):
    await brain.add_to_working_set("t", WorkingSetAdd(inline_text="x" * 3000, pinned=True))
    with pytest.raises(BudgetExceeded):
        await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=256))
    with pytest.raises(WorkingSetNotFound):
        await brain.rehydrate(RehydrateRequest(task_id="nope", token_budget=256))


async def test_rehydrate_does_not_change_the_working_set(brain):
    before = await brain.get_working_set("t")
    await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000))
    after = await brain.get_working_set("t")
    assert [i.id for i in before.items] == [i.id for i in after.items]


async def test_p95_under_budget(brain):
    times = []
    for _ in range(30):
        start = time.perf_counter()
        await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000))
        times.append((time.perf_counter() - start) * 1000)
    p95 = statistics.quantiles(times, n=100)[94]
    print(f"\nrehydrate p95={p95:.1f} ms (n=30, hash embedder)")
    assert p95 < 400


async def test_working_set_recalls_reach_the_pack_current_only(brain):
    from archive.contracts import RecallQuery

    await brain.commit(VerifiedOutcome(
        outcome_id="city1", verified_by="user", occurred_at=NOW, summary="",
        learnings=[Learning(statement="Ayla lives in Ankara.", subject="Ayla",
                            predicate="lives_in", object="Ankara")]))  # fmt: skip
    await commit_jobs.drain(brain)
    await brain.recall(RecallQuery(text="Where does Ayla live?", k=3, task_id="t"))
    pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000))
    assert "Ayla lives in Ankara." in pack.content  # placed by recall, not by the goal
    await brain.commit(VerifiedOutcome(
        outcome_id="city2", verified_by="user", occurred_at=NOW + timedelta(days=1), summary="",
        learnings=[Learning(statement="Ayla lives in İzmir.", subject="Ayla", predicate="lives_in",
                            object="İzmir", valid_from=NOW + timedelta(days=1))]))  # fmt: skip
    await commit_jobs.drain(brain)
    pack = await brain.rehydrate(RehydrateRequest(task_id="t", token_budget=4000))
    assert "Ayla lives in Ankara." not in pack.content  # superseded: left out
