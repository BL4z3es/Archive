"""Integration tests for the forget path (T-019): hard delete, R5.

Needs the dev cluster; skipped automatically when it is unreachable
(tests/conftest.py). Pattern follows test_commit_pipeline.py: Archive.connect
with FakeEmbedder, commit + drain, rows checked with SQL, invariants via
explain_invariants.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import (
    EpisodeIn,
    ForgetRequest,
    Learning,
    RecallQuery,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.embed import FakeEmbedder, registry
from archive.errors import NotConfirmed, ValidationFailed
from archive.forget import core as forget_core
from archive.forget import jobs as forget_jobs
from tests.integration.invariants import explain_invariants

T0 = datetime(2026, 3, 1, tzinfo=UTC)


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


def outcome(oid: str, *learnings: Learning, days: int = 0, summary: str | None = None, **kw):
    return VerifiedOutcome(
        outcome_id=oid,
        verified_by="user",
        occurred_at=T0 + timedelta(days=days),
        summary=summary if summary is not None else f"summary of {oid}",
        learnings=list(learnings),
        **kw,
    )


def lives(city: str, days: int = 0, who: str = "Deniz Aydin") -> Learning:
    return Learning(
        statement=f"{who} lives in {city}.",
        subject=who,
        predicate="lives_in",
        object=city,
        valid_from=T0 + timedelta(days=days),
    )


async def commit_and_drain(brain, o):
    acc = await brain.commit(o)
    await commit_jobs.drain(brain)
    return acc, await brain.commit_status(acc.job_id)


async def rows(brain, query, *args):
    async with brain.pool.connection() as c:
        cur = await c.execute(query, args)
        return await cur.fetchall()


async def one(brain, query, *args):
    got = await rows(brain, query, *args)
    assert len(got) == 1, got
    return got[0]


async def invariants(brain) -> dict:
    async with brain.pool.connection() as c:
        return await explain_invariants(c)


async def forget_now(brain, request=None, **kw) -> dict:
    """Enqueue one forget job through the facade and drain it; returns the job result."""
    req = request if request is not None else ForgetRequest(**kw)
    ref = await brain.forget(req)
    assert ref.kind == "forget" and not ref.duplicate
    await drain_forget(brain)
    return await job_result(brain, ref.job_id)


async def drain_forget(brain) -> None:
    from archive.store import jobs as store_jobs

    while True:
        async with brain.pool.connection() as conn:
            job = await store_jobs.claim(conn, ["forget"], brain.settings.job_lease_seconds)
            if job is None:
                return
            result = await forget_jobs.handle(conn, job.payload, tenant=brain)
            await store_jobs.complete(conn, job.id, result)


async def job_result(brain, job_id) -> dict:
    from archive.store import jobs as store_jobs

    async with brain.pool.connection() as c:
        job = await store_jobs.get(c, job_id)
    assert job is not None and job.status == "done", (
        job.status if job else None,
        job.error if job else None,
    )
    return job.result


def expected_hash(req: ForgetRequest) -> str:
    return forget_core.selector_hash(req)


async def test_not_confirmed_raises(archive):
    brain = await archive.for_person("forget-confirm")
    await commit_and_drain(brain, outcome("c1", lives("Ankara")))
    with pytest.raises(NotConfirmed):
        await brain.forget(ForgetRequest(text_match="Ankara", confirmed=False))
    n = (await one(brain, "SELECT count(*) FROM memories"))[0]
    assert n == 2  # semantic + episodic, nothing deleted
    assert await invariants(brain) == {}


async def test_forget_by_memory_id(archive):
    brain = await archive.for_person("forget-mem")
    await commit_and_drain(brain, outcome("m1", lives("Ankara")))
    await commit_and_drain(
        brain,
        outcome("m2", Learning(statement="Deniz Aydin drives a Frieghtliner.",
                               subject="Deniz Aydin", predicate="uses", object="Frieghtliner")),
    )  # fmt: skip
    (mem_id,) = await one(brain, "SELECT id FROM memories WHERE text LIKE '%Frieghtliner%'")
    result = await forget_now(brain, memory_ids=[mem_id], confirmed=True)
    assert result["counts"]["memories"] == 1
    left = [r[0] for r in await rows(brain, "SELECT text FROM memories ORDER BY text")]
    assert len(left) == 3  # semantic Ankara + semantic Frieghtliner? no: 3 others remain
    assert all("Frieghtliner" not in t for t in left)
    (table,) = await one(brain, "SELECT table_name FROM embedders")
    # the forgotten memory's vector is gone from the embedder table
    n = (await one(brain, f"SELECT count(*) FROM {table}"))[0]  # noqa: S608
    (left_mem) = await one(brain, "SELECT count(*) FROM memories")
    assert n == left_mem
    assert await invariants(brain) == {}


async def test_forget_by_entity(archive):
    brain = await archive.for_person("forget-ent")
    await commit_and_drain(
        brain,
        outcome(
            "e1",
            lives("Ankara"),
            Learning(
                statement="Deniz Aydin works at Teknofest.",
                subject="Deniz Aydin",
                predicate="works_at",
                object="Teknofest",
            ),
        ),
    )
    await commit_and_drain(
        brain,
        outcome(
            "e2",
            Learning(
                statement="Robotik Kulubu competes in Teknofest.",
                subject="Robotik Kulubu",
                predicate="competes_in",
                object="Teknofest",
            ),
            Learning(
                statement="Ayla Kaya co-leads Robotik Kulubu.",
                subject="Ayla Kaya",
                predicate="co_leads",
                object="Robotik Kulubu",
            ),
        ),
    )
    (teknofest,) = await one(
        brain, "SELECT id FROM entities WHERE name_folded = %s", ("teknofest",)
    )
    result = await forget_now(brain, entity_ids=[teknofest], confirmed=True)
    assert result["counts"]["entities"] == 1
    names = [r[0] for r in await rows(brain, "SELECT canonical_name FROM entities")]
    assert "Teknofest" not in names and "Deniz Aydin" in names
    stmts = [r[0] for r in await rows(brain, "SELECT statement FROM facts")]
    assert all("Teknofest" not in s for s in stmts)
    texts = [r[0] for r in await rows(brain, "SELECT text FROM memories")]
    assert all("Teknofest" not in t for t in texts)
    assert await invariants(brain) == {}


async def test_forget_by_text_match_and_search_gone(archive):
    brain = await archive.for_person("forget-text")
    ep = await brain.log_episode(
        EpisodeIn(
            occurred_at=T0,
            source="user",
            actor="user",
            content="Ankara'da yasin var, herkes biliyor.",
        )  # fmt: skip
    )
    await commit_and_drain(
        brain,
        outcome("t1", lives("Ankara"), episode_ids=[ep.id]),
    )
    await commit_and_drain(brain, outcome("t2", lives("Izmir")))
    r = await brain.recall(RecallQuery(text="Ankara", k=10))
    assert r.memories, "setup: Ankara must be recallable before the forget"
    before_vec = await brain.recall(RecallQuery(text="Ankara lives", k=10))
    assert before_vec.memories
    result = await forget_now(brain, text_match="Ankara", confirmed=True)
    assert result["counts"]["memories"] >= 1
    assert await rows(brain, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(0,)]
    # full-text recall returns nothing for the forgotten text
    after = await brain.recall(RecallQuery(text="Ankara", k=10))
    assert after.memories == []
    # vector search returns nothing for the forgotten text
    async with brain.pool.connection() as c:
        record = await registry.active(c)
        qvec = await brain.embedder.embed_query("Ankara")
        hits = await registry.nearest(c, record, brain.embedder, qvec, 10)
    assert hits == []
    vec_hits = await brain.recall(RecallQuery(text="Ankara yasin herkes", k=10))
    assert vec_hits.memories == []
    assert await invariants(brain) == {}
    events = await rows(
        brain, "SELECT type, payload FROM outbox_events WHERE type = 'memory.forgotten'"
    )
    assert len(events) == 1
    (payload,) = [e[1] for e in events]
    assert set(payload.keys()) == {"counts", "selector_hash"}
    req = ForgetRequest(text_match="Ankara", confirmed=True)
    assert payload["selector_hash"] == expected_hash(req)


async def test_forget_entity_keeps_shared_memory(archive):
    """A memory referencing a forgotten entity AND a survivor is repaired, not deleted."""
    brain = await archive.for_person("forget-shared")
    await commit_and_drain(
        brain,
        outcome(
            "s1",
            Learning(
                statement="Deniz Aydin visited Trabzon with Ayla Kaya.",
                subject="Deniz Aydin",
                predicate="visited",
                object="Trabzon",
            ),
            Learning(
                statement="Ayla Kaya visited Trabzon.",
                subject="Ayla Kaya",
                predicate="visited",
                object="Trabzon",
            ),
        ),
    )
    (trabzon,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("trabzon",))
    (ayla,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("ayla kaya",))
    (mem,) = await one(brain, "SELECT id FROM memories WHERE text LIKE '%with Ayla Kaya%'")
    await forget_now(brain, entity_ids=[trabzon], confirmed=True)
    (entity_ids,) = await one(brain, "SELECT entity_ids FROM memories WHERE id = %s", (mem,))
    assert ayla in entity_ids and trabzon not in entity_ids
    assert await invariants(brain) == {}


async def test_episode_redaction_vs_deletion(archive):
    brain = await archive.for_person("forget-episodes")
    shared = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="user", actor="user", content="ankara sohbeti")
    )
    only_old = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="user", actor="user", content="ankara eski kayit")
    )
    await commit_and_drain(
        brain, outcome("ep1", lives("Ankara"), episode_ids=[shared.id, only_old.id])
    )
    await commit_and_drain(brain, outcome("ep2", lives("Izmir"), episode_ids=[shared.id]))
    result = await forget_now(brain, memory_ids=[await memory_of(brain, "ep1")], confirmed=True)
    # only_old is cited by the forgotten memory alone: deleted.
    # shared is also cited by a survivor: redacted to [FORGOTTEN].
    assert result["counts"]["episodes_deleted"] == 1
    assert result["counts"]["episodes_redacted"] == 1
    (content, folded) = await one(
        brain, "SELECT content, content_folded FROM episodes WHERE id = %s", (shared.id,)
    )
    assert content == forget_core.REDACTED_CONTENT
    assert folded == forget_core.REDACTED_FOLDED
    gone = await rows(brain, "SELECT count(*) FROM episodes WHERE id = %s", (only_old.id,))
    assert gone == [(0,)]
    assert await invariants(brain) == {}


async def memory_of(brain, oid: str):
    return (await one(brain, "SELECT id FROM memories WHERE text = %s", (f"summary of {oid}",)))[0]


async def test_text_match_episode_redaction(archive):
    brain = await archive.for_person("forget-ep-text")
    ep = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="user", actor="user", content="gizli ankara toplanti")
    )
    await commit_and_drain(brain, outcome("ep1", lives("Ankara"), episode_ids=[ep.id]))
    await commit_and_drain(brain, outcome("ep2", lives("Izmir"), episode_ids=[ep.id]))
    result = await forget_now(brain, text_match="Ankara", confirmed=True)
    assert result["counts"]["episodes_redacted"] == 1
    (content,) = await one(brain, "SELECT content FROM episodes WHERE id = %s", (ep.id,))
    assert content == forget_core.REDACTED_CONTENT
    assert await invariants(brain) == {}


async def test_working_set_items_deleted(archive):
    brain = await archive.for_person("forget-ws")
    await commit_and_drain(brain, outcome("w1", lives("Ankara")))
    (mem,) = await one(brain, "SELECT id FROM memories WHERE kind = 'semantic'")
    await brain.open_working_set(WorkingSetOpen(task_id="task-1"))
    await brain.add_to_working_set("task-1", WorkingSetAdd(memory_id=mem, pinned=True))
    await forget_now(brain, memory_ids=[mem], confirmed=True)
    assert await rows(brain, "SELECT count(*) FROM working_set_items") == [(0,)]
    assert await invariants(brain) == {}


async def test_provenance_cleanup_and_superseded_history(archive):
    """Forgetting the current fact removes its superseded history and the provenance."""
    brain = await archive.for_person("forget-hist")
    _, s1 = await commit_and_drain(brain, outcome("h1", lives("Ankara")))
    _, s2 = await commit_and_drain(brain, outcome("h2", lives("Izmir", days=10), days=10))
    assert s2.result.superseded_fact_ids == s1.result.created_fact_ids
    (ankara_fact,) = await one(brain, "SELECT id FROM facts WHERE statement LIKE '%Ankara%'")
    await forget_now(brain, entity_ids=[], text_match="Ankara", confirmed=True)
    assert await rows(brain, "SELECT count(*) FROM facts WHERE statement LIKE '%Ankara%'") == [(0,)]
    # the Izmir fact's semantic memory survives and mirrors its fact (I3, I4)
    (stmt, status) = await one(brain, "SELECT statement, status FROM facts")
    assert "Izmir" in stmt and status == "active"
    (mstatus,) = await one(brain, "SELECT status FROM memories WHERE kind = 'semantic'")
    assert mstatus == "active"
    assert await invariants(brain) == {}
    # provenance rows of the forgotten side are gone
    assert await rows(brain, "SELECT count(*) FROM provenance WHERE outcome_id = 'h1'") == [(0,)]
    assert await rows(brain, "SELECT count(*) FROM provenance WHERE outcome_id = 'h2'") == [(1,)]


async def test_superseded_history_pointing_at_forgotten_is_retracted(archive):
    """A superseded survivor whose successor is forgotten keeps its row, retracted (I3)."""
    brain = await archive.for_person("forget-chain")
    await commit_and_drain(brain, outcome("k1", lives("Bursa")))
    _, s2 = await commit_and_drain(brain, outcome("k2", lives("Antalya", days=10), days=10))
    (new_fact,) = s2.result.created_fact_ids
    await forget_now(brain, memory_ids=await semantic_memory_ids(brain, "Antalya"), confirmed=True)
    (status, sup) = await one(
        brain, "SELECT status, superseded_by FROM facts WHERE statement LIKE '%Bursa%'"
    )
    assert status == "retracted" and sup is None
    (mstatus,) = await one(
        brain, "SELECT status FROM memories WHERE text LIKE '%Bursa%' AND kind = 'semantic'"
    )
    assert mstatus == "retracted"
    assert await invariants(brain) == {}
    assert new_fact  # the Antalya fact is gone with its memory
    assert await rows(brain, "SELECT count(*) FROM facts WHERE statement LIKE '%Antalya%'") == [
        (0,)
    ]


async def semantic_memory_ids(brain, needle: str) -> list:
    got = await rows(
        brain, "SELECT id FROM memories WHERE text LIKE %s AND kind = 'semantic'", (f"%{needle}%",)
    )
    return [r[0] for r in got]


async def test_isolation_forget_in_a_leaves_b(archive):
    a = await archive.for_person("forget-iso-a")
    b = await archive.for_person("forget-iso-b")
    await commit_and_drain(a, outcome("iso", lives("Ankara")))
    await commit_and_drain(b, outcome("iso", lives("Ankara")))
    await forget_now(a, text_match="Ankara", confirmed=True)
    assert await rows(a, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(0,)]
    assert await rows(b, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(2,)]
    r = await b.recall(RecallQuery(text="Ankara", k=10))
    assert r.memories
    assert await invariants(a) == {} and await invariants(b) == {}


async def test_outbox_payload_has_counts_and_hash_only(archive):
    brain = await archive.for_person("forget-outbox")
    await commit_and_drain(brain, outcome("ob1", lives("Kars")))
    req = ForgetRequest(text_match="Kars", confirmed=True)
    await forget_now(brain, req)
    (payload,) = await one(
        brain, "SELECT payload FROM outbox_events WHERE type = 'memory.forgotten'"
    )
    assert set(payload.keys()) == {"counts", "selector_hash"}
    digest = hashlib.sha256(
        json.dumps(
            {
                "memory_ids": [],
                "entity_ids": [],
                "text_match": "Kars",
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assert payload["selector_hash"] == digest
    counts = payload["counts"]
    assert counts["memories"] >= 1
    for key in ("text", "content", "statement"):
        assert key not in json.dumps(payload)
    assert "Kars" not in json.dumps(payload)


async def test_forget_is_idempotent_and_second_run_clean(archive):
    brain = await archive.for_person("forget-twice")
    await commit_and_drain(brain, outcome("i1", lives("Sivas")))
    req = ForgetRequest(text_match="Sivas", confirmed=True)
    first = await forget_now(brain, req)
    assert first["counts"]["memories"] >= 1
    second = await forget_now(brain, req)
    assert second["counts"] == {k: 0 for k in first["counts"]}
    assert await invariants(brain) == {}


async def test_worker_reports_forget_available(archive):
    from archive.worker import available_kinds

    assert "forget" in available_kinds()


async def test_handler_rejects_unconfirmed_payload(archive):
    brain = await archive.for_person("forget-unconfirmed")
    async with brain.pool.connection() as c:
        with pytest.raises(ValidationFailed):
            await forget_jobs.handle(c, {"text_match": "x", "confirmed": False}, tenant=brain)
