# Evals

Archive's quality is a number, not a feeling. This directory holds the retrieval eval harness (built in T-006), datasets, and reports.

## Dataset format (`evals/datasets/<suite>/`)

| File | Content |
|---|---|
| `timeline.jsonl` | Ordered events: `{"t": "...", "type": "episode" \| "outcome", "data": {...}}` replayed through the public API into a fresh tenant |
| `questions.jsonl` | `{"id", "category", "query": RecallQuery, "gold": {"must_include": [match], "must_exclude": [match]}, "lang": "tr" \| "en" \| "mixed"}` |

A `match` identifies a memory by a stable `label` attached in the timeline (`metadata.eval_label`), never by uuid.

### Timeline event types (T-006)

| `type` | Shape | Replayed as |
|---|---|---|
| `episode` | `{"t", "type", "data": EpisodeIn}` with `data.metadata.eval_label` | `log_episode` |
| `outcome` | `{"t", "type", "data": VerifiedOutcome, "labels": {"summary": label \| null, "learnings": [label, ...]}}` (one label per learning, same order; beside `data` because VerifiedOutcome forbids extra fields) | `commit`, then poll `commit_status` until done |
| `working_set_open` | `{"t", "type", "data": WorkingSetOpen}` | `open_working_set` |
| `working_set_add` | `{"t", "type", "task_id", "label", "data": WorkingSetAdd}` (inline notes) | `add_to_working_set` |

### Label mapping

| Rule | |
|---|---|
| What the pipeline writes (T-011 contract) | a semantic memory per fact learning and a procedural memory per procedure learning, with text = the learning's `statement`; one episodic memory per outcome with text = its `summary` |
| How a recalled memory gets a label | label L matches memory m iff m's id is among the `created_memory_ids` of L's outcome and m's text equals L's expected text (stripped, NFC) |
| Superseded facts | keep their memory ids, so `must_exclude` works by label |
| Working-set labels | match working-set items by text (`task_isolation`) |

### Time shift

Every timestamp in a suite (`t`, `occurred_at`, `valid_from`, `as_of`) is moved so the first event lands one day after the replay. The as-of rule also requires `recorded_at <= as_of` (ARCHITECTURE §5) and `recorded_at` is the replay time, so an unshifted past `as_of` could never see anything.

### Known gaps

| Gap | Effect |
|---|---|
| Shifted timestamps are after the wall clock at question time | episodic/procedural/summary `decay` is 1.0 in every run, so half-life changes are invisible to the gate until recall takes an injectable "now" |
| `recorded_at` is the replay time, before every shifted `as_of` | the `recorded_at <= as_of` half of the as-of rule is not exercised here (integration tests cover it) |
| task_isolation notes are inline working-set items, never memories | the category feeds `isolation_violations` only; recall metrics print n/a |

### Abstention

An abstention is "no result with score >= threshold" (default 0.0, i.e. no results at all). Hybrid recall almost always returns something, so `abstention_precision` is informational (not core) until a score threshold is calibrated.

### Seed suite

`evals/datasets/seed/` is written by `python -m evals.build_seed` (deterministic, fictional persona "Deniz Aydın"; a test checks the files match the generator): 111 events, 105 questions (15 per category), 46% Turkish queries.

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

`env/bin/python -m evals.run --suite seed [--target fake|library] [--out PATH] [--compare BASELINE.md]` writes `evals/reports/<YYYY-MM-DD>-<shortsha>-<suite>.md` with metrics, per-category tables, and the 10 worst queries with their `why` breakdown. `evals/reports/BASELINE.md` is the current reference; it is updated only when a change is accepted.

## Growing the set

Every real miss observed in daily use becomes a regression question in `evals/datasets/regressions/`. Personal data never goes into the repo: regression cases are rewritten with fictional names before being added.
