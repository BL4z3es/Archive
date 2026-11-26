"""T-114 research packers: budget, deterministic output, and Limbo controls."""

from __future__ import annotations

import pytest

from archive.embed import HashingEmbedder
from archive.tokens import CharTokenCounter
from evals.bench.generator import generate
from evals.conditions import REGISTRY, make
from evals.conditions.research.packing import PackingResearch
from evals.run import blind, build_store, run_world

METHODS = [
    *(f"r_packing_render{i}" for i in range(3)),
    *(f"r_packing_mmr{i}" for i in (50, 70, 90)),
    *(f"r_packing_coverage{i}" for i in (25, 50, 75)),
    *(f"r_packing_density{i}" for i in (0, 50, 100)),
    *(f"r_packing_dedup{i}" for i in (95, 98, 100)),
    "r_packing_pool_v1",
    "r_packing_pool_v2",
    "r_packing_pool_wide",
    *(f"r_packing_rrf{i}" for i in (20, 60, 100)),
    *(f"r_packing_quota{i}" for i in (25, 50, 75)),
]


def test_all_research_conditions_registered():
    assert set(METHODS) <= REGISTRY.keys()
    assert len(METHODS) == 24
    for name in METHODS:
        assert make(name).__doc__


def _loads(world, name, embedder, counter, budgets=(0, 1, 10, 100, 1000, 100_000)):
    store = build_store(world, embedder, embedder.embed([n.embed_text() for n in world.nodes]))
    condition = make(name)
    condition.setup(world, store, embedder, counter)
    out = []
    for budget in budgets:
        result = condition.load(blind(world.tasks[0]), None, "", budget)
        out.append((result.node_ids, result.text, result.tokens))
    store.close()
    return out


@pytest.mark.parametrize("name", METHODS)
def test_budget_determinism_and_no_text_truncation(name):
    world = generate(0, "smoke")
    embedder = HashingEmbedder()
    counter = CharTokenCounter()
    loads = _loads(world, name, embedder, counter)
    repeat = _loads(world, name, embedder, counter)
    assert loads == repeat
    nodes = {node.id: node for node in world.nodes}
    for (ids, text, used), budget in zip(loads, (0, 1, 10, 100, 1000, 100_000), strict=True):
        assert used <= budget
        assert counter.count(text) <= budget
        assert len(ids) == len(set(ids))
        for nid in ids:
            header = f"[{nodes[nid].kind}] {nodes[nid].label} (id={nid})"
            assert header in text
            if nodes[nid].text:
                assert f"  {nodes[nid].text}\n" in f"{text}\n"


@pytest.mark.parametrize(("research", "baseline"), [
    ("r_packing_pool_v1", "limbo"),
    ("r_packing_pool_v2", "limbo_v2"),
])  # fmt: skip
def test_pool_controls_match_limbo(research, baseline):
    world = generate(0, "smoke")
    embedder = HashingEmbedder()
    counter = CharTokenCounter()
    assert _loads(world, research, embedder, counter) == _loads(world, baseline, embedder, counter)


def test_smoke_world_runner_all_conditions():
    rows = run_world(generate(0, "smoke"), 0, METHODS, {}, [4096, 8192], "hashing")
    assert {row["condition"] for row in rows} == set(METHODS)
    assert all(row["tokens"] <= row["budget"] for row in rows)


def test_parameters_rejected():
    with pytest.raises(ValueError):
        PackingResearch("bad", method="unknown")
    with pytest.raises(ValueError):
        PackingResearch("bad", relations=3)
    with pytest.raises(ValueError):
        PackingResearch("bad", reserve=1.1)
