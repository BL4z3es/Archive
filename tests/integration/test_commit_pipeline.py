from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from psycopg.types.json import Jsonb

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.commit.pipeline import write
from archive.contracts import (
    EpisodeIn,
    ExtractedEntity,
    ExtractionResult,
    Learning,
    VerifiedOutcome,
)
from archive.embed import FakeEmbedder
from tests.integration.invariants import check_invariants, explain_invariants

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


def lives(city: str, days: int = 0, who: str = "Deniz Aydın") -> Learning:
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


async def invariants(brain):
    async with brain.pool.connection() as c:
        return await explain_invariants(c)


async def test_story_ankara_then_istanbul(archive):
    brain = await archive.for_person("story")
    _, s1 = await commit_and_drain(brain, outcome("o1", lives("Ankara")))
    _, s2 = await commit_and_drain(brain, outcome("o2", lives("İstanbul", days=60), days=60))
    assert s1.status == "done" and s2.status == "done", (s1.error, s2.error)
    assert s2.result.superseded_fact_ids == s1.result.created_fact_ids
    facts = await rows(
        brain,
        "SELECT f.statement, f.status, f.valid_to, f.superseded_by FROM facts f "
        "WHERE f.predicate = 'lives_in' ORDER BY f.valid_from",
    )
    (old_stmt, old_status, old_to, old_by), (new_stmt, new_status, new_to, _) = facts
    assert "Ankara" in old_stmt and old_status == "superseded"
    assert old_to == T0 + timedelta(days=60) and old_by is not None
    assert "İstanbul" in new_stmt and new_status == "active" and new_to is None
    mems = await rows(
        brain, "SELECT text, status FROM memories WHERE kind = 'semantic' ORDER BY valid_from"
    )
    assert [m[1] for m in mems] == ["superseded", "active"]
    assert await invariants(brain) == {}
    events = [r[0] for r in await rows(brain, "SELECT type FROM outbox_events ORDER BY id")]
    assert events == ["memory.committed", "memory.superseded", "memory.committed"]


async def test_same_outcome_twice_sequential_and_concurrent(archive):
    brain = await archive.for_person("dupes")
    o = outcome("same", lives("Ankara"))
    first = await brain.commit(o)
    second = await brain.commit(o)
    assert not first.duplicate and second.duplicate and first.job_id == second.job_id
    o2 = outcome("conc", lives("Bursa", who="Ayla"))
    accepted = await asyncio.gather(*(brain.commit(o2) for _ in range(8)))
    assert len({a.job_id for a in accepted}) == 1 and sum(not a.duplicate for a in accepted) == 1
    await asyncio.gather(*(commit_jobs.drain(brain) for _ in range(3)))
    counts = await rows(brain, "SELECT count(*) FROM provenance")
    assert counts[0][0] == 2
    assert (await rows(brain, "SELECT count(*) FROM facts"))[0][0] == 2
    assert await invariants(brain) == {}


async def test_rerun_of_finished_job_is_a_no_op(archive):
    brain = await archive.for_person("rerun")
    acc, status = await commit_and_drain(brain, outcome("r1", lives("Konya")))
    async with brain.pool.connection() as c:
        cur = await c.execute("SELECT payload FROM jobs WHERE id = %s", (acc.job_id,))
        payload = (await cur.fetchone())[0]
        again = await commit_jobs.handle_commit(
            c, payload, embedder=brain.embedder, settings=brain.settings
        )
    assert set(again.created_memory_ids) == set(status.result.created_memory_ids)
    assert set(again.created_fact_ids) == set(status.result.created_fact_ids)
    assert (await rows(brain, "SELECT count(*) FROM memories"))[0][0] == 2


