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
    FeedbackSignalIn,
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
from archive.store import jobs as store_jobs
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


async def rows(brain, query, args=()):
    async with brain.pool.connection() as c:
        cur = await c.execute(query, args or None)
        return await cur.fetchall()


async def one(brain, query, args=()):
    got = await rows(brain, query, args)
    assert len(got) == 1, got
    return got[0]


async def invariants(brain) -> dict:
    async with brain.pool.connection() as c:
        return await explain_invariants(c)


async def forget_now(brain, request=None, **kw) -> dict:
    """Enqueue one forget job through the facade and run it; returns the job result."""
    req = request if request is not None else ForgetRequest(**kw)
    ref = await brain.forget(req)
    assert ref.kind == "forget" and not ref.duplicate
    async with brain.pool.connection() as conn:
        job = await store_jobs.claim(conn, ["forget"], brain.settings.job_lease_seconds)
        assert job is not None
        result = await forget_jobs.handle(conn, job.payload, tenant=brain)
        assert await store_jobs.complete(conn, job.id, job.lease_token, result)
    async with brain.pool.connection() as c:
        job = await store_jobs.get(c, ref.job_id)
    assert job is not None and job.status == "done", (job.status, job.error)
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
        outcome(
            "m2",
            Learning(
                statement="Deniz Aydin drives a Frieghtliner.",
                subject="Deniz Aydin",
                predicate="uses",
                object="Frieghtliner",
            ),
        ),
    )
    (mem_id,) = await one(brain, "SELECT id FROM memories WHERE text LIKE '%Frieghtliner%'")
    result = await forget_now(brain, memory_ids=[mem_id], confirmed=True)
    assert result["counts"]["memories"] == 1
    left = [r[0] for r in await rows(brain, "SELECT text FROM memories ORDER BY text")]
    assert len(left) == 3  # semantic Ankara, episodic m1, episodic m2
    assert all("Frieghtliner" not in t for t in left)
    # the forgotten memory's vector is gone; one vector per surviving memory
    (table,) = await one(brain, "SELECT table_name FROM embedders")
    n_vec = (await one(brain, f"SELECT count(*) FROM {table}"))[0]  # noqa: S608
    (n_mem,) = await one(brain, "SELECT count(*) FROM memories")
    assert n_vec == n_mem == 3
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
                statement="Robotik Kulubu is a member of Teknofest.",
                subject="Robotik Kulubu",
                predicate="member_of",  # org object: the same Teknofest entity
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
    # survivors keep their other entity references
    (deniz_ids,) = await one(
        brain,
        "SELECT entity_ids FROM memories WHERE kind = 'semantic' AND text LIKE '%Ankara%'",
    )
    assert len(deniz_ids) == 2  # Deniz + Ankara, Teknofest never referenced here
    assert await invariants(brain) == {}


