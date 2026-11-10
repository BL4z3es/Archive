"""Memory Commit Pipeline steps (ARCHITECTURE §4): validate, scrub, extract, resolve,
reconcile, write. Each step is a function; `run` chains them.

Write rules:
- One transaction per outcome, under a per-tenant advisory lock (two commits
  never race on entity creation or supersession). Provenance, entities, facts,
  memories, embeddings and outbox events land together or not at all.
- Idempotent: if provenance for the `outcome_id` already exists, nothing is
  extracted or written and the earlier result is rebuilt from the rows it
  created (same ids; `deduplicated` is not recoverable and reads 0, and id
  order may differ). The check runs before extraction and again under the lock.
- Memory text (the eval label mapping relies on it, evals/README.md): a
  semantic memory's text is the learning's `statement`; a procedural memory's
  text is the procedure's `statement`; the outcome's episodic memory text is
  its `summary`. All scrubbed (R9).
- Supersede (ADR-0003): the old fact gets `valid_to = max(new.valid_from,
  old.valid_from)`, `status = 'superseded'`, `superseded_by`; its semantic
  memory mirrors it (I3, I4). A functional fact that is older than the current
  one is stored as already superseded by the current one, not made current.
- Duplicates bump confidence on the existing fact and its memory; the new
  outcome's provenance row and episodic memory record that it was seen again.
"""

from __future__ import annotations

import inspect
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from archive.commit.scrubber import scrub
from archive.config import Settings
from archive.contracts import (
    CommitResult,
    Embedder,
    ExtractedEntity,
    Extractor,
    Learning,
    VerifiedOutcome,
)
from archive.embed import registry
from archive.errors import ValidationFailed
from archive.graph import reconcile
from archive.graph.casefold import fold
from archive.graph.resolve import EntityResolver
from archive.store import outbox
from archive.store.locks import COMMIT_LOCK

DEFAULT_IMPORTANCE = 0.5

# predicates whose object is an entity, and that entity's kind
OBJECT_KIND: dict[str, str] = {
    "lives_in": "place", "born_in": "place", "located_in": "place", "visited": "place",
    "works_at": "org", "member_of": "org", "studies": "org", "leads": "org", "co_leads": "org",
    "competes_in": "event", "attended": "event",
    "works_on": "project", "current_project": "project",
    "friend_of": "person", "knows": "person", "family_of": "person", "spouse_of": "person",
    "uses_laptop": "thing", "owns": "thing", "uses": "thing", "part_of": "thing",
    "related_to": "thing",
}  # fmt: skip
# predicates whose subject is a person; any other subject starts as `thing`
PERSON_SUBJECT = frozenset({
    "lives_in", "works_at", "job_title", "born_on", "born_in", "nationality",
    "native_language", "spouse_of", "primary_email", "primary_phone", "preferred_name",
    "uses_laptop", "uses_os", "likes", "dislikes", "prefers", "knows", "friend_of",
    "family_of", "speaks", "visited", "interested_in", "skilled_in", "studies", "co_leads",
    "attended", "timezone",
})  # fmt: skip


# ------------------------------------------------------------------ steps ---


def validate(payload: dict[str, Any]) -> VerifiedOutcome:
    """Step 1: the payload is a VerifiedOutcome (or the job is unrecoverable)."""
    try:
        return VerifiedOutcome.model_validate(payload["outcome"])
    except Exception as exc:
        name = type(exc).__name__
        raise ValidationFailed(f"commit payload is not a VerifiedOutcome: {name}") from None


def _scrub_opt(value: str | None) -> tuple[str | None, int]:
    if value is None:
        return None, 0
    return scrub(value)


def scrub_learning(learning: Learning) -> tuple[Learning, int]:
    statement, a = scrub(learning.statement)
    subject, b = _scrub_opt(learning.subject)
    obj, c = _scrub_opt(learning.object)
    predicate, d = _scrub_opt(learning.predicate)
    copy = learning.model_copy(
        update={"statement": statement, "subject": subject, "object": obj, "predicate": predicate}
    )
    return copy, a + b + c + d


