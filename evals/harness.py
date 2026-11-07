"""Eval harness: replay a suite's timeline into a TenantArchive, ask its questions, score.

Label mapping (evals/README.md): the pipeline writes a semantic or procedural
memory whose text is the learning's `statement`, and an episodic memory whose
text is the outcome's `summary`. The harness records the `created_memory_ids`
of each finished commit and the expected text per label; a recalled memory
matches label L iff its id was created by L's outcome and its text equals L's
expected text (stripped, NFC). Working-set labels match items by text.

Time shift: every timestamp in the suite is moved so the first event is one
day after the replay, because as-of also requires `recorded_at <= as_of`
(ARCHITECTURE §5) and `recorded_at` is the replay time.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import statistics
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from archive.contracts import (
    CommitAccepted,
    CommitStatus,
    EpisodeIn,
    EpisodeRef,
    RecallQuery,
    RecallResult,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetOpen,
)

CORE = ("recall@5", "recall@10", "mrr", "stale_rate", "isolation_violations", "p50_ms", "p95_ms")


class TenantArchiveLike(Protocol):
    async def log_episode(self, episode: EpisodeIn) -> EpisodeRef: ...
    async def commit(self, outcome: VerifiedOutcome) -> CommitAccepted: ...
    async def commit_status(self, job_id: Any) -> CommitStatus: ...
    async def recall(self, query: RecallQuery) -> RecallResult: ...
    async def open_working_set(self, request: WorkingSetOpen) -> WorkingSet: ...
    async def add_to_working_set(self, task_id: str, item: WorkingSetAdd) -> WorkingSet: ...
    async def get_working_set(self, task_id: str) -> WorkingSet: ...


Drain = Callable[[Any], Awaitable[Any]]


def norm(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip())


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def dataset_sha256(suite: Path) -> str:
    h = hashlib.sha256()
    for name in ("timeline.jsonl", "questions.jsonl"):
        h.update((suite / name).read_bytes())
    return h.hexdigest()


def _shift(value: str | None, delta: timedelta) -> str | None:
    if value is None:
        return None
    return (datetime.fromisoformat(value) + delta).isoformat()


def shift_suite(
    timeline: list[dict], questions: list[dict], now: datetime
) -> tuple[list[dict], list[dict]]:
    """Move every timestamp so the first event is one day after `now`."""
    first = min(datetime.fromisoformat(e["t"]) for e in timeline)
    delta = (now + timedelta(days=1)) - first
    out_t = []
    for e in json.loads(json.dumps(timeline)):
        e["t"] = _shift(e["t"], delta)
        data = e["data"]
        if "occurred_at" in data:
            data["occurred_at"] = _shift(data["occurred_at"], delta)
        for learning in data.get("learnings", []):
            learning["valid_from"] = _shift(learning.get("valid_from"), delta)
        out_t.append(e)
    out_q = []
    for q in json.loads(json.dumps(questions)):
        if q["query"].get("as_of"):
            q["query"]["as_of"] = _shift(q["query"]["as_of"], delta)
        out_q.append(q)
    return out_t, out_q


@dataclass
class Labels:
    created: dict[str, set[str]] = field(default_factory=dict)  # label -> memory ids of its outcome
    text: dict[str, str] = field(default_factory=dict)  # label -> expected memory text
    ws_text: dict[str, str] = field(default_factory=dict)  # working-set label -> note text

    def labels_of(self, memory_id: str, text: str) -> list[str]:
        t = norm(text)
        return [
            lab for lab, ids in self.created.items() if memory_id in ids and self.text[lab] == t
        ]


async def _wait_commit(
    archive: TenantArchiveLike, job_id: Any, drain: Drain | None, wait_s: float
) -> CommitStatus:
    deadline = time.monotonic() + wait_s
    while True:
        if drain is not None:
            await drain(archive)
        status = await archive.commit_status(job_id)
        if status.status in ("done", "failed") or time.monotonic() > deadline:
            return status
        await asyncio.sleep(0.05)


async def replay(
    archive: TenantArchiveLike,
    timeline: list[dict],
    *,
    drain: Drain | None = None,
    wait_s: float = 30.0,
) -> tuple[Labels, list[str]]:
    labels = Labels()
    errors: list[str] = []
    for e in timeline:
        kind, data = e["type"], e["data"]
        if kind == "episode":
            await archive.log_episode(EpisodeIn.model_validate(data))
        elif kind == "outcome":
            outcome = VerifiedOutcome.model_validate(data)
            accepted = await archive.commit(outcome)
            status = await _wait_commit(archive, accepted.job_id, drain, wait_s)
            if status.status != "done" or status.result is None:
                errors.append(f"{outcome.outcome_id}: {status.status} {status.error or ''}".strip())
                continue
            ids = {str(i) for i in status.result.created_memory_ids}
            spec = e.get("labels", {})
            if spec.get("summary"):
                labels.created[spec["summary"]] = ids
                labels.text[spec["summary"]] = norm(outcome.summary)
            for lab, learning in zip(spec.get("learnings", []), outcome.learnings, strict=True):
                labels.created[lab] = ids
                labels.text[lab] = norm(learning.statement)
        elif kind == "working_set_open":
            await archive.open_working_set(WorkingSetOpen.model_validate(data))
        elif kind == "working_set_add":
            item = WorkingSetAdd.model_validate(data)
            await archive.add_to_working_set(e["task_id"], item)
            if e.get("label"):
                labels.ws_text[e["label"]] = norm(item.inline_text or "")
        else:
            errors.append(f"unknown event type {kind}")
    return labels, errors


@dataclass
class QuestionResult:
    id: str
    category: str
    lang: str
    query: dict[str, Any]
    must_include: list[str]
    must_exclude: list[str]
    ranked_labels: list[list[str]]  # per returned memory, the labels it matches
    top_score: float | None
    latency_ms: float
    isolation_hits: list[str] = field(default_factory=list)
    why: list[dict[str, float]] = field(default_factory=list)

    def rank_of(self, label: str) -> int | None:
        for i, labs in enumerate(self.ranked_labels, start=1):
            if label in labs:
                return i
        return None

    def recall_at(self, k: int) -> float | None:
        if not self.must_include:
            return None
        hits = sum(1 for lab in self.must_include if (r := self.rank_of(lab)) and r <= k)
        return hits / len(self.must_include)

    def reciprocal_rank(self) -> float | None:
        if not self.must_include:
            return None
        ranks = [r for lab in self.must_include if (r := self.rank_of(lab))]
        return 1.0 / min(ranks) if ranks else 0.0

    def stale(self, k: int = 10) -> bool | None:
        if not self.must_exclude or self.category == "task_isolation":
            return None  # isolation notes are not memories; they are counted as violations
        return any((r := self.rank_of(lab)) and r <= k for lab in self.must_exclude)


@dataclass
class SuiteResult:
    questions: list[QuestionResult]
    replay_errors: list[str]
    meta: dict[str, Any]
    metrics: dict[str, float] = field(default_factory=dict)
    by_category: dict[str, dict[str, float]] = field(default_factory=dict)


def _mean(values: list[float | None]) -> float:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else 0.0


def score(results: list[QuestionResult], abstain_threshold: float) -> dict[str, float]:
    stale = [q.stale() for q in results if q.stale() is not None]
    abstained = [q for q in results if q.top_score is None or q.top_score < abstain_threshold]
    correct = [q for q in abstained if not q.must_include]
    lat = sorted(q.latency_ms for q in results) or [0.0]
    p95 = statistics.quantiles(lat, n=100)[94] if len(lat) > 1 else lat[0]
    return {
        "recall@5": _mean([q.recall_at(5) for q in results]),
        "recall@10": _mean([q.recall_at(10) for q in results]),
        "mrr": _mean([q.reciprocal_rank() for q in results]),
        "stale_rate": (sum(stale) / len(stale)) if stale else 0.0,
        "abstention_precision": (len(correct) / len(abstained)) if abstained else 0.0,
        "isolation_violations": float(sum(1 for q in results if q.isolation_hits)),
        "p50_ms": statistics.median(lat),
        "p95_ms": p95,
        "questions": float(len(results)),
    }


async def ask(
    archive: TenantArchiveLike, questions: list[dict], labels: Labels
) -> list[QuestionResult]:
    out = []
    for q in questions:
        query = RecallQuery.model_validate(q["query"])
        start = time.perf_counter()
        result = await archive.recall(query)
        latency = (time.perf_counter() - start) * 1000
        ranked = [labels.labels_of(str(m.id), m.text) for m in result.memories]
        hits: list[str] = []
        if q["category"] == "task_isolation" and query.task_id:
            ws = await archive.get_working_set(query.task_id)
            texts = {norm(i.text) for i in ws.items}
            hits = [lab for lab in q["gold"]["must_exclude"] if labels.ws_text.get(lab) in texts]
            hits += [lab for lab in q["gold"]["must_exclude"] if any(lab in r for r in ranked)]
        out.append(
            QuestionResult(
                id=q["id"], category=q["category"], lang=q.get("lang", "en"), query=q["query"],
                must_include=q["gold"]["must_include"], must_exclude=q["gold"]["must_exclude"],
                ranked_labels=ranked,
                top_score=result.memories[0].score if result.memories else None,
                latency_ms=latency, isolation_hits=sorted(set(hits)),
                why=[m.why for m in result.memories[:3]],
            )
        )  # fmt: skip
    return out


async def run_suite(
    archive: TenantArchiveLike,
    suite: Path,
    *,
    drain: Drain | None = None,
    abstain_threshold: float = 0.0,
    now: datetime | None = None,
    meta: dict[str, Any] | None = None,
) -> SuiteResult:
    timeline = load_jsonl(suite / "timeline.jsonl")
    questions = load_jsonl(suite / "questions.jsonl")
    timeline, questions = shift_suite(timeline, questions, now or datetime.now(UTC))
    labels, errors = await replay(archive, timeline, drain=drain)
    results = await ask(archive, questions, labels)
    res = SuiteResult(
        questions=results,
        replay_errors=errors,
        meta={
            "suite": suite.name,
            "dataset_sha256": dataset_sha256(suite),
            "events": len(timeline),
            **(meta or {}),
        },  # fmt: skip
    )
    res.metrics = score(results, abstain_threshold)
    for cat in sorted({q.category for q in results}):
        res.by_category[cat] = score([q for q in results if q.category == cat], abstain_threshold)
    return res