async def test_forget_by_text_match_and_search_gone(archive):
    """After forgetting, full-text, vector and graph recall find nothing (AC 2).

    The tenant holds only Ankara content, so every memory (and vector) is
    forgotten; that is what makes "search returns nothing" assertable with an
    ANN index, which always returns the k nearest rows it has.
    """
    brain = await archive.for_person("forget-text")
    ep = await brain.log_episode(
        EpisodeIn(
            occurred_at=T0,
            source="user",
            actor="user",
            content="Ankara'da yasin var, herkes biliyor.",
        )
    )
    await commit_and_drain(
        brain,
        outcome("t1", lives("Ankara"), episode_ids=[ep.id], summary="Deniz Ankara'ya tindi."),
    )
    before = await brain.recall(RecallQuery(text="Ankara", k=10))
    assert before.memories, "setup: Ankara must be recallable before the forget"
    result = await forget_now(brain, text_match="Ankara", confirmed=True)
    assert result["counts"]["memories"] == 2  # semantic + episodic, both mention Ankara
    assert result["counts"]["facts"] == 1
    assert result["counts"]["episodes_deleted"] == 1  # only the forgotten memory cited it
    assert await rows(brain, "SELECT count(*) FROM memories") == [(0,)]
    assert await rows(brain, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(0,)]
    # full-text and vector recall return nothing for the forgotten text
    after = await brain.recall(RecallQuery(text="Ankara", k=10))
    assert after.memories == []
    async with brain.pool.connection() as c:
        record = await registry.active(c)
        qvec = await brain.embedder.embed_query("Ankara")
        hits = await registry.nearest(c, record, brain.embedder, qvec, 10)
    assert hits == []
    assert await invariants(brain) == {}
    events = await rows(
        brain, "SELECT type, payload FROM outbox_events WHERE type = 'memory.forgotten'"
    )
    assert len(events) == 1
    (payload,) = [e[1] for e in events]
    assert set(payload.keys()) == {"counts", "selector_hash"}
    assert payload["selector_hash"] == expected_hash(
        ForgetRequest(text_match="Ankara", confirmed=True)
    )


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
    # the episodic memory of s1 cites Deniz, Trabzon and Ayla
    (mem, entity_ids) = await one(
        brain, "SELECT id, entity_ids FROM memories WHERE text = 'summary of s1'"
    )
    assert trabzon in entity_ids and ayla in entity_ids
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
    (ep1_mem,) = await one(brain, "SELECT id FROM memories WHERE text = 'summary of ep1'")
    result = await forget_now(brain, memory_ids=[ep1_mem], confirmed=True)
    # only_old is cited by the forgotten memory alone: deleted.
    # shared is also cited by a surviving memory: redacted to [FORGOTTEN].
    assert result["counts"]["episodes_deleted"] == 1
    assert result["counts"]["episodes_redacted"] == 1
    (content, folded) = await one(
        brain, "SELECT content, content_folded FROM episodes WHERE id = %s", (shared.id,)
    )
    assert content == forget_core.REDACTED_CONTENT
    assert folded == forget_core.REDACTED_FOLDED
    assert await rows(brain, "SELECT count(*) FROM episodes WHERE id = %s", (only_old.id,)) == [
        (0,)
    ]
    assert await invariants(brain) == {}


async def test_text_match_episode_redaction(archive):
    """An episode matching text_match but cited by a survivor is redacted, not deleted."""
    brain = await archive.for_person("forget-ep-text")
    ep = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="user", actor="user", content="gizli ankara toplanti")
    )
    await commit_and_drain(brain, outcome("ep1", lives("Ankara"), episode_ids=[ep.id]))
    await commit_and_drain(brain, outcome("ep2", lives("Izmir"), episode_ids=[ep.id]))
    result = await forget_now(brain, text_match="Ankara", confirmed=True)
    assert result["counts"]["episodes_redacted"] == 1
    assert result["counts"]["episodes_deleted"] == 0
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


async def test_provenance_deleted_when_nothing_references_it(archive):
    """A provenance row whose memories and facts are all forgotten is deleted."""
    brain = await archive.for_person("forget-prov")
    await commit_and_drain(brain, outcome("h1", lives("Ankara"), summary="Ankara notlari"))
    await commit_and_drain(brain, outcome("h2", lives("Izmir", days=10), days=10))
    await forget_now(brain, text_match="Ankara", confirmed=True)
    assert await rows(brain, "SELECT count(*) FROM facts WHERE statement LIKE '%Ankara%'") == [(0,)]
    assert await rows(brain, "SELECT count(*) FROM memories WHERE text LIKE '%nkara%'") == [(0,)]
    # h1's provenance has no referencing row left; h2's survives with its memories
    assert await rows(brain, "SELECT count(*) FROM provenance WHERE outcome_id = 'h1'") == [(0,)]
    assert await rows(brain, "SELECT count(*) FROM provenance WHERE outcome_id = 'h2'") == [(1,)]
    (stmt, status) = await one(brain, "SELECT statement, status FROM facts")
    assert "Izmir" in stmt and status == "active"
    (mstatus,) = await one(brain, "SELECT status FROM memories WHERE kind = 'semantic'")
    assert mstatus == "active"
    assert await invariants(brain) == {}


