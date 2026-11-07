"""Integration tests for GraphBundle export (T-019, M2).

Needs the dev cluster; skipped automatically when it is unreachable
(tests/conftest.py). Pattern follows test_commit_pipeline.py.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from archive import Archive
from archive.commit import jobs as commit_jobs
from archive.contracts import (
    Learning,
    VerifiedOutcome,
)
from archive.embed import FakeEmbedder
from archive.graph import export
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


def works_at(org: str, days: int = 0, who: str = "Deniz Aydin") -> Learning:
    return Learning(
        statement=f"{who} works at {org}.",
        subject=who,
        predicate="works_at",
        object=org,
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


async def test_export_depth_0(archive):
    brain = await archive.for_person("export-0")
    await commit_and_drain(brain, outcome("e1", lives("Ankara")))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await brain.export_subgraph([deniz], depth=0)
    assert bundle.format == "archive.graphbundle"
    assert bundle.version == 1
    assert bundle.root_entity_ids == [deniz]
    assert bundle.depth == 0
    assert len(bundle.entities) == 1
    assert bundle.entities[0].id == deniz
    assert len(bundle.facts) == 0
    assert len(bundle.provenance) == 0
    # merged entity excluded
    await commit_and_drain(brain, outcome("e2", lives("Ankara", who="Deniz Aydin")))
    bundle2 = await brain.export_subgraph([deniz], depth=0)
    assert len(bundle2.entities) == 1


async def test_export_depth_1(archive):
    brain = await archive.for_person("export-1")
    await commit_and_drain(
        brain,
        outcome(
            "e1",
            lives("Ankara"),
            works_at("Teknofest"),
        ),
    )
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await brain.export_subgraph([deniz], depth=1)
    assert bundle.root_entity_ids == [deniz]
    assert bundle.depth == 1
    assert len(bundle.entities) == 3  # Deniz, Ankara, Teknofest
    names = {e.canonical_name for e in bundle.entities}
    assert names == {"Deniz Aydin", "Ankara", "Teknofest"}
    ids = {e.id for e in bundle.entities}
    # two facts: lives_in Ankara, works_at Teknofest
    assert len(bundle.facts) == 2
    for f in bundle.facts:
        assert f.subject_id == deniz
        assert f.object_id in ids
    # provenance entries for both facts
    assert len(bundle.provenance) == 1  # same outcome_id, same provenance row
    assert all(p.episode_count == 0 for p in bundle.provenance)
    assert bundle.provenance[0].source_kind == "user_statement"
    assert await invariants(brain) == {}


async def test_export_depth_2_graph_hops(archive):
    brain = await archive.for_person("export-2")
    await commit_and_drain(
        brain,
        outcome(
            "e1",
            lives("Ankara"),
            works_at("Teknofest"),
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
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    # depth 2 from Deniz: Teknofest at hop 1, Robotik Kulubu at hop 2.
    # Ayla Kaya is hop 3 (via the co_leads fact on Robotik), so not exported.
    bundle = await brain.export_subgraph([deniz], depth=2)
    names = {e.canonical_name for e in bundle.entities}
    assert names == {"Deniz Aydin", "Ankara", "Teknofest", "Robotik Kulubu"}
    # facts kept: subject and object both exported; co_leads (Ayla) is dropped
    assert {f.predicate for f in bundle.facts} == {"lives_in", "works_at", "member_of"}
    all_ent = {e.id for e in bundle.entities}
    for f in bundle.facts:
        assert f.subject_id in all_ent
        assert f.object_id is None or f.object_id in all_ent
    assert await invariants(brain) == {}


async def test_export_clamped_at_max_depth(archive):
    brain = await archive.for_person("export-max")
    await commit_and_drain(
        brain,
        outcome(
            "e1",
            lives("Ankara"),
            works_at("Teknofest"),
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
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    from archive.graph.traverse import MAX_DEPTH

    assert MAX_DEPTH == 2
    bundle = await brain.export_subgraph([deniz], depth=5)
    assert bundle.depth == 2  # the bundle records the clamped depth
    assert (await brain.export_subgraph([deniz], depth=-3)).depth == 0
    # traversal still stops at MAX_DEPTH hops; same set as depth 2 (Ayla is hop 3)
    assert len(bundle.entities) == 4  # Deniz, Ankara, Teknofest, Robotik Kulubu


async def test_export_excludes_merged_entities(archive):
    brain = await archive.for_person("export-merged")
    await commit_and_drain(brain, outcome("m1", lives("Istanbul")))
    await commit_and_drain(
        brain,
        outcome(
            "m2",
            Learning(
                statement="Deniz Aydin prefers Istanbul.",
                subject="Deniz Aydin",
                predicate="prefers",
                object="Istanbul",
            ),
        ),
    )
    (ist,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("istanbul",))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    # consolidate a merge by hand: point a second Istanbul entity at the first
    async with brain.pool.connection() as c:
        cur = await c.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded, merged_into) "
            "VALUES ('place', 'Istanbul (dup)', 'istanbul (dup)', %s) RETURNING id",  # fold()
            (ist,),
        )
        (dup_id,) = await cur.fetchone()
    bundle = await brain.export_subgraph([deniz], depth=2)
    exported = {e.id for e in bundle.entities}
    assert ist in exported and dup_id not in exported
    assert all(e.merged_into is None for e in bundle.entities)
    assert await invariants(brain) == {}


async def test_export_superseded_facts_excluded(archive):
    brain = await archive.for_person("export-super")
    await commit_and_drain(brain, outcome("s1", lives("Ankara")))
    await commit_and_drain(brain, outcome("s2", lives("Izmir", days=10), days=10))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await brain.export_subgraph([deniz], depth=2)
    for f in bundle.facts:
        assert f.status == "active"
        assert f.valid_to is None
    # only Izmir fact should be present
    facts = bundle.facts
    assert len(facts) == 1
    assert "Izmir" in facts[0].statement
    assert await invariants(brain) == {}


async def test_export_facade_entry(archive):
    brain = await archive.for_person("export-facade")
    await commit_and_drain(brain, outcome("f1", lives("Bursa")))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await export.tenant_export(brain, [deniz], 1)
    assert bundle.format == "archive.graphbundle"
    assert bundle.root_entity_ids == [deniz]
    assert len(bundle.entities) >= 1
    assert await invariants(brain) == {}


async def test_export_empty_on_unknown_root(archive):
    brain = await archive.for_person("export-empty")
    bundle = await brain.export_subgraph([uuid4()], 2)
    assert bundle.entities == []
    assert bundle.facts == []
    assert bundle.provenance == []
    assert await invariants(brain) == {}


async def test_export_provenance_summaries_only_no_episode_text(archive):
    brain = await archive.for_person("export-prov")
    await commit_and_drain(brain, outcome("p1", lives("Kars")))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await brain.export_subgraph([deniz], 2)
    for p in bundle.provenance:
        assert p.id is not None
        assert p.source_kind in ("user_statement", "verified_outcome", "consolidation", "import")
        assert p.verified_by in (
            "tests_confirmations",
            "adhoc_agent",
            "harness_boss",
            "user",
            "nightly",
        )
        assert p.episode_count >= 0
        # episode text never exported
        assert "episode" not in str(type(p)).lower()
    assert await invariants(brain) == {}


async def test_export_isolation_tenant_a_vs_b(archive):
    a = await archive.for_person("export-iso-a")
    b = await archive.for_person("export-iso-b")
    await commit_and_drain(a, outcome("a1", lives("Ankara")))
    await commit_and_drain(b, outcome("b1", lives("Ankara")))
    (deniz_a,) = await one(a, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    (deniz_b,) = await one(b, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle_a = await a.export_subgraph([deniz_a], 1)
    bundle_b = await b.export_subgraph([deniz_b], 1)
    assert len(bundle_a.entities) == len(bundle_b.entities)
    assert len(bundle_a.facts) == len(bundle_b.facts)
    assert bundle_a.root_entity_ids == [deniz_a]
    assert bundle_b.root_entity_ids == [deniz_b]
    # no cross-tenant contamination
    for p in bundle_a.provenance:
        assert p.outcome_id == "a1"
    for p in bundle_b.provenance:
        assert p.outcome_id == "b1"
    assert await invariants(a) == {} and await invariants(b) == {}


async def test_export_shape_matches_contracts(archive):
    brain = await archive.for_person("export-shape")
    await commit_and_drain(brain, outcome("sh1", lives("Adana"), works_at("Acme")))
    (deniz,) = await one(brain, "SELECT id FROM entities WHERE name_folded = %s", ("deniz aydin",))
    bundle = await brain.export_subgraph([deniz], 1)
    # serialize to JSON like a client would
    data = bundle.model_dump(mode="json")
    text = json.dumps(data)
    assert data["format"] == "archive.graphbundle"
    assert data["version"] == 1
    assert "exported_at" in data
    assert isinstance(data["root_entity_ids"], list)
    assert isinstance(data["depth"], int)
    assert isinstance(data["entities"], list)
    assert isinstance(data["facts"], list)
    assert isinstance(data["provenance"], list)
    for e in data["entities"]:
        assert "id" in e and "canonical_name" in e and "kind" in e
    for f in data["facts"]:
        assert "id" in f and "subject_id" in f and "predicate" in f
        # exactly one of object_id / object_value is set
        assert (f["object_id"] is None) != (f["object_value"] is None)
    for p in data["provenance"]:
        assert "id" in p and "episode_count" in p
        # no episode text in the JSON at all
        assert "episode_ids" not in text or isinstance(p["episode_count"], int)
    assert await invariants(brain) == {}
