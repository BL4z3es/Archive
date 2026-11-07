"""FakeArchive: the subset of TenantArchive the harness uses, in memory.

Naive substring recall over folded words, functional supersession for a fixed
predicate list, and per-task working sets. It exists so the harness is
testable without a database; it measures nothing about Archive itself.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from archive.contracts import (
    CommitAccepted,
    CommitResult,
    CommitStatus,
    EpisodeIn,
    EpisodeRef,
    RecalledMemory,
    RecallQuery,
    RecallResult,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetItem,
    WorkingSetOpen,
)
from archive.errors import WorkingSetNotFound
from archive.graph.casefold import fold

FUNCTIONAL = {"lives_in", "works_at", "job_title", "current_project", "uses_laptop", "uses_os"}
WORD = re.compile(r"\w+", re.UNICODE)


@dataclass
class Mem:
    id: uuid.UUID
    kind: str
    text: str
    valid_from: datetime
    key: tuple[str, str] | None
    valid_to: datetime | None = None
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class FakeArchive:
    embedder_id = "fake-substring"
    extractor_id = "structured"

    def __init__(self) -> None:
        self.memories: list[Mem] = []
        self.jobs: dict[uuid.UUID, CommitStatus] = {}
        self.by_outcome: dict[str, uuid.UUID] = {}
        self.sets: dict[str, dict[str, Any]] = {}

    async def log_episode(self, episode: EpisodeIn) -> EpisodeRef:
        return EpisodeRef(id=uuid.uuid4(), recorded_at=datetime.now(UTC))

    async def commit(self, outcome: VerifiedOutcome) -> CommitAccepted:
        if outcome.outcome_id in self.by_outcome:
            return CommitAccepted(job_id=self.by_outcome[outcome.outcome_id], duplicate=True)
        created, superseded = [], []
        for lr in outcome.learnings:
            vf = lr.valid_from or outcome.occurred_at
            key = (fold(lr.subject or ""), lr.predicate or "")
            if lr.predicate in FUNCTIONAL:
                for m in self.memories:
                    if m.key == key and m.valid_to is None:
                        m.valid_to = vf
                        superseded.append(m.id)
            mem = Mem(uuid.uuid4(), "semantic", lr.statement, vf, key)
            self.memories.append(mem)
            created.append(mem.id)
        if outcome.summary.strip():
            mem = Mem(uuid.uuid4(), "episodic", outcome.summary, outcome.occurred_at, None)
            self.memories.append(mem)
            created.append(mem.id)
        job = uuid.uuid4()
        result = CommitResult(outcome_id=outcome.outcome_id, created_memory_ids=created,
                              created_fact_ids=[], superseded_fact_ids=superseded,
                              deduplicated=0, conflicts=[], redactions=0)  # fmt: skip
        self.jobs[job] = CommitStatus(job_id=job, status="done", result=result)
        self.by_outcome[outcome.outcome_id] = job
        return CommitAccepted(job_id=job, duplicate=False)

    async def commit_status(self, job_id: uuid.UUID) -> CommitStatus:
        return self.jobs[job_id]

    async def recall(self, query: RecallQuery) -> RecallResult:
        terms = set(WORD.findall(fold(query.text)))
        scored = []
        for m in self.memories:
            if query.as_of is not None:
                if not (
                    m.valid_from <= query.as_of and (m.valid_to is None or m.valid_to > query.as_of)
                ):
                    continue
            elif m.valid_to is not None and not query.include_superseded:
                continue
            words = set(WORD.findall(fold(m.text)))
            overlap = len(terms & words) / max(len(terms), 1)
            if overlap >= 0.34:  # a third of the query words: below that, abstain
                scored.append((overlap, m))
        scored.sort(key=lambda t: (-t[0], fold(t[1].text), t[1].valid_from))  # stable
        top = [RecalledMemory(id=m.id, kind=m.kind, text=m.text, score=s, valid_from=m.valid_from,
                              valid_to=m.valid_to, entity_ids=[], why={"overlap": s})
               for s, m in scored[: query.k]]  # fmt: skip
        if query.task_id:
            for r in top:
                await self.add_to_working_set(
                    query.task_id, WorkingSetAdd(memory_id=r.id, score=r.score)
                )
        return RecallResult(memories=top, tokens=sum(len(m.text) // 4 for m in top), latency_ms=0.0)

    async def open_working_set(self, request: WorkingSetOpen) -> WorkingSet:
        self.sets.setdefault(
            request.task_id, {"goal": request.goal, "budget": request.token_budget, "items": []}
        )
        return await self.get_working_set(request.task_id)

    async def add_to_working_set(self, task_id: str, item: WorkingSetAdd) -> WorkingSet:
        if task_id not in self.sets:
            raise WorkingSetNotFound(task_id)
        text = item.inline_text or next(
            (m.text for m in self.memories if m.id == item.memory_id), ""
        )
        self.sets[task_id]["items"].append(
            WorkingSetItem(id=uuid.uuid4(), memory_id=item.memory_id, inline_text=item.inline_text,
                           text=text, pinned=item.pinned, score=item.score, tokens=len(text) // 4,
                           added_at=datetime.now(UTC))
        )  # fmt: skip
        return await self.get_working_set(task_id)

    async def get_working_set(self, task_id: str) -> WorkingSet:
        if task_id not in self.sets:
            raise WorkingSetNotFound(task_id)
        s = self.sets[task_id]
        return WorkingSet(task_id=task_id, goal=s["goal"], state={}, token_budget=s["budget"],
                          tokens_used=sum(i.tokens for i in s["items"]),
                          items=list(s["items"]))  # fmt: skip
