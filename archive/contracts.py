"""Archive's contracts: the models and protocols of context/API.md, as code.

Frozen after T-002 (RULES R1): changing a field name, type or default here
needs an ADR approved by the architect agent. Field names are the contract.

Inputs (`*In`, queries, requests) forbid unknown fields; outputs ignore them. Naive datetimes on
inputs are taken as UTC, so a timestamp never silently picks up the database
session's time zone.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Source = Literal[
    "voice",
    "dashboard",
    "whatsapp",
    "email",
    "calendar",
    "news",
    "scheduler",
    "agent",
    "tool",
    "user",
]
Verifier = Literal["tests_confirmations", "adhoc_agent", "harness_boss", "user"]
MemoryKind = Literal["episodic", "semantic", "procedural", "summary"]
LearningKind = Literal["fact", "procedure", "preference", "event"]
EntityKind = Literal["person", "org", "place", "project", "thing", "concept", "event", "self"]
JobKind = Literal["commit", "consolidate", "reembed", "forget"]
JobState = Literal["queued", "running", "done", "failed"]
SignalKind = Literal[
    "correction",
    "override",
    "re_ask",
    "ignored_scheduled_task",
    "explicit_positive",
    "explicit_negative",
]
RowStatus = Literal["active", "superseded", "retracted"]


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class _In(BaseModel):
    """Base for inputs: unknown fields are rejected, naive datetimes become UTC."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="after")
    @classmethod
    def _aware(cls, v: Any) -> Any:
        return _utc(v) if isinstance(v, datetime) else v


class _Out(BaseModel):
    """Base for outputs: unknown fields are ignored, so an older client still parses."""

    model_config = ConfigDict(extra="ignore")


# --------------------------------------------------------------- episodes ---


class EpisodeIn(_In):
    occurred_at: datetime
    source: Source
    actor: str  # "user" | "axiom" | "agent:<id>" | "external:<name>"
    content: str
    task_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EpisodeRef(_Out):
    id: UUID
    recorded_at: datetime


# ---------------------------------------------------------------- commits ---


class Learning(_In):
    statement: str  # natural language
    kind: LearningKind = "fact"
    subject: str | None = None  # entity name, if known
    predicate: str | None = None
    object: str | None = None  # entity name or literal
    valid_from: datetime | None = None
    confidence: float = Field(0.8, ge=0, le=1)


class VerifiedOutcome(_In):
    outcome_id: str = Field(min_length=1)  # idempotency key, unique per outcome
    verified_by: Verifier
    task_id: str | None = None
    agent_id: str | None = None
    occurred_at: datetime
    summary: str  # what happened, becomes an episodic memory
    learnings: list[Learning] = Field(default_factory=list)  # empty: Extractor derives them
    episode_ids: list[UUID] = Field(default_factory=list)
    importance_hint: float | None = Field(None, ge=0, le=1)


class CommitAccepted(_Out):
    job_id: UUID
    duplicate: bool  # true if outcome_id was already committed


class CommitResult(_Out):
    outcome_id: str
    created_memory_ids: list[UUID]
    created_fact_ids: list[UUID]
    superseded_fact_ids: list[UUID]
    deduplicated: int
    conflicts: list[UUID]  # conflict_group ids
    redactions: int


class CommitStatus(_Out):
    job_id: UUID
    status: JobState
    result: CommitResult | None = None
    error: str | None = None


class JobRef(_Out):
    job_id: UUID
    kind: JobKind
    status: JobState = "queued"
    duplicate: bool = False  # an equivalent job (same dedupe key) already existed


class JobStatus(_Out):
    job_id: UUID
    kind: JobKind
    status: JobState
    attempts: int
    result: dict[str, Any] | None = None
    error: str | None = None


# ----------------------------------------------------------------- recall ---


class RecallQuery(_In):
    text: str
    k: int = Field(10, ge=1, le=100)
    kinds: list[MemoryKind] | None = None
    entities: list[str] = Field(default_factory=list)  # names or ids to bias toward
    as_of: datetime | None = None
    token_budget: int | None = Field(None, gt=0)
    task_id: str | None = None  # if set, results are added to this working set
    include_superseded: bool = False


class RecalledMemory(_Out):
    id: UUID
    kind: str
    text: str
    score: float
    valid_from: datetime
    valid_to: datetime | None
    entity_ids: list[UUID]
    why: dict[str, float]  # per-retriever ranks + multipliers, for debugging/evals


class RecallResult(_Out):
    memories: list[RecalledMemory]
    tokens: int
    latency_ms: float


# ----------------------------------------------------------- working sets ---


class WorkingSetOpen(_In):
    task_id: str = Field(min_length=1)
    goal: str = ""
    token_budget: int = Field(4000, gt=0)
    ttl_seconds: int = Field(86400, gt=0)
    parent_task_id: str | None = None


class WorkingSetAdd(_In):
    memory_id: UUID | None = None
    inline_text: str | None = None  # exactly one of memory_id / inline_text
    pinned: bool = False
    score: float = 0.0

    @model_validator(mode="after")
    def _exactly_one(self) -> WorkingSetAdd:
        if (self.memory_id is None) == (self.inline_text is None):
            raise ValueError("exactly one of memory_id or inline_text is required")
        return self


class WorkingSetItem(_Out):
    id: UUID
    memory_id: UUID | None
    inline_text: str | None
    text: str  # the memory's text, or the inline note
    pinned: bool
    score: float
    tokens: int
    added_at: datetime
    inherited_from: str | None = None  # parent task_id for a parent's pinned item