def scrub_outcome(outcome: VerifiedOutcome) -> tuple[VerifiedOutcome, int]:
    """Step 3 (also run at accept time, so the job payload never holds a secret)."""
    summary, total = scrub(outcome.summary)
    learnings = []
    for learning in outcome.learnings:
        clean, n = scrub_learning(learning)
        learnings.append(clean)
        total += n
    agent_id, n = _scrub_opt(outcome.agent_id)
    total += n
    copy = outcome.model_copy(
        update={"summary": summary, "learnings": learnings, "agent_id": agent_id}
    )
    return copy, total


@dataclass
class Extracted:
    learnings: list[Learning]
    entities: list[ExtractedEntity] = field(default_factory=list)
    model_id: str | None = None
    redactions: int = 0


async def extract(
    conn: AsyncConnection,
    outcome: VerifiedOutcome,
    extractor: Extractor | None,
    timezone: str = "Europe/Istanbul",
) -> Extracted:
    """Step 4: structured learnings as given, else ask the Extractor (output scrubbed)."""
    if outcome.learnings or extractor is None or not outcome.summary.strip():
        return Extracted(list(outcome.learnings))
    cur = await conn.execute(
        "SELECT content FROM episodes WHERE id = ANY(%s) ORDER BY occurred_at",
        (list(outcome.episode_ids),),
    )
    episodes = [r[0] for r in await cur.fetchall()]
    cur = await conn.execute(
        "SELECT canonical_name FROM entities WHERE merged_into IS NULL AND kind <> 'self' "
        "ORDER BY importance DESC, updated_at DESC LIMIT 200"
    )
    known = [r[0] for r in await cur.fetchall()]
    cur = await conn.execute("SELECT name FROM predicates ORDER BY name")
    predicates = [r[0] for r in await cur.fetchall()]
    # optional keywords, passed only to extractors that take them (the protocol is frozen):
    # relative dates resolve against when the outcome happened, never the wall clock (P-9)
    params = inspect.signature(extractor.extract).parameters
    extra: dict[str, Any] = {}
    if "predicates" in params:
        extra["predicates"] = predicates
    if "occurred_at" in params:
        extra["occurred_at"] = outcome.occurred_at
    if "timezone" in params:
        extra["timezone"] = timezone
    result = await extractor.extract(outcome.summary, episodes, known, **extra)
    total = 0
    learnings = []
    for learning in result.learnings:
        clean, n = scrub_learning(learning)
        learnings.append(clean)
        total += n
    entities = []
    for ent in result.entities:
        name, n = scrub(ent.name)
        summary, m = scrub(ent.summary)
        entities.append(ent.model_copy(update={"name": name, "summary": summary}))
        total += n + m
    return Extracted(learnings, entities, result.model_id or extractor.model_id, total)


def normalize_predicate(name: str) -> str:
    snake = re.sub(r"[^a-z0-9]+", "_", fold(name).strip()).strip("_")
    return snake or "noted"


# ----------------------------------------------------------------- write ---


@dataclass
class WriteState:
    created_memory_ids: list[UUID] = field(default_factory=list)
    created_fact_ids: list[UUID] = field(default_factory=list)
    superseded_fact_ids: list[UUID] = field(default_factory=list)
    deduplicated: int = 0
    conflicts: list[UUID] = field(default_factory=list)
    touched_entities: list[UUID] = field(default_factory=list)
    to_embed: list[tuple[UUID, str]] = field(default_factory=list)
    supersessions: list[dict[str, UUID]] = field(default_factory=list)

    def touch(self, *ids: UUID | None) -> None:
        for i in ids:
            if i is not None and i not in self.touched_entities:
                self.touched_entities.append(i)