async def test_provenance_shared_with_survivor_is_kept(archive):
    brain = await archive.for_person("forget-prov-keep")
    await commit_and_drain(brain, outcome("p1", lives("Ankara")))
    (sem,) = await one(brain, "SELECT id FROM memories WHERE kind = 'semantic'")
    await forget_now(brain, memory_ids=[sem], confirmed=True)
    # the episodic memory of p1 still references the provenance row
    assert await rows(brain, "SELECT count(*) FROM provenance") == [(1,)]
    assert await invariants(brain) == {}


async def test_superseded_history_pointing_at_forgotten_is_retracted(archive):
    """A superseded survivor whose successor is forgotten keeps its row, retracted (I3).

    Forgetting the successor's semantic memory forgets its fact too (the memory is
    the fact's text), so nothing current is left that names the forgotten city.
    """
    brain = await archive.for_person("forget-chain")
    await commit_and_drain(brain, outcome("k1", lives("Bursa")))
    _, s2 = await commit_and_drain(brain, outcome("k2", lives("Antalya", days=10), days=10))
    assert s2.result.superseded_fact_ids
    (antalya_mem,) = await one(
        brain, "SELECT id FROM memories WHERE text LIKE '%Antalya%' AND kind = 'semantic'"
    )
    await forget_now(brain, memory_ids=[antalya_mem], confirmed=True)
    # the Bursa fact pointed at the forgotten successor: pointer cleared, retracted
    (status, sup) = await one(
        brain, "SELECT status, superseded_by FROM facts WHERE statement LIKE '%Bursa%'"
    )
    assert status == "retracted" and sup is None
    (mstatus,) = await one(
        brain, "SELECT status FROM memories WHERE text LIKE '%Bursa%' AND kind = 'semantic'"
    )
    assert mstatus == "retracted"  # the fact's semantic memory mirrors it (I4)
    # the Antalya fact went with its memory: nothing still says Antalya
    assert await rows(brain, "SELECT count(*) FROM facts WHERE statement LIKE '%Antalya%'") == [
        (0,)
    ]
    view = await brain.entity("Deniz Aydin")
    assert view is not None and all("Antalya" not in f.statement for f in view.facts)
    assert await invariants(brain) == {}


async def test_isolation_forget_in_a_leaves_b(archive):
    a = await archive.for_person("forget-iso-a")
    b = await archive.for_person("forget-iso-b")
    await commit_and_drain(a, outcome("iso", lives("Ankara")))
    await commit_and_drain(b, outcome("iso", lives("Ankara")))
    await forget_now(a, text_match="Ankara", confirmed=True)
    assert await rows(a, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(0,)]
    # b keeps its semantic "Deniz Aydin lives in Ankara." (the episodic summary has no city)
    assert await rows(b, "SELECT count(*) FROM memories WHERE text LIKE '%Ankara%'") == [(1,)]
    r = await b.recall(RecallQuery(text="Ankara", k=10))
    assert r.memories
    assert await invariants(a) == {} and await invariants(b) == {}


