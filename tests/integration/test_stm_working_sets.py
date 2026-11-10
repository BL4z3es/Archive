from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import Learning, RecallQuery, VerifiedOutcome, WorkingSetAdd, WorkingSetOpen
from archive.embed import FakeEmbedder
from archive.errors import BudgetExceeded, ValidationFailed, WorkingSetNotFound
from archive.recall import service as recall_service


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await recall_service.drain_background()
    await a.close()


@pytest.fixture
async def brain(archive):
    return await archive.for_person("stm")


def note(text, pinned=False, score=0.0):
    return WorkingSetAdd(inline_text=text, pinned=pinned, score=score)


async def test_open_add_get_close(brain):
    ws = await brain.open_working_set(
        WorkingSetOpen(task_id="t1", goal="plan trip", token_budget=50)
    )
    assert ws.items == [] and ws.token_budget == 50 and ws.tokens_used == 0
    ws = await brain.add_to_working_set("t1", note("book train to İzmir", pinned=True))
    ws = await brain.add_to_working_set("t1", note("şifre: Kedi1234 for the hotel wifi"))
    texts = [i.text for i in ws.items]
    assert texts[0] == "book train to İzmir" and "Kedi1234" not in texts[1]
    assert ws.tokens_used == sum(i.tokens for i in ws.items)
    assert (await brain.open_working_set(WorkingSetOpen(task_id="t1"))).goal == "plan trip"
    await brain.close_working_set("t1")
    with pytest.raises(WorkingSetNotFound):
        await brain.get_working_set("t1")
    with pytest.raises(WorkingSetNotFound):
        await brain.add_to_working_set("t1", note("late"))
    with pytest.raises(WorkingSetNotFound):
        await brain.close_working_set("t1")
    reopened = await brain.open_working_set(WorkingSetOpen(task_id="t1", goal="again"))
    assert reopened.items == [] and reopened.goal == "again"


async def test_budget_eviction_and_pinned_overflow(brain):
    await brain.open_working_set(WorkingSetOpen(task_id="b", token_budget=10))
    await brain.add_to_working_set("b", note("x" * 14, pinned=True))  # 4 tokens
    await brain.add_to_working_set("b", note("y" * 14, score=0.2))  # 4
    ws = await brain.add_to_working_set("b", note("z" * 14, score=0.9))  # 4 -> evict y
    assert sorted(i.text[0] for i in ws.items) == ["x", "z"] and ws.tokens_used <= 10
    with pytest.raises(BudgetExceeded):
        await brain.add_to_working_set("b", note("p" * 30, pinned=True))
    ws = await brain.get_working_set("b")
    assert sorted(i.text[0] for i in ws.items) == ["x", "z"]  # refused add changed nothing


async def test_ttl_expiry_is_lazy_close(brain):
    await brain.open_working_set(WorkingSetOpen(task_id="ttl", ttl_seconds=1))
    async with brain.pool.connection() as c:
        await c.execute("UPDATE working_sets SET expires_at = now() - interval '1 s'")
    with pytest.raises(WorkingSetNotFound):
        await brain.get_working_set("ttl")


async def test_parent_pinned_items_only(brain):
    await brain.open_working_set(WorkingSetOpen(task_id="parent"))
    await brain.add_to_working_set("parent", note("parent constraint", pinned=True))
    await brain.add_to_working_set("parent", note("parent scratch"))
    child = await brain.open_working_set(WorkingSetOpen(task_id="child", parent_task_id="parent"))
    assert [(i.text, i.inherited_from) for i in child.items] == [("parent constraint", "parent")]
    assert child.tokens_used == 0
    with pytest.raises(WorkingSetNotFound):
        await brain.open_working_set(WorkingSetOpen(task_id="orphan", parent_task_id="nope"))


async def test_unknown_memory_rejected(brain):
    from uuid import uuid4

    await brain.open_working_set(WorkingSetOpen(task_id="m"))
    with pytest.raises(ValidationFailed):
        await brain.add_to_working_set("m", WorkingSetAdd(memory_id=uuid4()))


async def test_twenty_parallel_tasks_are_isolated(brain):
    async def run(i: int):
        tid = f"task-{i}"
        await brain.open_working_set(WorkingSetOpen(task_id=tid, token_budget=500))
        for j in range(5):
            await brain.add_to_working_set(tid, note(f"secret of {tid} #{j}", score=j))
        return tid, await brain.get_working_set(tid)

    results = await asyncio.gather(*(run(i) for i in range(20)))
    for tid, ws in results:
        assert len(ws.items) == 5
        assert all(item.text.startswith(f"secret of {tid} #") for item in ws.items)


