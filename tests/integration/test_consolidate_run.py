from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.consolidate.jobs import handle
from archive.contracts import (
    ConsolidateRequest,
    EpisodeIn,
    FeedbackSignalIn,
    Learning,
    VerifiedOutcome,
)
from archive.embed import FakeEmbedder, registry
from archive.graph.casefold import fold
from tests.integration.invariants import explain_invariants

NOW = datetime.now(UTC).replace(microsecond=0)
WINDOW = {
    "window_from": (NOW - timedelta(days=1)).isoformat(),
    "window_to": (NOW + timedelta(hours=1)).isoformat(),
}


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


async def commit(brain, oid, *learnings, summary=""):
    acc = await brain.commit(
        VerifiedOutcome(
            outcome_id=oid,
            verified_by="user",
            occurred_at=NOW,
            summary=summary,
            learnings=list(learnings),
        )
    )
    await commit_jobs.drain(brain)
    return (await brain.commit_status(acc.job_id)).result


async def run(brain, payload=None):
    async with brain.pool.connection() as c:
        return await handle(c, payload or WINDOW, tenant=brain)


async def rows(brain, q, *args):
    async with brain.pool.connection() as c:
        cur = await c.execute(q, args)
        return await cur.fetchall()


async def invariants(brain):
    async with brain.pool.connection() as c:
        return await explain_invariants(c)


async def test_signals_applied_and_processed(archive):
    b = await archive.for_person("cons-signals")
    res = await commit(
        b, "o", Learning(statement="Ece likes tea.", subject="Ece", predicate="likes", object="tea")
    )
    mem = res.created_memory_ids[0]
    for kind in ("correction", "re_ask", "explicit_positive", "override"):
        await b.signal(FeedbackSignalIn(kind=kind, occurred_at=NOW, memory_ids=[mem]))
    report = await run(b)
    assert report.stats["signals"] == {
        "correction": 1,
        "re_ask": 1,
        "explicit_positive": 1,
        "override": 1,
    }
    [(conf, imp, fb)] = await rows(
        b, "SELECT confidence, importance, feedback_mult FROM memories WHERE id = %s", mem
    )
    assert conf < 0.8 and imp > 0.5 and 0.5 <= fb <= 1.5
    assert await rows(b, "SELECT count(*) FROM feedback_signals WHERE processed_at IS NULL") == [
        (0,)
    ]
    assert await invariants(b) == {}


async def test_duplicate_entities_merge_by_superseding(archive):
    b = await archive.for_person("cons-merge")
    await commit(
        b,
        "o1",
        Learning(
            statement="Ayla lives in Ankara.", subject="Ayla", predicate="lives_in", object="Ankara"
        ),
    )
    # a duplicate the resolver would never create, as an import or a bug might leave behind
    async with b.pool.connection() as c:
        cur = await c.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded, aliases, aliases_folded) "
            "VALUES ('person', 'AYLA', %s, '{Ayla K.}', %s) RETURNING id",
            (fold("AYLA"), [fold("Ayla K.")]),
        )
        dup = (await cur.fetchone())[0]
        cur = await c.execute("SELECT id FROM entities WHERE canonical_name = 'İzmir'")
        cur = await c.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded) "
            "VALUES ('place', 'İzmir', %s) "
            "RETURNING id",
            (fold("İzmir"),),
        )
        izmir = (await cur.fetchone())[0]
        cur = await c.execute("SELECT id FROM provenance LIMIT 1")
        prov = (await cur.fetchone())[0]
        cur = await c.execute(
            "INSERT INTO facts (subject_id, predicate, object_id, statement, valid_from, "
            "provenance_id) VALUES (%s, 'lives_in', %s, 'AYLA lives in İzmir.', %s, %s) "
            "RETURNING id",
            (dup, izmir, NOW + timedelta(minutes=5), prov),
        )
        fid = (await cur.fetchone())[0]
        cur = await c.execute(
            "INSERT INTO memories (kind, text, text_folded, fact_id, entity_ids, valid_from, "
            "provenance_id) VALUES ('semantic', 'AYLA lives in İzmir.', %s, %s, %s, %s, %s) "
            "RETURNING id",
            (fold("AYLA lives in İzmir."), fid, [dup, izmir], NOW + timedelta(minutes=5), prov),
        )
        mid = (await cur.fetchone())[0]
        rec = await registry.active(c)
        await registry.write_vectors(c, rec, [mid], await b.embedder.embed_documents(["x"]))
    report = await run(b)
    assert report.stats["merges"] == 1
    [(merged_into,)] = await rows(b, "SELECT merged_into FROM entities WHERE id = %s", dup)
    assert merged_into is not None
    current = await rows(
        b,
        "SELECT f.statement FROM facts f JOIN entities e ON e.id = f.subject_id "
        "WHERE f.predicate = 'lives_in' AND f.status = 'active' "
        "AND f.valid_to IS NULL AND e.merged_into IS NULL",
    )
    assert current == [("AYLA lives in İzmir.",)]  # latest value wins, one current fact (I2)
    [(aliases,)] = await rows(b, "SELECT aliases FROM entities WHERE id = %s", merged_into)
    assert "Ayla K." in aliases
    assert await invariants(b) == {}  # no content updated, supersession consistent