async def test_secret_in_learning_redacted_everywhere(archive):
    brain = await archive.for_person("secrets")
    secret = "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWx-yz_0123"
    o = outcome(
        "s1",
        Learning(
            statement=f"Deniz's API key is {secret}",
            subject="Deniz",
            predicate="uses",
            object=f"key {secret}",
        ),
        summary=f"Stored the key {secret} for Deniz",
    )
    _, status = await commit_and_drain(brain, o)
    assert status.status == "done" and status.result.redactions >= 3
    dump = await rows(
        brain,
        "SELECT string_agg(x, ' ') FROM ("
        " SELECT payload::text x FROM jobs UNION ALL SELECT result::text FROM jobs"
        " UNION ALL SELECT statement FROM facts UNION ALL SELECT object_value::text FROM facts"
        " UNION ALL SELECT text FROM memories UNION ALL SELECT canonical_name FROM entities"
        " UNION ALL SELECT array_to_string(aliases, ' ') FROM entities"
        " UNION ALL SELECT payload::text FROM outbox_events) s",
    )
    assert secret not in dump[0][0] and "[REDACTED:api_key]" in dump[0][0]
    assert await invariants(brain) == {}


async def test_duplicate_bumps_confidence(archive):
    brain = await archive.for_person("dup-fact")
    await commit_and_drain(brain, outcome("d1", lives("Ankara")))
    _, s = await commit_and_drain(brain, outcome("d2", lives("ankara", days=3), days=3))
    assert s.result.deduplicated == 1 and s.result.created_fact_ids == []
    [(conf, n)] = await rows(brain, "SELECT max(confidence), count(*) FROM facts")
    assert n == 1 and conf > 0.8
    assert await invariants(brain) == {}


async def test_multi_valued_add_and_conflict_group(archive):
    brain = await archive.for_person("multi")
    likes = lambda o, p="likes": Learning(  # noqa: E731
        statement=f"Deniz {p} {o}.", subject="Deniz", predicate=p, object=o
    )
    await commit_and_drain(brain, outcome("m1", likes("çay"), likes("chess")))
    _, s = await commit_and_drain(brain, outcome("m2", likes("çay", "dislikes")))
    active = await rows(
        brain, "SELECT predicate, conflict_group FROM facts WHERE status = 'active' ORDER BY 1"
    )
    assert len(active) == 3  # likes çay, likes chess, dislikes çay
    groups = {g for p, g in active if g is not None}
    assert len(groups) == 1 and s.result.conflicts == list(groups)
    assert sum(1 for _, g in active if g) == 2
    assert await invariants(brain) == {}


async def test_older_functional_fact_becomes_history(archive):
    brain = await archive.for_person("history")
    await commit_and_drain(brain, outcome("h1", lives("İstanbul", days=100), days=100))
    _, s = await commit_and_drain(brain, outcome("h2", lives("Ankara", days=0), days=101))
    assert s.status == "done"
    current = await rows(brain, "SELECT statement FROM facts WHERE status = 'active'")
    assert len(current) == 1 and "İstanbul" in current[0][0]
    old = await rows(brain, "SELECT valid_to FROM facts WHERE status = 'superseded'")
    assert old == [(T0 + timedelta(days=100),)]
    assert await invariants(brain) == {}


async def test_entity_resolution_turkish_case_and_alias(archive):
    brain = await archive.for_person("resolve")
    await commit_and_drain(brain, outcome("e1", lives("İSTANBUL", who="Deniz Aydın")))
    await commit_and_drain(
        brain,
        outcome("e2", Learning(statement="istanbul is big", subject="istanbul",
                               predicate="status_of", object="big")),
    )  # fmt: skip
    await commit_and_drain(
        brain,
        outcome("e3", Learning(statement="Deniz Aydin works at TEKNOFEST Robotics Club.",
                               subject="Deniz Aydin", predicate="works_at",
                               object="TEKNOFEST Robotics Club")),
    )  # fmt: skip
    await commit_and_drain(
        brain,
        outcome("e4", Learning(statement="Ayla is a member of Teknofest Robotic Club.",
                               subject="Ayla", predicate="member_of",
                               object="Teknofest Robotic Club")),
    )  # fmt: skip
    ents = await rows(brain, "SELECT kind, canonical_name, aliases FROM entities ORDER BY 2")
    names = [e[1] for e in ents]
    assert names.count("İSTANBUL") == 1 and "istanbul" not in names  # exact folded match
    deniz = [e for e in ents if e[1] == "Deniz Aydın"]
    assert len(deniz) == 1 and deniz[0][2] == []  # 'Aydin' folds to 'Aydın': exact, no alias
    club = [e for e in ents if e[1] == "TEKNOFEST Robotics Club"]
    assert len(club) == 1 and club[0][2] == ["Teknofest Robotic Club"]  # trigram, alias kept
    assert "Teknofest Robotic Club" not in names
    assert await invariants(brain) == {}


