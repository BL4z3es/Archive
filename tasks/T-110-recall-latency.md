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

## Changes (no change to what is loaded, up to float rounding)
1. `top_k`: O(n) `argpartition` selection, ties kept and ordered by id (ids sorted, so index order is id order).
2. `InMemoryLTM`: cached matrix and kind masks; inverted index + per-node token counts for `text_search` (same tf-idf arithmetic, same summation order); `get_vector` returns a copy.
3. `SQLiteLTM`: per-node memo for adjacency and current nodes, kind map instead of per-call SQL, `get_vector` from the cached matrix, `'{}'` attrs fast path. Caches follow this object's own writes (same single-writer assumption as the existing `_matrix`).
4. `Limbo._pack`: with `CharTokenCounter` (monotone in length) a node whose header + text already overflow the remaining budget is skipped before its relations are fetched.

## Gate (R11)
Dev runs (TaskWorld dev, LongMemEval dev, LoCoMo dev; v1 all conditions + v2 Limbo; model2vec) before and after, compared row by row by `python -m evals.latency` (every column except `ms`).

## Result of the gate: not bit-identical, and why
17 of 54,272 load rows differ, all at one load point (TaskWorld dev seed 0, task018, step s2) in Limbo conditions; no recall or full-support value changes. Cause, confirmed by reproducing the old output exactly with the new code patched to score the filtered sub-matrix: the old `knn` re-stacked only the rows passing the kind/exclude filter and multiplied that sub-matrix, the new one multiplies the full cached matrix. float32 BLAS matrix-vector products do not round identically across matrix shapes, so a near-tie (4e-9, below one float32 ulp) flipped, which changed one of Limbo's top-6 expansion nodes. Kept as is: the new behaviour is the more deterministic one (a node's score no longer depends on which other nodes were filtered out; `test_knn_score_does_not_depend_on_filters`), and matching the old rounding would need a sub-matrix copy per call. The first fingerprint check (5 LongMemEval worlds, hashing) was byte-identical only because it hit no such tie; the T-110 commit message's "byte-identical" claim is corrected here.

## Gate process errors, found and fixed
| Error | Effect | Fix |
|---|---|---|
| v1 and v2 runs both name their condition `limbo` | merged CSVs compared v1 rows with v2 rows (spurious recall "changes" up to +0.15) | rows keyed by run file as well |
| a check script imported the editable-installed new code instead of the old worktree | "old" looked identical to new | old code run with `PYTHONPATH=<old worktree>`; verified it reproduces the gate's old output |

## Speed (idle 4-core VM, model2vec, LongMemEval dev first 20 questions, windows 8k and 32k, 40 preloads per row)
Script: Limbo.preload timed per question; loaded ids and rendered Limbo text hashed. Old = `2aa495b`, new = T-110. Every row's hash is identical old vs new.

| Store | Config | Per-question haystacks (~1.1k nodes) old -> new | One merged store (22,748 nodes, 41,349 edges) old -> new |
|---|---|---|---|
| memory | v1 | 59.4 -> 10.2 ms (5.8x) | 985.9 -> 105.7 ms (9.3x) |
| memory | v2 | 86.8 -> 28.0 ms (3.1x) | 1643.7 -> 210.2 ms (7.8x) |
| sqlite | v1 | 38.0 -> 11.8 ms (3.2x) | 435.6 -> 62.1 ms (7.0x) |
| sqlite | v2 | 97.4 -> 29.7 ms (3.3x) | 666.1 -> 150.3 ms (4.4x) |

The gain grows with store size: the removed costs (re-tokenising the corpus, re-stacking vectors, one SQL round trip per edge and node) were linear in the store per call.