async def _existing_result(
    conn: AsyncConnection, outcome_id: str, redactions: int
) -> CommitResult | None:
    cur = await conn.execute("SELECT id FROM provenance WHERE outcome_id = %s", (outcome_id,))
    row = await cur.fetchone()
    if row is None:
        return None
    prov = row[0]
    cur = await conn.execute(
        "SELECT id FROM memories WHERE provenance_id = %s ORDER BY recorded_at, id", (prov,)
    )
    memories = [r[0] for r in await cur.fetchall()]
    cur = await conn.execute(
        "SELECT id, conflict_group FROM facts WHERE provenance_id = %s ORDER BY recorded_at, id",
        (prov,),
    )
    facts = await cur.fetchall()
    fact_ids = [r[0] for r in facts]
    cur = await conn.execute(
        "SELECT id FROM facts WHERE superseded_by = ANY(%s) AND provenance_id <> %s ORDER BY id",
        (fact_ids, prov),
    )
    superseded = [r[0] for r in await cur.fetchall()]
    groups = sorted({r[1] for r in facts if r[1] is not None}, key=str)
    return CommitResult(
        outcome_id=outcome_id,
        created_memory_ids=memories,
        created_fact_ids=fact_ids,
        superseded_fact_ids=superseded,
        deduplicated=0,
        conflicts=groups,
        redactions=redactions,
    )


async def _ensure_predicate(conn: AsyncConnection, name: str) -> bool:
    await conn.execute(
        "INSERT INTO predicates (name, description) VALUES (%s, 'added by commit') "
        "ON CONFLICT (name) DO NOTHING",
        (name,),
    )
    cur = await conn.execute("SELECT functional FROM predicates WHERE name = %s", (name,))
    return (await cur.fetchone())[0]


async def _object_ref(
    conn: AsyncConnection, resolver: EntityResolver, predicate: str, learning: Learning
) -> reconcile.ObjectRef:
    raw = (learning.object or "").strip()
    if not raw:
        return reconcile.ObjectRef(value=learning.statement)
    kind = OBJECT_KIND.get(predicate)
    if kind is None:
        hit = await resolver.exact(fold(raw), "thing")
        if hit is None:
            return reconcile.ObjectRef(value=raw)
        return reconcile.ObjectRef(entity_id=hit)
    return reconcile.ObjectRef(entity_id=(await resolver.resolve(raw, kind)).id)


async def _insert_memory(
    conn: AsyncConnection,
    state: WriteState,
    *,
    kind: str,
    text: str,
    provenance_id: UUID,
    valid_from: datetime,
    importance: float,
    confidence: float = 0.8,
    fact_id: UUID | None = None,
    entity_ids: list[UUID] | None = None,
    episode_ids: list[UUID] | None = None,
    status: str = "active",
    valid_to: datetime | None = None,
    superseded_by: UUID | None = None,
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO memories (kind, text, text_folded, fact_id, entity_ids, episode_ids, "
        "importance, confidence, valid_from, valid_to, status, superseded_by, provenance_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            kind, text, fold(text), fact_id, entity_ids or [], episode_ids or [], importance,
            confidence, valid_from, valid_to, status, superseded_by, provenance_id,
        ),
    )  # fmt: skip
    memory_id = (await cur.fetchone())[0]
    state.created_memory_ids.append(memory_id)
    state.to_embed.append((memory_id, text))
    return memory_id


async def _insert_fact(
    conn: AsyncConnection,
    *,
    subject_id: UUID,
    predicate: str,
    obj: reconcile.ObjectRef,
    statement: str,
    confidence: float,
    valid_from: datetime,
    provenance_id: UUID,
    conflict_group: UUID | None = None,
    status: str = "active",
    valid_to: datetime | None = None,
    superseded_by: UUID | None = None,
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO facts (subject_id, predicate, object_id, object_value, statement, "
        "confidence, valid_from, valid_to, status, superseded_by, conflict_group, provenance_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            subject_id, predicate, obj.entity_id,
            None if obj.entity_id is not None else Jsonb(obj.value),
            statement, confidence, valid_from, valid_to, status, superseded_by, conflict_group,
            provenance_id,
        ),
    )  # fmt: skip
    return (await cur.fetchone())[0]


