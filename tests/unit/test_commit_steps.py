from datetime import UTC, datetime
from uuid import uuid4

import pytest

from archive.commit.pipeline import normalize_predicate, scrub_outcome, validate
from archive.contracts import Learning, VerifiedOutcome
from archive.errors import ValidationFailed
from archive.graph.reconcile import ExistingFact, ObjectRef, bumped, decide

NOW = datetime(2026, 11, 6, tzinfo=UTC)


def fact(obj: ObjectRef, predicate="lives_in", group=None) -> ExistingFact:
    return ExistingFact(uuid4(), predicate, obj, NOW, 0.8, group)


def test_scrub_outcome_counts_every_field():
    o = VerifiedOutcome(
        outcome_id="o",
        verified_by="user",
        occurred_at=NOW,
        summary="wifi şifre: Kedi1234",
        agent_id="agent:x",
        learnings=[Learning(statement="key AKIAIOSFODNN7EXAMPLE", object="password: abc")],
    )
    clean, n = scrub_outcome(o)
    assert n == 3
    assert "Kedi1234" not in clean.summary and "AKIA" not in clean.learnings[0].statement
    assert clean.learnings[0].object == "password: [REDACTED:password]"
    assert o.summary == "wifi şifre: Kedi1234"  # input untouched


def test_validate_rejects_garbage():
    with pytest.raises(ValidationFailed):
        validate({"outcome": {"outcome_id": "x"}})


@pytest.mark.parametrize(
    ("raw", "norm"),
    [
        ("Lives In", "lives_in"),
        ("works-at", "works_at"),
        ("  ", "noted"),
        ("İLGİ_ALANI", "ilgi_alani"),
    ],
)
def test_normalize_predicate(raw, norm):
    assert normalize_predicate(raw) == norm


def test_decide_cases():
    ankara, izmir = ObjectRef(value="Ankara"), ObjectRef(value="izmir")
    assert decide(ObjectRef(value="ankara"), True, [fact(ankara)], []).decision == "duplicate"
    plan = decide(izmir, True, [fact(ankara)], [])
    assert plan.decision == "supersede" and len(plan.supersedes) == 1
    assert decide(izmir, False, [fact(ankara)], []).decision == "add"
    assert decide(izmir, True, [], []).decision == "add"
    tea = ObjectRef(value="tea")
    plan = decide(tea, False, [], [fact(tea, "dislikes")])
    assert plan.decision == "conflict" and plan.conflicts_with
    assert decide(tea, False, [], [fact(ObjectRef(value="coffee"), "dislikes")]).decision == "add"


def test_bump():
    assert bumped(0.8) == pytest.approx(0.82) and bumped(1.0) == 1.0
