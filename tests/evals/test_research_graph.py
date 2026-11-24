"""T-113 graph research conditions: budget and determinism on the smoke world."""

import pytest

from evals.bench.generator import generate
from evals.conditions.research.graph import METHODS, fuse
from evals.run import run_world

NAMES = [f"r_graph_{key}" for key in METHODS]


def _strip(rows):
    return [{k: v for k, v in r.items() if k != "ms"} for r in rows]


@pytest.mark.parametrize("names", [NAMES])
def test_within_budget_and_deterministic(names):
    world = generate(0, "smoke")
    a = run_world(world, 0, names, {}, [4096], "hashing")  # runner asserts the budget
    b = run_world(world, 0, names, {}, [4096], "hashing")
    assert {r["condition"] for r in a} == set(names)
    assert _strip(a) == _strip(b)
    assert all(r["tokens"] <= r["budget"] for r in a)


def test_reciprocal_rank_fusion_is_deterministic():
    assert fuse(["a", "b", "c"], ["c", "b", "d"]) == ["c", "b", "a", "d"]
    assert fuse([]) == []