async def _memory_of_fact(conn: AsyncConnection, fact_id: UUID) -> UUID | None:
    cur = await conn.execute(
        "SELECT id FROM memories WHERE fact_id = %s AND kind = 'semantic' "
        "ORDER BY recorded_at DESC LIMIT 1",
        (fact_id,),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def _supersede(
    conn: AsyncConnection,
    state: WriteState,
    old: reconcile.ExistingFact,
    new_fact: UUID,
    new_memory: UUID,
    at: datetime,
) -> None:
    valid_to = max(at, old.valid_from)
    await conn.execute(
        "UPDATE facts SET status = 'superseded', valid_to = %s, superseded_by = %s "
        "WHERE id = %s AND status = 'active'",
        (valid_to, new_fact, old.id),
    )
    old_memory = await _memory_of_fact(conn, old.id)
    if old_memory is not None:
        await conn.execute(
            "UPDATE memories SET status = 'superseded', valid_to = %s, superseded_by = %s "
            "WHERE id = %s AND status = 'active'",
            (valid_to, new_memory, old_memory),
        )
    state.superseded_fact_ids.append(old.id)
    state.supersessions.append(
        {"old_id": old_memory or old.id, "new_id": new_memory, "old_fact_id": old.id,
         "new_fact_id": new_fact}
    )  # fmt: skip


async def _write_fact_learning(
    conn: AsyncConnection,
    state: WriteState,
    resolver: EntityResolver,
    learning: Learning,
    outcome: VerifiedOutcome,
    provenance_id: UUID,
) -> None:
    predicate = normalize_predicate(learning.predicate or "noted")
    functional = await _ensure_predicate(conn, predicate)
    subject_kind = "person" if predicate in PERSON_SUBJECT else "thing"
    subject = await resolver.resolve(learning.subject or "self", subject_kind)
    obj = await _object_ref(conn, resolver, predicate, learning)
    state.touch(subject.id, obj.entity_id)
    valid_from = learning.valid_from or outcome.occurred_at
    importance = outcome.importance_hint if outcome.importance_hint is not None else 0.5
    plan = await reconcile.plan_for(conn, subject.id, predicate, functional, obj)

    if plan.decision == "duplicate" and plan.duplicate_of is not None:
        dup = plan.duplicate_of
        await conn.execute(
            "UPDATE facts SET confidence = %s WHERE id = %s",
            (reconcile.bumped(dup.confidence), dup.id),
        )
        await conn.execute(
            "UPDATE memories SET confidence = %s WHERE fact_id = %s AND status = 'active'",
            (reconcile.bumped(dup.confidence), dup.id),
        )
        state.deduplicated += 1
        return

    newer = [f for f in plan.supersedes if f.valid_from > valid_from]
    if plan.decision == "supersede" and newer:
        # Older news about a functional predicate: history, not the current value.
        successor = min(newer, key=lambda f: f.valid_from)
        succ_memory = await _memory_of_fact(conn, successor.id)
        fact_id = await _insert_fact(
            conn, subject_id=subject.id, predicate=predicate, obj=obj,
            statement=learning.statement, confidence=learning.confidence,
            valid_from=valid_from, provenance_id=provenance_id, status="superseded",
            valid_to=successor.valid_from, superseded_by=successor.id,
        )  # fmt: skip
        state.created_fact_ids.append(fact_id)
        await _insert_memory(
            conn, state, kind="semantic", text=learning.statement, provenance_id=provenance_id,
            valid_from=valid_from, importance=importance, confidence=learning.confidence,
            fact_id=fact_id, entity_ids=[i for i in (subject.id, obj.entity_id) if i],
            status="superseded", valid_to=successor.valid_from,
            superseded_by=succ_memory,
        )  # fmt: skip
        older = [f for f in plan.supersedes if f.valid_from <= valid_from]
        if not older:
            return
        plan = reconcile.Plan("supersede", supersedes=older)

    group: UUID | None = None
    if plan.decision == "conflict":
        group = next((f.conflict_group for f in plan.conflicts_with if f.conflict_group), None)
        group = group or uuid.uuid4()
        await conn.execute(
            "UPDATE facts SET conflict_group = %s WHERE id = ANY(%s)",
            (group, [f.id for f in plan.conflicts_with]),
        )
        if group not in state.conflicts:
            state.conflicts.append(group)

    fact_id = await _insert_fact(
        conn, subject_id=subject.id, predicate=predicate, obj=obj,
        statement=learning.statement, confidence=learning.confidence, valid_from=valid_from,
        provenance_id=provenance_id, conflict_group=group,
    )  # fmt: skip
    state.created_fact_ids.append(fact_id)
    memory_id = await _insert_memory(
        conn, state, kind="semantic", text=learning.statement, provenance_id=provenance_id,
        valid_from=valid_from, importance=importance, confidence=learning.confidence,
        fact_id=fact_id, entity_ids=[i for i in (subject.id, obj.entity_id) if i],
    )  # fmt: skip
    if plan.decision == "supersede":
        for old in plan.supersedes:
            await _supersede(conn, state, old, fact_id, memory_id, valid_from)


async def write(
    conn: AsyncConnection,
    outcome: VerifiedOutcome,
    extracted: Extracted,
    redactions: int,
    embedder: Embedder,
    settings: Settings,
) -> CommitResult:
    """Steps 5 to 7 in one transaction under the tenant's commit lock."""
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (COMMIT_LOCK,))
        previous = await _existing_result(conn, outcome.outcome_id, redactions)
        if previous is not None:
            return previous
        record = await registry.ensure_active(conn, embedder)
        cur = await conn.execute(
            "INSERT INTO provenance (source_kind, verified_by, outcome_id, task_id, agent_id, "
            "episode_ids, extractor_model) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                "user_statement" if outcome.verified_by == "user" else "verified_outcome",
                outcome.verified_by, outcome.outcome_id, outcome.task_id, outcome.agent_id,
                list(outcome.episode_ids), extracted.model_id,
            ),
        )  # fmt: skip
        provenance_id = (await cur.fetchone())[0]
        resolver = EntityResolver(
            conn, embedder, record, settings.resolve_trgm_threshold,
            settings.resolve_vector_threshold,
        )  # fmt: skip
        state = WriteState()
        for ent in extracted.entities:
            state.touch((await resolver.resolve(ent.name, ent.kind)).id)
        importance = (
            outcome.importance_hint if outcome.importance_hint is not None else DEFAULT_IMPORTANCE
        )
        for learning in extracted.learnings:
            if learning.kind == "procedure":
                subject = await resolver.resolve(learning.subject) if learning.subject else None
                state.touch(subject.id if subject else None)
                await _insert_memory(
                    conn, state, kind="procedural", text=learning.statement,
                    provenance_id=provenance_id, valid_from=learning.valid_from
                    or outcome.occurred_at, importance=importance,
                    confidence=learning.confidence, entity_ids=[subject.id] if subject else [],
                )  # fmt: skip
            else:
                await _write_fact_learning(conn, state, resolver, learning, outcome, provenance_id)
        if outcome.summary.strip():
            await _insert_memory(
                conn, state, kind="episodic", text=outcome.summary, provenance_id=provenance_id,
                valid_from=outcome.occurred_at, importance=importance,
                entity_ids=list(state.touched_entities), episode_ids=list(outcome.episode_ids),
            )  # fmt: skip
        if state.to_embed:
            vectors = await embedder.embed_documents([t for _, t in state.to_embed])
            await registry.write_vectors(conn, record, [i for i, _ in state.to_embed], vectors)
        for event in state.supersessions:
            await outbox.emit(conn, "memory.superseded", event)
        await outbox.emit(
            conn,
            "memory.committed",
            {
                "outcome_id": outcome.outcome_id,
                "created_memory_ids": state.created_memory_ids,
                "created_fact_ids": state.created_fact_ids,
                "superseded_fact_ids": state.superseded_fact_ids,
            },
        )
        return CommitResult(
            outcome_id=outcome.outcome_id,
            created_memory_ids=state.created_memory_ids,
            created_fact_ids=state.created_fact_ids,
            superseded_fact_ids=state.superseded_fact_ids,
            deduplicated=state.deduplicated,
            conflicts=state.conflicts,
            redactions=redactions + extracted.redactions,
        )


async def run(
    conn: AsyncConnection,
    payload: dict[str, Any],
    embedder: Embedder,
    extractor: Extractor | None,
    settings: Settings,
) -> CommitResult:
    outcome = validate(payload)
    outcome, redactions = scrub_outcome(outcome)
    redactions += int(payload.get("redactions", 0))
    previous = await _existing_result(conn, outcome.outcome_id, redactions)
    if previous is not None:  # seen: no second extraction call (ARCHITECTURE §4 step 1)
        return previous
    extracted = await extract(conn, outcome, extractor, settings.timezone)
    return await write(conn, outcome, extracted, redactions, embedder, settings)
