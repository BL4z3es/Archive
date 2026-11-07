from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pytest

from evals import build_seed, gate, report
from evals.fake import FakeArchive
from evals.harness import CORE, Labels, QuestionResult, load_jsonl, run_suite, shift_suite
from evals.run import main

SEED = Path(build_seed.__file__).resolve().parent / "datasets" / "seed"
BASE = {"recall@5": 0.8, "recall@10": 0.9, "mrr": 0.7, "stale_rate": 0.0,
        "isolation_violations": 0.0, "p95_ms": 100.0}  # fmt: skip


def test_seed_files_are_what_the_generator_writes(tmp_path):
    build_seed.write(tmp_path)
    for name in ("timeline.jsonl", "questions.jsonl"):
        assert (tmp_path / name).read_bytes() == (SEED / name).read_bytes(), name


def test_seed_shape():
    timeline, questions = load_jsonl(SEED / "timeline.jsonl"), load_jsonl(SEED / "questions.jsonl")
    assert 60 <= len(timeline) <= 120
    cats = Counter(q["category"] for q in questions)
    expected = {"single_hop", "multi_hop", "temporal", "knowledge_update", "abstention",
                "cross_lingual", "task_isolation"}  # fmt: skip
    assert set(cats) == expected and all(n >= 15 for n in cats.values())
    assert sum(q["lang"] != "en" for q in questions) / len(questions) >= 0.30
    assert len({q["id"] for q in questions}) == len(questions)


def test_seed_is_fictional():
    blob = (SEED / "timeline.jsonl").read_text() + (SEED / "questions.jsonl").read_text()
    for real in ("Unal", "Ünal", "BL4z3es", "racknerd", "@gmail"):
        assert real.lower() not in blob.lower()


def test_every_gold_label_is_defined():
    timeline, questions = load_jsonl(SEED / "timeline.jsonl"), load_jsonl(SEED / "questions.jsonl")
    defined = {lab for e in timeline for lab in e.get("labels", {}).get("learnings", [])}
    defined |= {e["labels"]["summary"] for e in timeline if e.get("labels", {}).get("summary")}
    defined |= {e["label"] for e in timeline if e.get("label")}
    for q in questions:
        for lab in q["gold"]["must_include"] + q["gold"]["must_exclude"]:
            assert lab in defined, (q["id"], lab)


def test_shift_moves_everything_after_now():
    timeline, questions = load_jsonl(SEED / "timeline.jsonl"), load_jsonl(SEED / "questions.jsonl")
    now = datetime(2030, 1, 1, tzinfo=UTC)
    t2, q2 = shift_suite(timeline, questions, now)
    assert min(datetime.fromisoformat(e["t"]) for e in t2) > now
    asof = [datetime.fromisoformat(q["query"]["as_of"]) for q in q2 if q["query"].get("as_of")]
    assert asof and min(asof) > now


def test_label_mapping_needs_id_and_text():
    labels = Labels(created={"a": {"m1"}}, text={"a": "Deniz lives in Ankara."})
    assert labels.labels_of("m1", "  Deniz lives in Ankara. ") == ["a"]
    assert labels.labels_of("m2", "Deniz lives in Ankara.") == []
    assert labels.labels_of("m1", "Deniz lives in İzmir.") == []


def test_question_metrics():
    q = QuestionResult("x", "single_hop", "en", {"text": "t"}, ["a", "b"], ["old"],
                       [["z"], ["a"], ["old"]], 0.5, 1.0)  # fmt: skip
    assert q.recall_at(5) == 0.5 and q.reciprocal_rank() == 0.5 and q.stale() is True
    assert q.recall_at(1) == 0.0


async def test_fake_run_reports_every_metric(tmp_path):
    res = await run_suite(FakeArchive(), SEED, meta={"target": "fake"})
    assert res.replay_errors == []
    for m in (*CORE, "abstention_precision"):
        assert m in res.metrics
    assert res.metrics["isolation_violations"] == 0
    assert res.by_category["knowledge_update"]["stale_rate"] == 0
    text = report.render(res)
    assert json.loads(text.split("```json\n")[1].split("\n```")[0])["metrics"] == res.metrics


def test_gate_passes_within_tolerance():
    cur = dict(BASE, **{"recall@5": 0.79, "p95_ms": 120.0, "stale_rate": 0.01})
    assert gate.failures(cur, BASE) == []


@pytest.mark.parametrize(
    ("change", "expect"),
    [
        ({"recall@10": 0.85}, "recall@10 dropped"),
        ({"mrr": 0.6}, "mrr dropped"),
        ({"stale_rate": 0.05}, "stale_rate rose"),
        ({"isolation_violations": 1.0}, "isolation_violations"),
        ({"p95_ms": 130.0}, "p95_ms rose"),
    ],
)
def test_gate_fails_on_synthetic_regression(change, expect):
    failures = gate.failures(dict(BASE, **change), BASE)
    assert len(failures) == 1 and expect in failures[0]


def test_cli_fake_and_compare(tmp_path, capsys):
    out = tmp_path / "r.md"
    assert main(["--suite", "seed", "--target", "fake", "--out", str(out)]) == 0
    assert gate.read_metrics(out)["questions"] == 105
    worse = tmp_path / "base.md"
    metrics = dict(gate.read_metrics(out), **{"recall@10": 1.0})
    worse.write_text("```json\n" + json.dumps({"metrics": metrics}) + "\n```\n")
    assert (
        main(["--suite", "seed", "--target", "fake", "--out", str(out), "--compare", str(worse)])
        == 1
    )
    assert "GATE FAIL" in capsys.readouterr().out
