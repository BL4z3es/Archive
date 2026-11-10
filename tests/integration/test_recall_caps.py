"""T-023 (H-20): the capped retrievers stay correct and deterministic when caps bite."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import Learning, RecallQuery, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.recall import service as rs
from archive.recall.params import DEFAULT

T0 = datetime.now(UTC).replace(microsecond=0) - timedelta(days=100)
TIGHT = replace(
    DEFAULT,
    fulltext_cap=10,
    fulltext_rare_df=3,
    graph_fanout=2,
    vector_overfetch=1,
    n_per_retriever=8,
)


@pytest.fixture
async def brain(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(64))
    b = await a.for_person("caps")
    for i in range(30):  # "kahve" is common (30 rows), "nadir{i}" is rare
        await b.commit(
            VerifiedOutcome(
                outcome_id=f"o{i}", verified_by="user", summary="",
                occurred_at=T0 + timedelta(days=i),
                learnings=[Learning(
                    statement=f"Hub kahve içer sayı {i} nadir{i}.", subject="Hub",
                    predicate=f"likes_{i}", object=f"Thing{i}", valid_from=T0 + timedelta(days=i),
                )],
            )
        )  # fmt: skip
        await commit_jobs.drain(b)
    yield b
    await rs.drain_background()
    await a.close()


async def ids(brain, q, params):
    return [m.id for m in (await rs.recall(brain, q, params, bump_access=False)).memories]


async def test_capped_recall_is_repeatable_and_fills_k(brain):
    q = RecallQuery(text="Hub kahve nadir7", k=5)
    first = await ids(brain, q, TIGHT)
    assert len(first) == 5
    assert first == await ids(brain, q, TIGHT)


async def test_rare_term_beats_common_filler(brain):
    r = await rs.recall(brain, RecallQuery(text="nadir7", k=3), TIGHT, bump_access=False)
    assert "nadir7" in r.memories[0].text


async def test_fulltext_widens_when_rare_candidates_are_too_few(brain):
    from archive.graph.casefold import fold

    got = await rs.fulltext_retriever(brain, RecallQuery(text="kahve"), 8, fold("kahve"), TIGHT)
    assert len(got) == 8  # "kahve" is common (df > rare_df): the capped widening still fills n


async def test_filtered_vector_falls_back_to_exact(brain):
    q = RecallQuery(text="Hub kahve", kinds=["semantic"], k=5)
    got = await rs.vector_retriever(brain, q, 8, TIGHT)
    exact = await rs.vector_retriever(brain, q, 8, replace(TIGHT, vector_overfetch=50))
    assert len(got) == 8 and got == exact


async def test_graph_fanout_cap_still_answers(brain):
    from archive.graph.casefold import fold

    q = RecallQuery(text="Hub", entities=["Hub"])
    got = await rs.graph_retriever(brain, q, 8, fold("Hub"), TIGHT)
    assert len(got) == 8
    assert got == await rs.graph_retriever(brain, q, 8, fold("Hub"), TIGHT)
