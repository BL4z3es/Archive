---
id: T-111
title: Multi-evidence recall without extra models (research umbrella)
executor: manager
depends_on: [T-109, T-110]
status: in_progress
---
# T-111: Multi-evidence recall without extra models

## Why
AMB LoCoMo conv-41 (T-109): Archive answers 14 of 31 multi-evidence questions. All 17 failures had gold evidence missing from the context, none had it present and still failed. On the LoCoMo dev conversations, model2vec ranks the median multi-evidence turn at 60 of ~400 (50% in the top 60, about what an 8k budget holds). A stronger embedder (79%) and a reranker (86%) fix much of it but add a remote model, ~0.7 s per preload and an ADR. This task asks how far Archive gets with **no extra model**: the run's own embedder, lexical search, the graph, and packing.

## Split
| Task | Area | Owns |
|---|---|---|
| T-111 (manager) | foundation, literature synthesis, combined condition, final report | `evals/metrics.py` (`n_gold`), `evals/multi_evidence.py`, `evals/conditions/research/__init__.py`, `tests/evals/test_multi_evidence.py`, `context/research/multi-evidence.md`, this file |
| [T-112](T-112-research-query.md) | query side: expansion, feedback, decomposition, fusion | `evals/conditions/research/query.py` |
| [T-113](T-113-research-graph.md) | graph and structure: PPR, hubs, sessions, windows | `evals/conditions/research/graph.py` |
| [T-114](T-114-research-packing.md) | selection and packing: rendering cost, diversity, coverage, knapsack | `evals/conditions/research/packing.py` |

## Protocol (all research tasks)
- Dev only (R8): TaskWorld `--suite dev`, `--suite longmemeval --split dev`, `--suite locomo --split dev`. Never a test split, never AMB conv-41.
- `--embedder model2vec --windows 4096,8192 --store memory`, `HF_HUB_OFFLINE=1` once cached.
- Baselines in every run: `limbo` (frozen v1) and `limbo_v2`.
- Score: `python -m evals.multi_evidence --score`; the target is multi-evidence recall + full support at no loss on all tasks.
- Grids fixed before the first run, at most 3 values per parameter; record every value tried (no silent tuning).
- Winners are combined by the manager on dev, then frozen; the held-out runs are a later task.
