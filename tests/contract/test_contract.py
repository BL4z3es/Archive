"""The same cases, library and HTTP: identical results and identical errors."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from archive.commit.jobs import drain
from archive.contracts import (
    EpisodeIn,
    FeedbackSignalIn,
    Learning,
    RecallQuery,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.errors import BudgetExceeded, WorkingSetNotFound

NOW = datetime.now(UTC)


def outcome(oid: str, city: str) -> VerifiedOutcome:
    return VerifiedOutcome(
        outcome_id=oid, verified_by="user", occurred_at=NOW, summary=f"Deniz moved to {city}",
        learnings=[Learning(statement=f"Deniz lives in {city}.", subject="Deniz",
                            predicate="lives_in", object=city)],
    )  # fmt: skip


async def test_episode_commit_status_recall(surface):
    s, tenant = surface
    ref = await s.log_episode(EpisodeIn(occurred_at=NOW, source="user", actor="user", content="x"))
    assert ref.id
    acc = await s.commit(outcome("o1", "Ankara"))
    assert (await s.commit(outcome("o1", "Ankara"))).duplicate is True
    await drain(tenant)
    status = await s.commit_status(acc.job_id)
    assert status.status == "done" and len(status.result.created_memory_ids) == 2
    await s.commit(outcome("o2", "İzmir"))
    await drain(tenant)
    r = await s.recall(RecallQuery(text="where does Deniz live", k=5))
    texts = [m.text for m in r.memories]
    assert "Deniz lives in İzmir." in texts and "Deniz lives in Ankara." not in texts


async def test_working_set_flow_and_errors(surface):
    s, _ = surface
    ws = await s.open_working_set(WorkingSetOpen(task_id="t", token_budget=5))
    assert ws.task_id == "t" and ws.items == []
    ws = await s.add_to_working_set("t", WorkingSetAdd(inline_text="kısa not", pinned=True))
    assert [i.text for i in ws.items] == ["kısa not"]
    with pytest.raises(BudgetExceeded):
        await s.add_to_working_set("t", WorkingSetAdd(inline_text="x" * 60, pinned=True))
    await s.close_working_set("t")
    with pytest.raises(WorkingSetNotFound):
        await s.get_working_set("t")


async def test_signal(surface):
    s, _ = surface
    ref = await s.signal(FeedbackSignalIn(kind="re_ask", occurred_at=NOW))
    assert ref.id and ref.warnings == []