async def test_procedures_and_episodic_memory(archive):
    brain = await archive.for_person("proc")
    ep = await brain.log_episode(
        EpisodeIn(occurred_at=T0, source="tool", actor="agent:ci", content="deploy log")
    )
    _, s = await commit_and_drain(
        brain,
        outcome(
            "p1",
            Learning(statement="To deploy, push to main then watch the health check.",
                     kind="procedure"),
            episode_ids=[ep.id],
            importance_hint=0.9,
        ),
    )  # fmt: skip
    mems = await rows(brain, "SELECT kind, importance, episode_ids FROM memories ORDER BY kind")
    assert [m[0] for m in mems] == ["episodic", "procedural"]
    assert mems[0][2] == [ep.id] and all(abs(m[1] - 0.9) < 1e-6 for m in mems)
    assert len(s.result.created_memory_ids) == 2
    assert await invariants(brain) == {}


class StubExtractor:
    model_id = "stub@1"

    def __init__(self):
        self.calls = []

    async def extract(self, summary, episodes, known_entities, *, predicates=None):
        self.calls.append((summary, episodes, known_entities, predicates))
        return ExtractionResult(
            entities=[ExtractedEntity(name="Ayla", kind="person")],
            learnings=[Learning(statement="Ayla lives in İzmir. password: x9", subject="Ayla",
                                predicate="Lives In", object="İzmir")],
        )  # fmt: skip


async def test_extractor_used_without_learnings(test_settings):
    stub = StubExtractor()
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32), extractor=stub)
    try:
        brain = await a.for_person("extract")
        ep = await brain.log_episode(
            EpisodeIn(occurred_at=T0, source="user", actor="user", content="Ayla İzmir'de")
        )
        _, s = await commit_and_drain(
            brain, outcome("x1", summary="Talked to Ayla", episode_ids=[ep.id])
        )
        assert s.status == "done" and s.result.redactions == 1
        summary, episodes, _, predicates = stub.calls[0]
        assert episodes == ["Ayla İzmir'de"] and "lives_in" in predicates
        [(model,)] = await rows(brain, "SELECT extractor_model FROM provenance")
        assert model == "stub@1"
        [(pred, stmt)] = await rows(brain, "SELECT predicate, statement FROM facts")
        assert pred == "lives_in" and "x9" not in stmt
        assert await invariants(brain) == {}
    finally:
        await a.close()


async def test_isolation_between_tenants(archive):
    a = await archive.for_person("commit-iso-a")
    b = await archive.for_person("commit-iso-b")
    await commit_and_drain(a, outcome("iso", lives("Ankara", who="Secret Person")))
    assert await rows(b, "SELECT count(*) FROM facts") == [(0,)]
    assert await rows(b, "SELECT count(*) FROM jobs") == [(0,)]
    acc = await b.commit(outcome("iso", lives("Ankara", who="Other")))
    assert not acc.duplicate  # the idempotency key is per tenant


async def test_bad_payload_fails_without_retry(archive):
    brain = await archive.for_person("bad")
    async with brain.pool.connection() as c:
        await c.execute(
            "INSERT INTO jobs (kind, dedupe_key, payload) VALUES ('commit', 'bad', %s)",
            (Jsonb({"outcome": {"nope": 1}}),),
        )
    await commit_jobs.drain(brain)
    [(status, attempts)] = await rows(brain, "SELECT status, attempts FROM jobs")
    assert status == "failed" and attempts == 1