class WorkingSet(_Out):
    task_id: str
    goal: str
    state: dict[str, Any]
    token_budget: int
    tokens_used: int
    items: list[WorkingSetItem]


# ------------------------------------------------------------- rehydrate ---


class RehydrateRequest(_In):
    task_id: str
    token_budget: int = Field(gt=0)
    format: Literal["text", "json"] = "text"
    recall_query: str | None = None  # defaults to the working set goal


class ContextPack(_Out):
    task_id: str
    format: str
    content: str  # deterministic
    sections: dict[str, int]  # section -> tokens
    tokens: int
    source_ids: list[UUID]


# --------------------------------------------------------------- signals ---


class FeedbackSignalIn(_In):
    kind: SignalKind
    occurred_at: datetime
    task_id: str | None = None
    memory_ids: list[UUID] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class SignalRef(_Out):
    id: UUID
    warnings: list[str] = Field(default_factory=list)  # e.g. unknown memory ids, ignored


# --------------------------------------------------------- consolidation ---


class ConsolidateRequest(_In):
    window_from: datetime | None = None  # default: the previous run's window_to, else 24 h ago
    window_to: datetime | None = None  # default: now


class ConsolidationReport(_Out):
    run_id: UUID
    started_at: datetime
    finished_at: datetime | None
    window_from: datetime
    window_to: datetime
    stats: dict[str, Any]
    report: str


# ---------------------------------------------------------------- forget ---


class ForgetRequest(_In):
    memory_ids: list[UUID] = Field(default_factory=list)
    entity_ids: list[UUID] = Field(default_factory=list)  # entity, its facts, sole-ref memories
    text_match: str | None = None
    confirmed: bool  # must be True; Authorization Gate confirmed with the user

    @model_validator(mode="after")
    def _some_selector(self) -> ForgetRequest:
        if not (self.memory_ids or self.entity_ids or (self.text_match or "").strip()):
            raise ValueError("at least one of memory_ids, entity_ids, text_match is required")
        return self


# ----------------------------------------------------------------- graph ---


class FactView(_Out):
    id: UUID
    subject_id: UUID
    predicate: str
    object_id: UUID | None
    object_value: Any | None
    statement: str
    confidence: float
    valid_from: datetime
    valid_to: datetime | None
    recorded_at: datetime
    status: RowStatus
    conflict_group: UUID | None = None


class EntityView(_Out):
    id: UUID
    kind: str
    canonical_name: str
    aliases: list[str]
    summary: str
    attributes: dict[str, Any]
    importance: float
    merged_into: UUID | None = None
    facts: list[FactView] = Field(default_factory=list)  # current facts with this subject


class GraphView(_Out):
    root_id: UUID
    depth: int
    as_of: datetime | None
    entities: list[EntityView]  # without their facts; edges are in `facts`
    facts: list[FactView]


class ProvenanceSummary(_Out):
    id: UUID
    source_kind: str
    verified_by: str
    outcome_id: str | None
    task_id: str | None
    agent_id: str | None
    extractor_model: str | None
    episode_count: int
    created_at: datetime


class GraphBundle(_Out):
    format: Literal["archive.graphbundle"] = "archive.graphbundle"
    version: int = 1
    exported_at: datetime
    root_entity_ids: list[UUID]
    depth: int
    entities: list[EntityView]
    facts: list[FactView]
    provenance: list[ProvenanceSummary]  # summaries only: never episode text


# ------------------------------------------------------------ extraction ---


class _Lenient(_In):
    """Extractor output: an LLM may add keys; they are dropped, not fatal."""

    model_config = ConfigDict(extra="ignore")


class ExtractedEntity(_Lenient):
    name: str = Field(min_length=1)  # original language and spelling
    kind: EntityKind = "thing"
    aliases: list[str] = Field(default_factory=list)
    summary: str = ""


class ExtractionResult(_Lenient):
    entities: list[ExtractedEntity] = Field(default_factory=list)
    learnings: list[Learning] = Field(default_factory=list)  # facts, procedures, preferences
    model_id: str | None = None


# ---------------------------------------------------------------- outbox ---


class OutboxEvent(_Out):
    id: int
    type: str
    payload: dict[str, Any]  # ids and counts only, never content (I8)
    created_at: datetime


# ------------------------------------------------------------- protocols ---


@runtime_checkable
class Embedder(Protocol):
    embedder_id: str
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


@runtime_checkable
class Extractor(Protocol):
    model_id: str

    async def extract(
        self, summary: str, episodes: list[str], known_entities: list[str]
    ) -> ExtractionResult: ...


@runtime_checkable
class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


@runtime_checkable
class EventSink(Protocol):  # outbox dispatcher target
    async def deliver(self, events: list[OutboxEvent]) -> None: ...


__all__ = [
    "CommitAccepted",
    "CommitResult",
    "CommitStatus",
    "ConsolidateRequest",
    "ConsolidationReport",
    "ContextPack",
    "Embedder",
    "EntityView",
    "EpisodeIn",
    "EpisodeRef",
    "EventSink",
    "ExtractedEntity",
    "ExtractionResult",
    "Extractor",
    "FactView",
    "FeedbackSignalIn",
    "ForgetRequest",
    "GraphBundle",
    "GraphView",
    "JobRef",
    "JobStatus",
    "Learning",
    "OutboxEvent",
    "ProvenanceSummary",
    "RecallQuery",
    "RecallResult",
    "RecalledMemory",
    "RehydrateRequest",
    "SignalRef",
    "TokenCounter",
    "VerifiedOutcome",
    "WorkingSet",
    "WorkingSetAdd",
    "WorkingSetItem",
    "WorkingSetOpen",
]