async def test_summaries_decay_report_and_idempotency(archive):
    b = await archive.for_person("cons-summary")
    for i in range(3):
        await b.log_episode(
            EpisodeIn(
                occurred_at=NOW - timedelta(minutes=i),
                source="email",
                actor="user",
                content=f"note {i}",
                task_id="t1",
            )
        )
    await commit(b, "o", summary="Deniz finished the report.")
    async with b.pool.connection() as c:  # an older memory, recorded before the window
        await c.execute("UPDATE memories SET recorded_at = now() - interval '3 days'")
    first = await run(b)
    assert first.stats["summaries_created"] == 1 and first.stats["memories_decayed"] >= 1
    assert "stagnation" in first.stats and first.report.startswith("Consolidation")
    [(text, kind)] = await rows(b, "SELECT text, kind FROM memories WHERE kind = 'summary'")
    assert "3 episodes" in text and "tasks t1" in text
    again = await run(b)
    assert again.run_id == first.run_id
    assert await rows(b, "SELECT count(*) FROM memories WHERE kind = 'summary'") == [(1,)]
    assert await rows(b, "SELECT count(*) FROM consolidation_runs") == [(1,)]
    events = await rows(
        b, "SELECT payload FROM outbox_events WHERE type = 'consolidation.finished'"
    )
    assert len(events) == 1 and set(events[0][0]) == {"run_id", "stats"}
    latest = await b.latest_consolidation()
    assert latest and latest.run_id == first.run_id
    assert await invariants(b) == {}


async def test_enqueue_dedupes_window_and_worker_runs_it(archive):
    from archive.worker import Worker

    b = await archive.for_person("cons-enqueue")
    req = ConsolidateRequest(window_from=NOW - timedelta(days=1), window_to=NOW)
    r1 = await b.consolidate(req)
    r2 = await b.consolidate(req)
    assert r1.job_id == r2.job_id and r2.duplicate and r1.kind == "consolidate"
    await Worker(archive).sweep_tenant("cons-enqueue")
    status = await b.job_status(r1.job_id)
    assert status.status == "done" and "run_id" in status.result


async def test_trend_over_runs(archive):
    b = await archive.for_person("cons-trend")
    for day in range(3):
        for _ in range(day + 1):
            await b.signal(
                FeedbackSignalIn(kind="re_ask", occurred_at=NOW - timedelta(days=3 - day, hours=1))
            )
        frm = NOW - timedelta(days=4 - day)
        report = await run(
            b, {"window_from": frm.isoformat(), "window_to": (frm + timedelta(days=1)).isoformat()}
        )
    assert report.stats["stagnation"]["re_ask_trend"] == [1, 2, 3]
    assert report.stats["stagnation"]["re_ask_rising"] is True


