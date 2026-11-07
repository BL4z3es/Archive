"""Reconciler: decide what a candidate fact does to the graph (ARCHITECTURE §4 step 6).

For a candidate (subject, predicate, object) against the active, current facts
with the same subject and predicate:

| Case | Decision |
|---|---|
| same object | `duplicate`: bump the existing fact's confidence, write nothing new |
| functional predicate, different object | `supersede` every current fact (ADR-0003) |
| multi-valued predicate | `add` |
| opposite predicate (likes vs dislikes), same object | `conflict`: add, one `conflict_group` |

The decision is pure (`decide`); writing it happens in the commit pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection

from archive.graph.casefold import fold

Decision = Literal["duplicate", "supersede", "add", "conflict"]

CONTRADICTS: dict[str, str] = {"likes": "dislikes", "dislikes": "likes"}
CONFIDENCE_BUMP = 0.1  # duplicate: confidence moves this fraction of the way to 1


@dataclass(frozen=True)
class ObjectRef:
    """A fact's object: an entity id or a JSON literal (exactly one)."""

    entity_id: UUID | None = None
    value: Any = None

    def key(self) -> tuple[str, str]:
        if self.entity_id is not None:
            return ("entity", str(self.entity_id))
        return ("value", fold(str(self.value)))  # R15: İzmir == izmir


@dataclass
class ExistingFact:
    id: UUID
    predicate: str
    object: ObjectRef
    valid_from: datetime
    confidence: float
    conflict_group: UUID | None


@dataclass
class Plan:
    decision: Decision
    duplicate_of: ExistingFact | None = None
    supersedes: list[ExistingFact] = field(default_factory=list)
    conflicts_with: list[ExistingFact] = field(default_factory=list)


def bumped(confidence: float) -> float:
    return min(1.0, confidence + CONFIDENCE_BUMP * (1.0 - confidence))


def decide(
    obj: ObjectRef,
    functional: bool,
    same_predicate: list[ExistingFact],
    contradicting: list[ExistingFact],
) -> Plan:
    for fact in same_predicate:
        if fact.object.key() == obj.key():
            return Plan("duplicate", duplicate_of=fact)
    opposed = [f for f in contradicting if f.object.key() == obj.key()]
    if opposed:
        return Plan("conflict", conflicts_with=opposed)
    if functional and same_predicate:
        return Plan("supersede", supersedes=list(same_predicate))
    return Plan("add")


CURRENT = """
SELECT id, predicate, object_id, object_value, valid_from, confidence, conflict_group
FROM facts
WHERE subject_id = %s AND predicate = ANY(%s) AND status = 'active' AND valid_to IS NULL
ORDER BY valid_from, id
"""


async def current_facts(
    conn: AsyncConnection, subject_id: UUID, predicates: list[str]
) -> list[ExistingFact]:
    cur = await conn.execute(CURRENT, (subject_id, predicates))
    return [
        ExistingFact(
            id=r[0],
            predicate=r[1],
            object=ObjectRef(entity_id=r[2], value=r[3] if r[2] is None else None),
            valid_from=r[4],
            confidence=r[5],
            conflict_group=r[6],
        )
        for r in await cur.fetchall()
    ]


async def plan_for(
    conn: AsyncConnection, subject_id: UUID, predicate: str, functional: bool, obj: ObjectRef
) -> Plan:
    opposite = CONTRADICTS.get(predicate)
    preds = [predicate] + ([opposite] if opposite else [])
    facts = await current_facts(conn, subject_id, preds)
    same = [f for f in facts if f.predicate == predicate]
    contra = [f for f in facts if f.predicate == opposite]
    return decide(obj, functional, same, contra)
