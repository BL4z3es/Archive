from __future__ import annotations

import statistics
import time
from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import Learning, RecallQuery, VerifiedOutcome
from archive.embed import FakeEmbedder, registry
from archive.graph.casefold import fold
from archive.recall import service as recall_service

NOW = datetime.now(UTC).replace(microsecond=0)
T0 = NOW - timedelta(days=100)  # recent: episodic decay stays mild


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(64))
    yield a
    await recall_service.drain_background()
    await a.close()


def fact(stmt, s, p, o, days=0):
    return Learning(statement=stmt, subject=s, predicate=p, object=o,
                    valid_from=T0 + timedelta(days=days))  # fmt: skip


async def commit(brain, oid, *learnings, days=0, summary=""):
    await brain.commit(
        VerifiedOutcome(outcome_id=oid, verified_by="user", occurred_at=T0 + timedelta(days=days),
                        summary=summary, learnings=list(learnings))
    )  # fmt: skip
    await commit_jobs.drain(brain)


@pytest.fixture
async def brain(archive):
    b = await archive.for_person("recall-story")
    await commit(b, "o1", fact("Deniz Aydın lives in Ankara.", "Deniz Aydın", "lives_in", "Ankara"))
    await commit(
        b, "o2", fact("Deniz Aydın uses a ThinkPad X1 laptop.", "Deniz Aydın", "uses_laptop",
                      "ThinkPad X1"), days=5,
    )  # fmt: skip
    await commit(
        b, "o3",
        fact("Robotik Kulübü competes in TEKNOFEST.", "Robotik Kulübü", "competes_in", "TEKNOFEST"),
        fact("Ece Kaya co-leads Robotik Kulübü.", "Ece Kaya", "co_leads", "Robotik Kulübü"),
        days=10,
    )  # fmt: skip
    await commit(
        b, "o4", fact("Deniz Aydın lives in İstanbul.", "Deniz Aydın", "lives_in", "İstanbul",
                      days=90), days=90,
    )  # fmt: skip
    await commit(b, "o5", summary="Deniz İstanbul'a taşındı ve yeni ofise başladı.", days=91)
    return b


def texts(result):
    return [m.text for m in result.memories]


async def test_current_by_default_and_stale_excluded(brain):
    r = await brain.recall(RecallQuery(text="Where does Deniz Aydın live?", k=5))
    assert "Deniz Aydın lives in İstanbul." in texts(r)
    assert "Deniz Aydın lives in Ankara." not in texts(r)


async def test_include_superseded(brain):
    r = await brain.recall(RecallQuery(text="Deniz Aydın lives", k=10, include_superseded=True))
    assert {"Deniz Aydın lives in Ankara.", "Deniz Aydın lives in İstanbul."} <= set(texts(r))


async def test_as_of_needs_valid_time_and_recorded_time(archive):
    """as_of = t: valid at t AND recorded by t (ARCHITECTURE §5)."""
    b = await archive.for_person("recall-asof")
    await commit(b, "a1", fact("Mert lives in Bursa.", "Mert", "lives_in", "Bursa", days=-50),
                 days=-50)  # fmt: skip
    move = NOW - T0 + timedelta(days=30)  # a move planned 30 days from now
    await commit(b, "a2", Learning(statement="Mert lives in İzmir.", subject="Mert",
                                   predicate="lives_in", object="İzmir",
                                   valid_from=T0 + move))  # fmt: skip
    now = datetime.now(UTC)
    r = await b.recall(RecallQuery(text="Mert lives in", k=5, as_of=now))
    assert "Mert lives in Bursa." in texts(r) and "Mert lives in İzmir." not in texts(r)
    r = await b.recall(RecallQuery(text="Mert lives in", k=5, as_of=now + timedelta(days=40)))
    assert "Mert lives in İzmir." in texts(r) and "Mert lives in Bursa." not in texts(r)
    before_recording = now - timedelta(days=1)  # valid then, but Archive did not know yet
    r = await b.recall(RecallQuery(text="Mert lives in", k=5, as_of=before_recording))
    assert r.memories == []


async def test_turkish_folded_fulltext(brain):
    r = await brain.recall(RecallQuery(text="İSTANBUL'A TAŞINDI", k=3))
    assert r.memories and r.memories[0].text.startswith("Deniz İstanbul'a taşındı")
    assert "fulltext_rank" in r.memories[0].why


async def test_multi_hop_via_graph(brain):
    r = await brain.recall(
        RecallQuery(text="Who co-leads the club that competes in TEKNOFEST?", k=5)
    )
    hit = next(m for m in r.memories if m.text == "Ece Kaya co-leads Robotik Kulübü.")
    assert "graph_rank" in hit.why


