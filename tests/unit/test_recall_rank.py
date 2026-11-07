from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from archive.contracts import RecallQuery
from archive.recall.params import RankParams
from archive.recall.service import (
    Candidate,
    Row,
    decay,
    fuse,
    memory_filter,
    query_terms,
    rrf,
    score,
)

NOW = datetime(2026, 11, 6, tzinfo=UTC)


def test_fuse_and_rrf():
    a, b, c = uuid4(), uuid4(), uuid4()
    fused = fuse({"vector": [a, b], "fulltext": [b, c], "graph": []}, 60)
    assert fused[b].ranks == {"vector": 2, "fulltext": 1}
    assert rrf(fused[b], 60) == pytest.approx(1 / 62 + 1 / 61)
    assert rrf(fused[b], 60) > rrf(fused[a], 60) > rrf(fused[c], 60)


def test_decay_half_lives():
    p = RankParams()
    assert decay("semantic", NOW - timedelta(days=999), NOW, p) == 1.0
    assert decay("episodic", NOW - timedelta(days=30), NOW, p) == pytest.approx(0.5)
    assert decay("procedural", NOW - timedelta(days=180), NOW, p) == pytest.approx(0.5)
    assert decay("summary", NOW + timedelta(days=5), NOW, p) == 1.0  # future: no boost


def test_score_multipliers_and_why():
    c = Candidate(uuid4(), {"vector": 1, "graph": 3})
    row = Row(c.id, "episodic", "t", "t", 1.0, 0.5, 2.0, NOW - timedelta(days=30), None, [])
    s, why = score(c, row, NOW, RankParams())
    expected = (1 / 61 + 1 / 63) * 1.5 * 0.5 * 0.5 * 2.0
    assert s == pytest.approx(expected) and why["score"] == pytest.approx(expected)
    assert why["vector_rank"] == 1 and why["graph_rank"] == 3 and "fulltext_rank" not in why


def test_query_terms_drop_stopwords_and_fold_first():
    assert query_terms("where does deniz live") == ["deniz", "live"]
    assert query_terms("deniz nerede yaşıyor") == ["deniz", "yaşıyor"]


def test_memory_filter_modes():
    w, p = memory_filter(RecallQuery(text="x"))
    assert "status = 'active'" in w.as_string(None) and p == []
    w, p = memory_filter(RecallQuery(text="x", as_of=NOW))
    assert "recorded_at <= %s" in w.as_string(None) and p == [NOW, NOW, NOW]
    w, p = memory_filter(RecallQuery(text="x", include_superseded=True, kinds=["semantic"]))
    assert "retracted" in w.as_string(None) and p == [["semantic"]]
