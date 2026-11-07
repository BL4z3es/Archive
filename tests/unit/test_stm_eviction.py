from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from archive.errors import BudgetExceeded
from archive.stm.service import Item, plan_eviction
from archive.tokens import CharEstimateCounter

T = datetime(2026, 11, 7, tzinfo=UTC)


def item(tokens, score=0.0, pinned=False, age=0):
    return Item(uuid4(), pinned, score, tokens, T + timedelta(seconds=age))


def test_counter_is_conservative():
    c = CharEstimateCounter()
    assert c.count("") == 0 and c.count("abc") == 1 and c.count("x" * 35) == 10
    assert c.count("İstanbul'a taşındı") == 6


def test_evicts_lowest_score_unpinned_first():
    low, mid, high = item(4, 0.1), item(4, 0.5), item(4, 0.9)
    pin = item(4, 0.0, pinned=True)
    assert plan_eviction([low, mid, high, pin], 12) == [low.id]
    assert plan_eviction([low, mid, high, pin], 8) == [low.id, mid.id]
    assert plan_eviction([low, mid, high, pin], 16) == []


def test_ties_evict_oldest_first():
    old, new = item(5, 0.5, age=0), item(5, 0.5, age=10)
    assert plan_eviction([new, old], 5) == [old.id]


def test_pinned_over_budget_raises():
    with pytest.raises(BudgetExceeded):
        plan_eviction([item(6, pinned=True), item(6, pinned=True)], 10)
