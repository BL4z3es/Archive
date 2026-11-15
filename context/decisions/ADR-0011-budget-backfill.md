# ADR-0011: Limbo v2, budget backfill (post-hoc)

Status: Accepted
Date: 2026-11-15

## Context

The frozen v1 Limbo (ADR-0010, `evals/configs/frozen.json`) was evaluated on held-out test splits. It won where the budget is tight (LongMemEval 8k, LoCoMo 4k and 8k, TaskWorld at every window) and lost to hybrid search at large windows (LongMemEval 32k and 128k: -0.10 recall). At 128k it used only 26k of its budget: its candidate pool (8 kNN seeds per query plus their 2-hop neighbourhood) is fixed, while the budget grows with the window. Unal's design requirement is that the amount loaded into Limbo is set by the context window, so v1 did not meet it at large windows.

## Decision

Add `LimboConfig.backfill_k` (default 0, which is exactly v1). When > 0, after all scored candidates the packer appends the top `backfill_k` hits of a hybrid ranking (reciprocal-rank fusion of kNN for every Limbo query and full text on the task plus focus text), excluding nodes already ranked. Backfill entries carry reason `backfill`. They are rendered with the same `prefer` set as v1, so every v1 entry, its block and its tokens are unchanged: v2 loads a superset of v1 at every budget (tested in `tests/unit/test_limbo.py`). The eval condition `limbo_v2` is the frozen v1 config plus `backfill_k=200` (the baselines' candidate pool size); no other parameter was retuned.

## Consequences

- v2 was designed after seeing v1 test results, so its numbers on LongMemEval and LoCoMo test are **post-hoc** and must be labelled as such. The only uncontaminated test for v2 is a fresh TaskWorld split (seeds 200 to 209, never generated before this ADR).
- v1 results stay in the record unchanged; v2 is reported beside them, not instead of them.
- At tight budgets v2 equals v1 whenever v1 already fills the budget.

## Alternatives rejected

| Option | Why not |
|---|---|
| Scale `seed_k` with the budget | Changes spreading activation at every window, so it would also change the results where v1 already wins; harder to attribute |
| Retune all parameters on test | Test-set tuning; invalidates every claim |
| Report only v1 | Hides a fix for a diagnosed, mechanical failure; v2 is cheap to evaluate honestly with a fresh split |
