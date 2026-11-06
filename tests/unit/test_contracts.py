"""Contracts round-trip through JSON, validators reject bad input, the facade
names the implementing task for anything not built yet."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

import archive
from archive import contracts as c
from archive import errors
from archive.core import IMPLEMENTATIONS, TenantArchive, load

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=UTC)
U = uuid4()

FACT = c.FactView(
    id=U,
    subject_id=U,
    predicate="lives_in",
    object_id=None,
    object_value="Ankara",
    statement="Ayla lives in Ankara.",
    confidence=0.8,
    valid_from=NOW,
    valid_to=None,
    recorded_at=NOW,
    status="active",
)
ENTITY = c.EntityView(
    id=U,
    kind="person",
    canonical_name="Ayla Demir",
    aliases=["Ayla"],
    summary="",
    attributes={},
    importance=0.5,
    facts=[FACT],
)
ITEM = c.WorkingSetItem(
    id=U,
    memory_id=None,
    inline_text="note",
    text="note",
    pinned=True,
    score=0.0,
    tokens=2,
    added_at=NOW,
)
RESULT = c.CommitResult(
    outcome_id="o1",
    created_memory_ids=[U],
    created_fact_ids=[U],
    superseded_fact_ids=[],
    deduplicated=0,
    conflicts=[],
    redactions=1,
)

SAMPLES: list[BaseModel] = [
    c.EpisodeIn(occurred_at=NOW, source="email", actor="user", content="İstanbul'a taşındım"),
    c.EpisodeRef(id=U, recorded_at=NOW),
    c.Learning(statement="Ayla lives in Ankara", subject="Ayla", predicate="lives_in"),
    c.VerifiedOutcome(
        outcome_id="o1",
        verified_by="user",
        occurred_at=NOW,
        summary="s",
        learnings=[c.Learning(statement="x")],
        episode_ids=[U],
        importance_hint=0.7,
    ),
    c.CommitAccepted(job_id=U, duplicate=False),
    RESULT,
    c.CommitStatus(job_id=U, status="done", result=RESULT),
    c.JobRef(job_id=U, kind="consolidate"),
    c.JobStatus(job_id=U, kind="forget", status="failed", attempts=5, error="boom"),
    c.RecallQuery(text="where", kinds=["semantic"], as_of=NOW, token_budget=500, task_id="t"),
    c.RecalledMemory(
        id=U,
        kind="semantic",
        text="t",
        score=0.1,
        valid_from=NOW,
        valid_to=None,
        entity_ids=[U],
        why={"rrf": 0.1},
    ),
    c.RecallResult(memories=[], tokens=0, latency_ms=1.5),
    c.WorkingSetOpen(task_id="t", parent_task_id="p"),
    c.WorkingSetAdd(memory_id=U, pinned=True),
    ITEM,
    c.WorkingSet(
        task_id="t", goal="g", state={"a": 1}, token_budget=10, tokens_used=2, items=[ITEM]
    ),
    c.RehydrateRequest(task_id="t", token_budget=256, format="json"),
    c.ContextPack(
        task_id="t", format="text", content="x", sections={"task": 1}, tokens=1, source_ids=[U]
    ),
    c.FeedbackSignalIn(kind="re_ask", occurred_at=NOW, memory_ids=[U]),
    c.SignalRef(id=U, warnings=["unknown memory id"]),
    c.ConsolidateRequest(window_from=NOW, window_to=NOW),
    c.ConsolidationReport(
        run_id=U,
        started_at=NOW,
        finished_at=NOW,
        window_from=NOW,
        window_to=NOW,
        stats={},
        report="",
    ),
    c.ForgetRequest(text_match="secret", confirmed=True),
    FACT,
    ENTITY,
    c.GraphView(root_id=U, depth=1, as_of=None, entities=[ENTITY], facts=[FACT]),
    c.ProvenanceSummary(
        id=U,
        source_kind="verified_outcome",
        verified_by="user",
        outcome_id="o1",
        task_id=None,
        agent_id=None,
        extractor_model=None,
        episode_count=2,
        created_at=NOW,
    ),
    c.GraphBundle(
        exported_at=NOW,
        root_entity_ids=[U],
        depth=1,
        entities=[ENTITY],
        facts=[FACT],
        provenance=[],
    ),
    c.ExtractedEntity(name="Ayla", kind="person"),
    c.ExtractionResult(entities=[c.ExtractedEntity(name="Ayla")], learnings=[], model_id="m"),
    c.OutboxEvent(id=1, type="episode.logged", payload={"episode_id": str(U)}, created_at=NOW),
]


def test_every_model_has_a_sample():
    models = {
        obj
        for name, obj in vars(c).items()
        if inspect.isclass(obj)
        and issubclass(obj, BaseModel)
        and obj.__module__ == c.__name__
        and not name.startswith("_")
    }
    assert models == {type(s) for s in SAMPLES}


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: type(s).__name__)
def test_json_round_trip(sample: BaseModel):
    again = type(sample).model_validate_json(sample.model_dump_json())
    assert again == sample


def test_inputs_forbid_unknown_fields():
    with pytest.raises(ValidationError):
        c.EpisodeIn(occurred_at=NOW, source="email", actor="user", content="x", colour="red")


def test_naive_input_datetimes_become_utc():
    ep = c.EpisodeIn(occurred_at=datetime(2026, 1, 1, 9), source="user", actor="user", content="x")
    assert ep.occurred_at.tzinfo is UTC


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"memory_id": U, "inline_text": "both"}],
)
def test_working_set_add_needs_exactly_one(kwargs):
    with pytest.raises(ValidationError):
        c.WorkingSetAdd(**kwargs)


def test_forget_needs_a_selector_but_not_confirmation():
    with pytest.raises(ValidationError):
        c.ForgetRequest(confirmed=True)
    with pytest.raises(ValidationError):
        c.ForgetRequest(text_match="   ", confirmed=True)
    assert c.ForgetRequest(memory_ids=[U], confirmed=False).confirmed is False


@pytest.mark.parametrize("k", [0, 101, -1])
def test_recall_k_bounds(k):
    with pytest.raises(ValidationError):
        c.RecallQuery(text="x", k=k)


def test_recall_k_edges_ok():
    assert c.RecallQuery(text="x", k=1).k == 1 and c.RecallQuery(text="x", k=100).k == 100


@pytest.mark.parametrize(
    "factory",
    [
        lambda: c.EpisodeIn(occurred_at=NOW, source="fax", actor="u", content="x"),
        lambda: c.VerifiedOutcome(
            outcome_id="o", verified_by="nightly", occurred_at=NOW, summary=""
        ),
        lambda: c.VerifiedOutcome(outcome_id="", verified_by="user", occurred_at=NOW, summary=""),
        lambda: c.Learning(statement="x", confidence=1.5),
        lambda: c.FeedbackSignalIn(kind="like", occurred_at=NOW),
        lambda: c.RehydrateRequest(task_id="t", token_budget=0),
        lambda: c.WorkingSetOpen(task_id="t", token_budget=0),
    ],
)
def test_validators_reject(factory):
    with pytest.raises(ValidationError):
        factory()


def test_package_reexports():
    assert archive.TenantArchive is TenantArchive
    for name in c.__all__:
        assert getattr(archive, name) is getattr(c, name)


def test_protocols_runtime_checkable():
    class E:
        embedder_id = "fake@0:4"
        dim = 4

        async def embed_documents(self, texts):
            return [[0.0] * 4 for _ in texts]

        async def embed_query(self, text):
            return [0.0] * 4

    assert isinstance(E(), c.Embedder)
    assert not isinstance(object(), c.Embedder)


def test_errors_carry_http_status():
    expected = {
        errors.ArchiveError: 500,
        errors.TenantNotFound: 404,
        errors.TenantUnavailable: 503,
        errors.ValidationFailed: 422,
        errors.NotConfirmed: 409,
        errors.WorkingSetNotFound: 404,
        errors.BudgetExceeded: 413,
        errors.EmbedderMismatch: 500,
    }
    for cls, status in expected.items():
        assert cls.http_status == status
        assert issubclass(cls, errors.ArchiveError)
        assert errors.ERRORS_BY_CODE[cls.code] is cls


def test_load_names_task_for_missing_module():
    with pytest.raises(NotImplementedError, match="T-999"):
        load("archive.nonexistent.service", "f", "T-999")
    with pytest.raises(NotImplementedError, match="T-998"):
        load("archive.config", "no_such_function", "T-998")


def test_load_reraises_missing_dependency(tmp_path, monkeypatch):
    (tmp_path / "brokenmod_t002.py").write_text("import surely_not_installed_pkg\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ModuleNotFoundError):
        load("brokenmod_t002", "f", "T-997")


def test_facade_covers_api_methods():
    api = {
        "log_episode", "commit", "commit_status", "recall", "open_working_set",
        "add_to_working_set", "get_working_set", "close_working_set", "rehydrate", "signal",
        "consolidate", "latest_consolidation", "forget", "entity", "neighbors", "export_subgraph",
    }  # fmt: skip
    assert api <= set(IMPLEMENTATIONS)
    for name in IMPLEMENTATIONS:
        assert inspect.iscoroutinefunction(getattr(TenantArchive, name))


async def test_unimplemented_method_names_task(monkeypatch):
    monkeypatch.setitem(
        IMPLEMENTATIONS, "signal", ("archive.signals.nothing_here", "signal", "T-015")
    )
    tenant = TenantArchive(person_id="p", pool=None, settings=None)  # type: ignore[arg-type]
    with pytest.raises(NotImplementedError, match="T-015"):
        await tenant.signal(c.FeedbackSignalIn(kind="re_ask", occurred_at=NOW))
