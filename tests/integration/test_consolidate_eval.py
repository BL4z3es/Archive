"""The seed eval after a consolidation pass must not regress beyond the R11 gate."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from archive import Archive
from archive.commit.jobs import drain
from archive.consolidate.jobs import handle
from archive.embed import FakeEmbedder
from evals import gate
from evals.harness import ask, load_jsonl, replay, score, shift_suite

SEED = Path(__file__).resolve().parents[2] / "evals" / "datasets" / "seed"
BASELINE = Path(__file__).resolve().parents[2] / "evals" / "reports" / "BASELINE-fake.md"


async def test_eval_after_consolidation_within_gate(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(64))
    try:
        brain = await a.for_person("cons-eval")
        timeline, questions = shift_suite(
            load_jsonl(SEED / "timeline.jsonl"),
            load_jsonl(SEED / "questions.jsonl"),
            datetime.now(UTC),
        )
        labels, errors = await replay(brain, timeline, drain=drain)
        assert errors == []
        async with brain.pool.connection() as c:
            await handle(c, {}, tenant=brain)
        metrics = score(await ask(brain, questions, labels), 0.0)
        baseline = gate.read_metrics(BASELINE)
        quality = {
            k: metrics[k]
            for k in ("recall@5", "recall@10", "mrr", "stale_rate", "isolation_violations")
        }
        failures = [f for f in gate.failures(metrics | {"p95_ms": 0.0}, baseline) if "p95" not in f]
        assert failures == [], (failures, quality)
    finally:
        await a.close()