async def test_outbox_payload_has_counts_and_hash_only(archive):
    brain = await archive.for_person("forget-outbox")
    await commit_and_drain(brain, outcome("ob1", lives("Kars")))
    await forget_now(brain, ForgetRequest(text_match="Kars", confirmed=True))
    (payload,) = await one(
        brain, "SELECT payload FROM outbox_events WHERE type = 'memory.forgotten'"
    )
    assert set(payload.keys()) == {"counts", "selector_hash"}
    digest = hashlib.sha256(
        json.dumps(
            {"memory_ids": [], "entity_ids": [], "text_match": "Kars"},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assert payload["selector_hash"] == digest
    counts = payload["counts"]
    assert counts["memories"] >= 1
    blob = json.dumps(payload)
    for key in ("text", "content", "statement"):
        assert key not in blob
    assert "Kars" not in blob
    assert await invariants(brain) == {}


async def test_forget_is_idempotent_and_second_run_clean(archive):
    brain = await archive.for_person("forget-twice")
    await commit_and_drain(brain, outcome("i1", lives("Sivas")))
    req = ForgetRequest(text_match="Sivas", confirmed=True)
    first = await forget_now(brain, req)
    assert first["counts"]["memories"] >= 1
    assert first["counts"]["jobs_redacted"] == 2  # the commit job and this forget job
    second = await forget_now(brain, req)
    # nothing left to forget; only the second forget's own text_match is redacted
    assert second["counts"] == {k: 0 for k in first["counts"]} | {"jobs_redacted": 1}
    assert await invariants(brain) == {}


async def test_worker_reports_forget_available(archive):
    from archive.worker import available_kinds

    assert "forget" in available_kinds()


async def test_handler_rejects_unconfirmed_payload(archive):
    brain = await archive.for_person("forget-unconfirmed")
    async with brain.pool.connection() as c:
        with pytest.raises(ValidationFailed):
            await forget_jobs.handle(c, {"text_match": "x", "confirmed": False}, tenant=brain)


# ---------------------------------------------- review round 1 regressions ---

SCAN_TYPES = ["text", "jsonb", "ARRAY", "character varying", "tsvector"]


async def scan(brain, like: str) -> list[tuple[str, str]]:
    """Every (table, column) of a text-like type holding `like` (ILIKE), in any table."""
    cols = await rows(
        brain,
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND data_type = ANY(%s)",
        (SCAN_TYPES,),
    )
    hits = []
    for table, col in cols:
        q = f'SELECT count(*) FROM "{table}" WHERE "{col}"::text ILIKE %s'  # noqa: S608
        if (await one(brain, q, (like,)))[0]:
            hits.append((table, col))
    return sorted(hits)


async def test_text_match_leaves_no_copy_anywhere(archive):
    """Turkish forms of the text, in every table that can hold it, are gone."""
    brain = await archive.for_person("forget-everywhere")
    ep = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="user", actor="user", content="IZMIR toplantisi gizli")
    )
    await commit_and_drain(
        brain, outcome("z1", lives("İzmir"), episode_ids=[ep.id], summary="Deniz izmir'e taşındı.")
    )
    await commit_and_drain(brain, outcome("z2", lives("Ankara", who="Ayla Kaya")))
    await brain.open_working_set(WorkingSetOpen(task_id="task-z", goal="plan izmir trip"))
    await brain.add_to_working_set("task-z", WorkingSetAdd(inline_text="note: İZMİR adresi"))
    await brain.signal(
        FeedbackSignalIn(kind="correction", occurred_at=T0, payload={"note": "not izmir"})
    )
    async with brain.pool.connection() as c:
        await c.execute(
            "UPDATE entities SET summary = 'Lives in Izmir' WHERE name_folded = 'ayla kaya'"
        )
    assert await scan(brain, "%zmir%")  # the probe sees the copies before
    result = await forget_now(brain, text_match="İzmir", confirmed=True)
    assert await scan(brain, "%zmir%") == []
    assert result["counts"]["jobs_redacted"] >= 2  # the z1 commit job and this forget job
    recalled = await brain.recall(RecallQuery(text="izmir", k=10))
    assert all("zmir" not in m.text.lower() for m in recalled.memories)
    assert await brain.entity("Ayla Kaya") is not None  # the survivor stays
    (table,) = await one(brain, "SELECT table_name FROM embedders")
    ayla_vec = await rows(
        brain,
        f"SELECT 1 FROM {table}_entities v JOIN entities e ON e.id = v.entity_id "  # noqa: S608
        "WHERE e.name_folded = 'ayla kaya'",
    )
    assert ayla_vec == []  # built from the redacted summary: dropped for the backfill
    assert await invariants(brain) == {}


