# Evals

Archive's quality is a number, not a feeling. This directory holds the retrieval eval harness (built in T-006), datasets, and reports.

## Dataset format (`evals/datasets/<suite>/`)

| File | Content |
|---|---|
| `timeline.jsonl` | Ordered events: `{"t": "...", "type": "episode" \| "outcome", "data": {...}}` replayed through the public API into a fresh tenant |
| `questions.jsonl` | `{"id", "category", "query": RecallQuery, "gold": {"must_include": [match], "must_exclude": [match]}, "lang": "tr" \| "en" \| "mixed"}` |

A `match` identifies a memory by a stable `label` attached in the timeline (`metadata.eval_label`), never by uuid.

## Categories

| Category | Tests | Example |
|---|---|---|
| `single_hop` | Direct fact recall | "Which laptop does Unal use?" |
| `multi_hop` | Needs graph expansion | "Who co-leads the club that competes in TEKNOFEST?" |
| `temporal` | `as_of` correctness | "Where did X live in March?" |
| `knowledge_update` | Superseded facts excluded | After a move, "where does X live" must not return the old city |
| `abstention` | Nothing relevant exists | Top result score below threshold, or `must_include` empty |
| `cross_lingual` | Query in TR, memory in EN (and reverse) | "Unal'ın bilgisayarı ne?" |
| `task_isolation` | Working set of task A never surfaces in task B | |

## Metrics

| Metric | Definition | Core? |
|---|---|---|
| `recall@5`, `recall@10` | Fraction of `must_include` found in top k | yes |
| `mrr` | Mean reciprocal rank of first `must_include` | yes |
| `stale_rate` | Fraction of queries where a `must_exclude` appears in top k | yes (lower is better) |
| `abstention_precision` | Correct abstentions / abstentions | no |
| `isolation_violations` | Count, must be 0 | yes (hard gate) |
| `p50_ms`, `p95_ms` | Recall latency | yes |

## Gate (R11)

A change regresses if, on the `seed` suite: any core quality metric drops by more than **0.02 absolute**, `stale_rate` rises by more than 0.02, `isolation_violations > 0`, or `p95_ms` rises by more than 25%. Tolerances can be changed only by ADR.

## Reports

`env/bin/python -m evals.run --suite seed` writes `evals/reports/<YYYY-MM-DD>-<shortsha>-<suite>.md` with metrics, per-category tables, and the 10 worst queries with their `why` breakdown. `evals/reports/BASELINE.md` is the current reference; it is updated only when a change is accepted.

## Growing the set

Every real miss observed in daily use becomes a regression question in `evals/datasets/regressions/`. Personal data never goes into the repo: regression cases are rewritten with fictional names before being added.