async def test_kinds_filter_why_and_budget(brain):
    r = await brain.recall(RecallQuery(text="Deniz", k=10, kinds=["episodic"]))
    assert r.memories and all(m.kind == "episodic" for m in r.memories)
    r = await brain.recall(RecallQuery(text="Deniz Aydın laptop", k=10, token_budget=15))
    assert r.tokens <= 15
    for m in r.memories:
        assert {"rrf", "importance_mult", "decay", "confidence", "feedback", "score"} <= set(m.why)
    assert r.latency_ms > 0


async def test_entities_bias_by_name(brain):
    r = await brain.recall(RecallQuery(text="what", k=5, entities=["ThinkPad X1"]))
    assert "Deniz Aydın uses a ThinkPad X1 laptop." in texts(r)


async def test_access_stats_updated_in_background(brain):
    r = await brain.recall(RecallQuery(text="ThinkPad laptop", k=1))
    await recall_service.drain_background()
    async with brain.pool.connection() as c:
        cur = await c.execute(
            "SELECT access_count FROM memories WHERE id = %s", (r.memories[0].id,)
        )
        assert (await cur.fetchone())[0] >= 1


async def test_isolation(archive, brain):
    other = await archive.for_person("recall-other")
    r = await other.recall(RecallQuery(text="Deniz Aydın İstanbul Ankara ThinkPad", k=10))
    assert r.memories == []


async def test_graph_neighbors_and_entity(brain):
    ece = await brain.entity("ece kaya")
    assert ece and ece.canonical_name == "Ece Kaya" and ece.facts[0].predicate == "co_leads"
    view = await brain.neighbors(ece.id, depth=2)
    assert {e.canonical_name for e in view.entities} >= {"Ece Kaya", "Robotik Kulübü", "TEKNOFEST"}
    deniz = await brain.entity("DENİZ AYDIN")
    now_view = await brain.neighbors(deniz.id, 1)
    assert "İstanbul" in {e.canonical_name for e in now_view.entities}
    assert "Ankara" not in {e.canonical_name for e in now_view.entities}  # superseded edge
    unknown_yet = await brain.neighbors(deniz.id, 1, datetime.now(UTC) - timedelta(days=1))
    assert {e.canonical_name for e in unknown_yet.entities} == {"Deniz Aydın"}  # recorded later
    assert await brain.entity("nobody") is None


async def test_p95_latency_10k_memories(archive, capsys):
    b = await archive.for_person("recall-10k")
    emb = b.embedder
    async with b.pool.connection() as c:
        rec = await registry.ensure_active(c, emb)
        cur = await c.execute(
            "INSERT INTO provenance (source_kind, verified_by) VALUES ('verified_outcome','user') "
            "RETURNING id"
        )
        prov = (await cur.fetchone())[0]
        words = "ankara istanbul robot kulüp laptop proje toplantı deniz teknofest sensor motor"
        words = (words + " ders sınav kahve çay kitap").split()
        rows = [
            (f"memory {i} {words[i % 16]} {words[(i * 7) % 16]} {words[(i * 13) % 16]}",)
            for i in range(10_000)
        ]
        texts_ = [r[0] for r in rows]
        cur = await c.execute(
            "INSERT INTO memories (kind, text, text_folded, valid_from, provenance_id) "
            "SELECT 'episodic', t, f, now(), %s FROM unnest(%s::text[], %s::text[]) AS u(t, f) "
            "RETURNING id, text",
            (prov, texts_, [fold(x) for x in texts_]),
        )
        inserted = await cur.fetchall()
        vecs = await emb.embed_documents([t for _, t in inserted])
        await registry.write_vectors(c, rec, [i for i, _ in inserted], vecs)
        await c.execute("ANALYZE memories")
    for _ in range(3):
        await b.recall(RecallQuery(text="robot kulüp"))
    times = []
    for i in range(60):
        q = f"{words[i % 16]} {words[(i * 3) % 16]} toplantısı"
        start = time.perf_counter()
        await b.recall(RecallQuery(text=q, k=10))
        times.append((time.perf_counter() - start) * 1000)
    p95 = statistics.quantiles(times, n=100)[94]
    with capsys.disabled():
        print(f"\nrecall over 10k memories: p50={statistics.median(times):.1f} ms "
              f"p95={p95:.1f} ms (n=60, FakeEmbedder dim 64)")  # fmt: skip
    assert p95 < 300
