# T-119: where Archive v5's remaining evidence misses come from

Executor: manager (worker session taken over after two platform memory stops; script from the worker, two bugs fixed: seed reconstruction embedded the query *name* instead of its text, and the oracle bound packed relation lines that v5's `relations="auto"` adds only after nodes).
Dev only (R8). model2vec, `limbo_v4` on split graphs (= Archive v5). Script: `scripts/research/miss_anatomy.py`; reports: `evals/reports/2026-12-07-*-dd49160-{longmemeval,locomo}-dev-model2vec-limbo_v4-full.{md,csv}`.

Recall here is **micro** (gold nodes found / gold nodes), so it differs slightly from `evals.run`'s per-task mean.

## Result in one paragraph
The evidence is almost never missing from Limbo's candidate pool: ranking the *same* pool perfectly would load 97-100% of gold at every window. Misses are ranking failures, and deep ones (median rank of a missed gold node 190-380), not near-misses at the budget edge. About half the misses at 4k/8k score 0: they enter the pool only through the v2 backfill (hybrid search), which `_pack` appends after every graph-scored candidate. Rendering overhead (headers, relation lines) and split parts barely matter.

## LongMemEval dev (192 gold nodes)

| Window | Recall | Oracle (same pool, perfect order) | Zero overhead | Misses: not in pool / in pool | of which backfill-only (score 0) | Median rank of missed |
|---|---|---|---|---|---|---|
| 4096 | 0.693 | 0.974 | 0.703 | 5 / 54 | 31 | 192 |
| 8192 | 0.807 | 0.974 | 0.807 | 5 / 32 | 19 | 310 |
| 16384 | 0.911 | 0.984 | 0.911 | 3 / 14 | 4 | 258 |
| 32768 | 0.938 | 1.000 | 0.943 | 0 / 12 | 2 | 378 |

At 16k, 8 of 17 misses are temporal-reasoning questions, 5 multi-session. Misses are mostly user turns; split parts account for 2-3.

## LoCoMo dev (309 gold nodes)

| Window | Recall | Oracle | Zero overhead | Misses: not in pool / in pool | of which backfill-only | Median rank |
|---|---|---|---|---|---|---|
| 4096 | 0.676 | 0.990 | 0.718 | 3 / 97 | 49 | 166 |
| 8192 | 0.835 | 0.997 | 0.854 | 1 / 50 | 24 | 221 |
| 16384 | 0.939 | 1.000 | 0.964 | 0 / 19 | 4 | 285 |
| 32768 | 0.997 | 1.000 | 1.000 | 0 / 1 | 0 | 383 |

Category 1 (multi-hop) is 10 of the 19 misses at 16k.

## What it means
- **Ranking is the lever, not recall of the pool, not packing.** Methods that add candidates (graph walks, query expansion, more seeds) attack the wrong 1-3%.
- **The two-list design is the concrete flaw**: graph-scored candidates first, backfill after, so a backfill node with cosine 0.4 to the question queues behind any activated node. A naive one-list fix (`r_unified`: backfill scored by w_sim*sim + w_text*txt, one sort) moved LongMemEval 8k +5.3 points but 4k -4.2: the two score scales are not comparable. A calibrated (learned) score over the whole pool is the right tool (T-122).
- **Better similarity helps ranking directly**: consistent with T-120's MiniLM gain at 4k/8k.

## Reproduce
`HF_HUB_OFFLINE=1 env/bin/python scripts/research/miss_anatomy.py --suite longmemeval --split dev --windows 4096,8192,16384,32768 --tag full` (same with `--suite locomo`).
