# ADR-0011: Limbo v2, budget-scaled seeding and backfill (post-hoc)

Status: Accepted
Date: 2026-11-15

## Context

The frozen v1 Limbo (ADR-0010, `evals/configs/frozen.json`) was evaluated on held-out test splits. It won where the budget is tight (LongMemEval 8k, LoCoMo 4k and 8k, TaskWorld at every window) and lost to hybrid search at large windows (LongMemEval 32k and 128k: -0.10 recall). At 128k it used only 26k of its budget: its candidate pool (8 kNN seeds per query plus their 2-hop neighbourhood) is fixed, while the budget grows with the window. Unal's design requirement is that the amount loaded into Limbo is set by the context window, so v1 did not meet it at large windows.

## Decision

Two switches, both 0 by default (exactly v1):

1. `LimboConfig.seed_tokens`: kNN seeds per query become `max(seed_k, budget // seed_tokens)`. Small budgets keep v1's 8 seeds; large budgets get proportionally more, so strong similarity hits enter the pool and outrank weak graph neighbours.
2. `LimboConfig.backfill_k` (default 0, which is exactly v1). When > 0, after all scored candidates the packer appends the top `backfill_k` hits of a hybrid ranking (reciprocal-rank fusion of kNN for every Limbo query and full text on the task plus focus text), excluding nodes already ranked. Backfill entries carry reason `backfill`. They are rendered with the same `prefer` set as v1, so every v1 entry, its block and its tokens are unchanged: v2 loads a superset of v1 at every budget (tested in `tests/unit/test_limbo.py`). The eval condition `limbo_v2` is the frozen v1 config plus `backfill_k=200` (the baselines' candidate pool size) and the `seed_tokens` value chosen on dev (recorded in `evals/configs/frozen.json` under `limbo_v2_config`).

### How v2 was developed (in order)

1. v1 test results observed (LongMemEval 32k+ loss).
2. Backfill alone implemented and checked on **dev**: fixed 128k (LongMemEval dev 0.720 to 0.988) but not 32k (0.736 vs hybrid 0.971), because v1's weak 1-hop neighbours of 8 seeds already fill a 20k budget.
3. The v2 test runs that had been started were stopped before any report was written; no v2 test output was seen.
4. Budget-scaled seeding added and `seed_tokens` chosen on dev only, by the same kind of pre-declared rule as v1 (sum of recall and full support at all four windows over the three dev sets).
5. Then, once: fresh TaskWorld seeds 200 to 209 (clean test) and the public test splits (post-hoc).

## Consequences

- v2 was designed after seeing v1 test results, so its numbers on LongMemEval and LoCoMo test are **post-hoc** and must be labelled as such. The only uncontaminated test for v2 is a fresh TaskWorld split (seeds 200 to 209, never generated before this ADR).
- v1 results stay in the record unchanged; v2 is reported beside them, not instead of them.
- At tight budgets v2 equals v1 whenever v1 already fills the budget.

## Alternatives rejected

| Option | Why not |
|---|---|
| Backfill only | Tried on dev first: leaves the 32k gap open (step 2 above) |
| Retune all parameters on test | Test-set tuning; invalidates every claim |
| Report only v1 | Hides a fix for a diagnosed, mechanical failure; v2 is cheap to evaluate honestly with a fresh split |
