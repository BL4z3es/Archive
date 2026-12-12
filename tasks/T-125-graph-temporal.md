---
id: T-125
title: Graph and temporal improvements for Archive v7 (dev only)
executor: manager
depends_on: [T-124]
status: in_progress
---
# T-125: Graph and temporal improvements (v7 candidate)

## Goal
Close the gap on temporal questions and make the long-term graph earn its place on the public benchmarks, without an LLM at ingest. Tune on dev only (LoCoMo conversations 1-2, LongMemEval dev split, ADR-0015); freeze as v7; run held-out once.

## Why (from the v6 held-out runs, T-124)
Same held-out questions, compared with Hindsight's published answer files (different answer and judge models, so indicative only):

| Category | Archive v6 16k | Hindsight |
|---|---|---|
| LoCoMo temporal (258) | 85.3 | 92.2 |
| LongMemEval temporal-reasoning (106) | 91.5 | 97.2 |
| LoCoMo "single-hop" = real multi-hop, cat 1 (239) | **91.2** | 86.6 |
| LoCoMo "multi-hop" = commonsense inference, cat 3 (83) | 65.1 | 71.1 |

AMB names LoCoMo categories by their integer ids; the question text shows cat 1 holds multi-evidence questions ("What type of volunteering have John and Maria both done?") and cat 3 holds speculative inference ("Would John be considered a patriotic person?"). Papers must footnote this. Choosing "temporal" as the target used held-out category totals; the dev split agrees (temporal is the weakest dev category, 23/27). All tuning stays on dev.

## Findings so far (dev, offline retrieval recall, `cache:gemma`, limbo_v4 = v6 config)

Graph ablation, recall / full support:

| Variant | LoCoMo 8k | LoCoMo 16k | LongMemEval 8k | LongMemEval 16k |
|---|---|---|---|---|
| v6 (edges + embedding expansion) | **0.957** / 0.926 | **0.992** / 0.983 | 0.926 / 0.872 | 0.966 / 0.926 |
| no edge spreading (`max_hops=0`) | 0.900 / 0.853 | 0.977 / 0.961 | **0.956 / 0.915** | **0.991 / 0.968** |
| no embedding expansion | 0.959 / 0.931 | 0.992 / 0.983 | 0.926 / 0.872 | 0.966 / 0.926 |
| neither | 0.902 / 0.857 | 0.977 / 0.961 | 0.966 / 0.915 | 0.988 / 0.957 |

- Edge spreading helps LoCoMo (short chat turns; neighbours carry context) and hurts LongMemEval (neighbours are long assistant replies that crowd the budget). Embedding expansion adds nothing measurable on either.
- LoCoMo temporal evidence is already retrieved at 8k (recall 1.000, n = 63): LoCoMo temporal errors are answer-side (date reasoning), not retrieval.
- The heuristic benchmark graph is nearly empty beyond structure: one LoCoMo dev conversation has 419 turns, 5 concept nodes and 10 `mentions` edges; the rest is `in session` and `next`.

## Work in progress (uncommitted until measured)
- `archive/dates.py`: rule-based resolution of relative and partial dates (EN + TR): "yesterday [2023-05-07]", "last Friday", "two weeks ago", "geçen hafta", "3 gün önce", "on May 3".
- `evals/public/common.py` graph features behind `features=` / `ARCHIVE_GRAPH` (none = v6 graphs exactly): `annotate` (resolved dates in turn text), `days` (day/month nodes; session `on` day, turn `refers to` day/week/month), `topics` (rare lowercase content words as concepts). Experiment knob `ARCHIVE_GRAPH_W` for per-relation edge weights.
- Next measurements: which edge type hurts LongMemEval (`in session` vs `next`), `days`, `topics`, `annotate`; then date-ordered rendering of the Limbo slot and a small dev API run for answer-side effects.

## Owns
`archive/dates.py`, graph-building code in `evals/public/common.py`, `tests/unit/test_dates.py`, this file, doc lines in `docs/RESULTS.md`.