async def test_isolation(archive):
    a = await archive.for_person("cons-iso-a")
    b = await archive.for_person("cons-iso-b")
    await a.log_episode(EpisodeIn(occurred_at=NOW, source="user", actor="user", content="A only"))
    await run(a)
    assert await b.latest_consolidation() is None
    assert await rows(b, "SELECT count(*) FROM memories") == [(0,)]


async def _dup_without_aliases(b, name: str, kind: str = "person"):
    async with b.pool.connection() as c:
        cur = await c.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded) VALUES (%s, %s, %s) "
            "RETURNING id",
            (kind, name.upper(), fold(name)),
        )
        return (await cur.fetchone())[0]


async def test_merge_without_aliases_and_same_object_duplicates(archive):
    b = await archive.for_person("cons-noalias")
    await commit(
        b,
        "o1",
        Learning(statement="Ece likes Ankara.", subject="Ece", predicate="likes", object="Ankara"),
    )
    dup = await _dup_without_aliases(b, "Ece")  # no aliases on either side
    async with b.pool.connection() as c:
        cur = await c.execute("SELECT provenance_id FROM facts")
        (prov,) = await cur.fetchone()
        cur = await c.execute(
            "INSERT INTO facts (subject_id, predicate, object_value, statement, valid_from, "
            "provenance_id) VALUES (%s, 'likes', '\"ANKARA\"', 'ECE likes ANKARA.', %s, %s) "
            "RETURNING id",
            (dup, NOW + timedelta(minutes=1), prov),
        )
        fid = (await cur.fetchone())[0]
        cur = await c.execute(
            "INSERT INTO memories (kind, text, text_folded, fact_id, entity_ids, valid_from, "
            "provenance_id) VALUES ('semantic', 'ECE likes ANKARA.', %s, %s, %s, %s, %s) "
            "RETURNING id",
            (fold("ECE likes ANKARA."), fid, [dup], NOW + timedelta(minutes=1), prov),
        )
        mid = (await cur.fetchone())[0]
        await registry.write_vectors(
            c, await registry.active(c), [mid], await b.embedder.embed_documents(["x"])
        )
    report = await run(b)
    assert report.stats["merges"] == 1
    current = await rows(
        b,
        "SELECT statement FROM facts WHERE status = 'active' "
        "AND valid_to IS NULL AND predicate = 'likes'",
    )
    assert len(current) == 1  # one current fact says it, not two
    assert await invariants(b) == {}


async def test_rerun_after_missed_nights_is_idempotent(archive):
    b = await archive.for_person("cons-missed")
    d1, d3 = NOW - timedelta(days=2), NOW
    await b.log_episode(
        EpisodeIn(
            occurred_at=NOW - timedelta(hours=30), source="user", actor="user", content="day two"
        )
    )
    await run(b, {"scheduled_for": d1.isoformat()})
    first = await run(b, {"scheduled_for": d3.isoformat()})
    again = await run(b, {"scheduled_for": d3.isoformat()})  # re-claimed job, window recomputed
    assert again.run_id == first.run_id
    assert await rows(b, "SELECT count(*) FROM consolidation_runs") == [(2,)]
    summaries = await rows(b, "SELECT count(*) FROM memories WHERE kind = 'summary'")
    assert summaries == [(1,)]
    [(started, finished)] = await rows(
        b, "SELECT started_at, finished_at FROM consolidation_runs WHERE id = %s", first.run_id
    )
    assert finished >= started


async def test_explicit_backfill_window_runs_once_and_is_its_own_report(archive):
    b = await archive.for_person("cons-backfill")
    nightly = await run(b, {"scheduled_for": NOW.isoformat()})
    back = {
        "window_from": (NOW - timedelta(days=5)).isoformat(),
        "window_to": (NOW - timedelta(days=4)).isoformat(),
    }
    first = await run(b, back)
    again = await run(b, back)
    assert first.run_id != nightly.run_id  # an older explicit window is not "covered"
    assert again.run_id == first.run_id
    assert first.window_to == NOW - timedelta(days=4)
    assert await rows(b, "SELECT count(*) FROM consolidation_runs") == [(2,)]