async def test_recall_with_task_id_places_results(brain):
    await brain.commit(
        VerifiedOutcome(
            outcome_id="o", verified_by="user", occurred_at=datetime.now(UTC), summary="",
            learnings=[Learning(statement="Ece prefers tea.", subject="Ece", predicate="prefers",
                                object="tea")],
        )
    )  # fmt: skip
    await commit_jobs.drain(brain)
    await brain.open_working_set(WorkingSetOpen(task_id="r", token_budget=200))
    other = await brain.open_working_set(WorkingSetOpen(task_id="other", token_budget=200))
    result = await brain.recall(RecallQuery(text="what does Ece prefer", k=3, task_id="r"))
    ws = await brain.get_working_set("r")
    assert result.memories and {i.memory_id for i in ws.items} == {m.id for m in result.memories}
    assert other.items == [] and (await brain.get_working_set("other")).items == []
    with pytest.raises(WorkingSetNotFound):
        await brain.recall(RecallQuery(text="tea", task_id="missing"))


async def test_isolation_between_tenants(archive):
    a = await archive.for_person("stm-a")
    b = await archive.for_person("stm-b")
    await a.open_working_set(WorkingSetOpen(task_id="same-id"))
    await a.add_to_working_set("same-id", note("A only"))
    with pytest.raises(WorkingSetNotFound):
        await b.get_working_set("same-id")


async def _child_of(brain, tag):
    parent, child = f"parent-{tag}", f"child-{tag}"
    await brain.open_working_set(WorkingSetOpen(task_id=parent))
    await brain.add_to_working_set(parent, note("parent constraint", pinned=True))
    await brain.open_working_set(WorkingSetOpen(task_id=child, parent_task_id=parent))
    await brain.add_to_working_set(child, note("child own"))
    return parent, child


async def test_open_parent_pins_shown_everywhere(brain):
    parent, child = await _child_of(brain, "open")
    ws = await brain.get_working_set(child)
    assert sorted(i.text for i in ws.items) == ["child own", "parent constraint"]
    ws = await brain.add_to_working_set(child, note("another"))
    assert "parent constraint" in [i.text for i in ws.items]
    assert ws.tokens_used == sum(i.tokens for i in ws.items if i.inherited_from is None)


async def test_closed_parent_pins_hidden(brain):
    parent, child = await _child_of(brain, "closed")
    await brain.close_working_set(parent)
    ws = await brain.get_working_set(child)
    assert [i.text for i in ws.items] == ["child own"]
    ws = await brain.add_to_working_set(child, note("more"))
    assert all(i.inherited_from is None for i in ws.items)


async def test_expired_parent_pins_hidden(brain):
    parent, child = await _child_of(brain, "expired")
    async with brain.pool.connection() as c:
        await c.execute(
            "UPDATE working_sets SET expires_at = now() - interval '1 s' WHERE task_id = %s",
            (parent,),
        )
    ws = await brain.get_working_set(child)
    assert [i.text for i in ws.items] == ["child own"]
    assert ws.tokens_used == sum(i.tokens for i in ws.items)


async def test_commit_resolves_relative_dates_against_occurred_at(test_settings):
    """P-9 end to end: 'dün' in an outcome dated 2026-03-10 14:00 Istanbul is 2026-03-09."""
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from archive import Archive
    from archive.commit import jobs as commit_jobs
    from archive.contracts import VerifiedOutcome
    from archive.embed import FakeEmbedder
    from archive.extract.fake import FakeExtractor

    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32), extractor=FakeExtractor())
    try:
        brain = await a.for_person("p9-dates")
        occurred = datetime(2026, 3, 10, 11, 0, tzinfo=UTC)  # 14:00 in Istanbul
        await brain.commit(
            VerifiedOutcome(
                outcome_id="p9", verified_by="user", occurred_at=occurred,
                summary="Ayla dün Ankara'ya taşındı.",
            )
        )  # fmt: skip
        await commit_jobs.drain(brain)
        async with brain.pool.connection() as c:
            cur = await c.execute(
                "SELECT valid_from FROM facts WHERE statement ILIKE %s", ("%ankara%",)
            )
            rows = await cur.fetchall()
        assert rows, "the extractor produced no fact"
        tz = ZoneInfo(test_settings.timezone)
        assert {r[0].astimezone(tz).date().isoformat() for r in rows} == {"2026-03-09"}
    finally:
        await a.close()