async def test_entity_forget_takes_merged_duplicates(archive):
    brain = await archive.for_person("forget-dups")
    await commit_and_drain(brain, outcome("m1", lives("Bodrum")))
    (bod,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("bodrum",))
    async with brain.pool.connection() as c:
        await c.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded, aliases, aliases_folded, "
            "merged_into) VALUES ('place', 'Bodrum', 'bodrum', '{BODRUM}', '{bodrum}', %s)",
            (bod,),
        )
    result = await forget_now(brain, entity_ids=[bod], confirmed=True)
    assert result["counts"]["entities"] == 2
    assert await rows(brain, "SELECT count(*) FROM entities WHERE name_folded = 'bodrum'") == [(0,)]
    assert await brain.entity("Bodrum") is None
    assert await invariants(brain) == {}


async def test_short_or_partial_text_match_cannot_wipe_a_tenant(archive):
    brain = await archive.for_person("forget-narrow")
    await commit_and_drain(brain, outcome("n1", lives("Ankara")))
    await commit_and_drain(
        brain,
        outcome(
            "n2",
            Learning(statement="Can Demir cancelled the candidate call.", subject="Can Demir",
                     predicate="knows", object="Ece"),
        ),
    )  # fmt: skip
    await commit_and_drain(
        brain,
        outcome(
            "n3",
            Learning(statement="Ece cancelled the meeting.", subject="Ece",
                     predicate="likes", object="meetings"),
        ),
    )  # fmt: skip
    for short in ("a", "an", " x "):
        with pytest.raises(ValidationFailed):
            await brain.forget(ForgetRequest(text_match=short, confirmed=True))
    async with brain.pool.connection() as c:
        with pytest.raises(ValidationFailed):  # the job handler refuses it too
            await forget_jobs.handle(c, {"text_match": "a", "confirmed": True}, tenant=brain)
    (before,) = await one(brain, "SELECT count(*) FROM memories")
    await forget_now(brain, text_match="ank", confirmed=True)  # not a whole word
    await forget_now(brain, text_match="%%%", confirmed=True)  # LIKE wildcards are literal
    assert await one(brain, "SELECT count(*) FROM memories") == (before,)
    await forget_now(brain, text_match="can", confirmed=True)  # whole word "Can" only
    texts = [r[0] for r in await rows(brain, "SELECT text FROM memories")]
    assert "Deniz Aydin lives in Ankara." in texts
    assert "Ece cancelled the meeting." in texts  # "cancelled" is not the word "can"
    assert all("Can Demir" not in t for t in texts)
    assert await invariants(brain) == {}


async def test_redacted_forget_payload_reruns_as_noop(archive):
    brain = await archive.for_person("forget-rerun")
    await commit_and_drain(brain, outcome("r1", lives("Sinop"), summary="Sinop sırrı"))
    ref = await brain.forget(ForgetRequest(text_match="Sinop", confirmed=True))
    async with brain.pool.connection() as conn:
        job = await store_jobs.claim(conn, ["forget"], brain.settings.job_lease_seconds)
        await forget_jobs.handle(conn, job.payload, tenant=brain)
        # a crash before complete: the job is claimed again with its redacted payload
        stored = await store_jobs.get(conn, ref.job_id)
        assert stored.payload.get("redacted") is True and "text_match" not in stored.payload
        again = await forget_jobs.handle(conn, stored.payload, tenant=brain)
        assert again["already_done"] is True
    assert await scan(brain, "%sinop%") == []


async def test_queued_commit_holding_the_text_is_failed(archive):
    brain = await archive.for_person("forget-queued")
    await brain.commit(outcome("q1", lives("Mardin")))  # queued, not drained
    await forget_now(brain, text_match="Mardin", confirmed=True)
    (status, error) = await one(brain, "SELECT status, error FROM jobs WHERE kind = 'commit'")
    assert status == "failed" and "forget" in error
    await commit_jobs.drain(brain)  # nothing left to process
    assert await scan(brain, "%mardin%") == []