async def test_write_is_atomic(archive, monkeypatch):
    brain = await archive.for_person("atomic")
    calls = {"n": 0}

    class Boom(FakeEmbedder):
        async def embed_documents(self, texts):
            calls["n"] += 1
            raise RuntimeError("embedder down")

    from archive.commit.pipeline import Extracted, scrub_outcome

    o, _ = scrub_outcome(outcome("atom", lives("Ankara")))
    async with brain.pool.connection() as c:
        with pytest.raises(RuntimeError):
            await write(c, o, Extracted(list(o.learnings)), 0, Boom(32), brain.settings)
    assert calls["n"] == 1
    for table in ("provenance", "facts", "memories", "outbox_events"):
        assert await rows(brain, f"SELECT count(*) FROM {table}") == [(0,)]
    async with brain.pool.connection() as c:
        assert await check_invariants(c) == []


async def test_literal_objects_fold_turkish_i(archive):
    brain = await archive.for_person("fold-literal")
    pref = lambda o: Learning(statement=f"Deniz prefers {o}.", subject="Deniz",  # noqa: E731
                              predicate="prefers", object=o)  # fmt: skip
    await commit_and_drain(brain, outcome("f1", pref("IŞIK")))
    _, s = await commit_and_drain(brain, outcome("f2", pref("ışık")))
    assert s.result.deduplicated == 1
    assert (await rows(brain, "SELECT count(*) FROM facts"))[0][0] == 1


async def test_subject_then_object_is_one_entity_with_refined_kind(archive):
    brain = await archive.for_person("kinds")
    await commit_and_drain(
        brain,
        outcome("k1",
                Learning(statement="Robotik Kulübü competes in TEKNOFEST.",
                         subject="Robotik Kulübü", predicate="competes_in", object="TEKNOFEST"),
                Learning(statement="Ece Kaya co-leads Robotik Kulübü.", subject="Ece Kaya",
                         predicate="co_leads", object="Robotik Kulübü")),
    )  # fmt: skip
    ents = await rows(brain, "SELECT kind, canonical_name FROM entities ORDER BY 2")
    assert ents.count(("org", "Robotik Kulübü")) == 1
    assert [n for _, n in ents].count("Robotik Kulübü") == 1
    assert await invariants(brain) == {}


async def test_rerun_does_not_call_the_extractor_again(test_settings):
    stub = StubExtractor()
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32), extractor=stub)
    try:
        brain = await a.for_person("no-second-extract")
        acc, _ = await commit_and_drain(brain, outcome("nx", summary="Talked to Ayla"))
        assert len(stub.calls) == 1
        async with brain.pool.connection() as c:
            cur = await c.execute("SELECT payload FROM jobs WHERE id = %s", (acc.job_id,))
            payload = (await cur.fetchone())[0]
            await commit_jobs.handle_commit(
                c, payload, embedder=brain.embedder, extractor=stub, settings=brain.settings
            )
        assert len(stub.calls) == 1
    finally:
        await a.close()


async def test_fuzzy_match_never_crosses_kinds(archive):
    """Denizli (a place) must not merge into Deniz (a person) at trigram 0.56."""
    brain = await archive.for_person("denizli")
    await commit_and_drain(brain, outcome("z1", lives("Ankara", who="Deniz")))
    await commit_and_drain(
        brain,
        outcome("z2", Learning(statement="Denizli is hot in summer.", subject="Denizli",
                               predicate="status_of", object="hot")),
    )  # fmt: skip
    ents = await rows(brain, "SELECT kind, canonical_name, aliases FROM entities ORDER BY 2")
    deniz = [e for e in ents if e[1] == "Deniz"]
    assert deniz == [("person", "Deniz", [])]
    assert any(e[1] == "Denizli" for e in ents)
    [(subject,)] = await rows(
        brain,
        "SELECT e.canonical_name FROM facts f JOIN entities e ON e.id = f.subject_id "
        "WHERE f.predicate = 'status_of'",
    )
    assert subject == "Denizli"
