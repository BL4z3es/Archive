---
id: T-110
title: Faster recall: indexes and read caches on the preload hot path
executor: manager
depends_on: [T-107]
status: done
---
# T-110: Recall latency

## Read first
`archive/limbo/limbo.py`, `archive/ltm/memory_store.py`, `archive/ltm/sqlite_store.py`, `tests/contract/test_ltm_contract.py`.

## Owns
`archive/ltm/memory_store.py`, `archive/ltm/sqlite_store.py`, `archive/limbo/limbo.py` (packing loop only), `evals/latency.py` (new), `tests/unit/test_search_indexes.py` (new), `evals/reports/*-latency-*.md`.

## Profile (LongMemEval dev, before)

| Store | Hottest section | Share of preload time | Cause |
|---|---|---|---|
| SQLite | `edges_of` (via `node_relations`, spreading, `degree`) | ~36% | 2 queries + JSON + datetime parse per edge, per call |
| SQLite | `knn` | ~16% | `node_ids(kinds)` SQL per call, a Python object per node, full sort |
| SQLite | `get_node` / `get_nodes` | ~20% | one round trip per lookup |
| Memory | `text_search` | 61% | whole corpus re-tokenised per query |
| Memory | `knn` | ~17% | ids re-sorted and all vectors re-stacked per call |
| Limbo | `_pack` | both | every candidate rendered with relations even when it cannot fit |

## Changes (results must stay identical)
1. `top_k`: O(n) `argpartition` selection, ties kept and ordered by id (ids sorted, so index order is id order).
2. `InMemoryLTM`: cached matrix and kind masks; inverted index + per-node token counts for `text_search` (same tf-idf arithmetic, same summation order); `get_vector` returns a copy.
3. `SQLiteLTM`: per-node memo for adjacency and current nodes, kind map instead of per-call SQL, `get_vector` from the cached matrix, `'{}'` attrs fast path. Caches follow this object's own writes (same single-writer assumption as the existing `_matrix`).
4. `Limbo._pack`: with `CharTokenCounter` (monotone in length) a node whose header + text already overflow the remaining budget is skipped before its relations are fetched.

## Gate (R11)
Dev runs (TaskWorld dev, LongMemEval dev, LoCoMo dev; v1 all conditions + v2 Limbo; model2vec) before and after, compared by `python -m evals.latency`: every column except `ms` identical.
