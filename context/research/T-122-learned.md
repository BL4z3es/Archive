# T-122: learned scoring for Limbo, validated across suites

Executor: worker session (code: feature cache, whole-pool re-scorer with backfill-aware features, weight search); collection, fitting and validation run by the manager on a larger machine after the worker hit the platform's 2.4 GB memory cap (the model2vec embedder alone takes ~2.27 GB there). Manager fixes before the runs: (1) the ridge fit left column 0 unregularised as if it were an intercept, which made the system singular; a ranker needs no intercept; (2) the weight search reported the *training* score as the held-out score and read v5's weights from a dict that lacks them (KeyError). Dev only (R8), model2vec, windows 4096/8192/16384/32768, top 400 candidates per load point (scored + backfill).

Metric: per load point, pack the cached candidates in the scorer's order into the real budget; score = recall + full support, averaged over tasks (max 2). Results: `evals/reports/t122/*.json`.

## Result
| Held out | v5 (hand-set weights 1.0 / 1.0 / 0.3) | Weight search (3 weights, 48 configs) | Learned re-scorer (ridge, 27 features) |
|---|---|---|---|
| TaskWorld dev | 1.969 | 1.969 (picked v5's weights) | 1.542 |
| LoCoMo dev | 1.747 | 1.747 (picked v5's weights) | 1.404 |
| LongMemEval dev | **1.701** | 1.665 | 0.050 |
| LongMemEval dev, 5-fold by question | 1.625-1.747 | equal or lower in every fold | 0.676-0.882 |

## Verdict: drop both
- **v5's hand-set weights are already optimal** for mixing similarity, graph activation and full-text score: no held-out suite or fold prefers other weights.
- **The pointwise ridge re-scorer does not rank**: trained on two suites it puts the largest weights on *worse* kNN rank and *longer* text (a TaskWorld trait) and collapses on LongMemEval; even within LongMemEval it scores about half of v5. A pairwise or listwise ranker with monotone rank features might do better, but nothing here suggests the current signals carry the missing information.
- Together with T-119 (missed evidence sits at rank 190-380 in a pool that contains it): **re-weighting existing signals cannot lift it; the similarity signal itself is too weak.** That points at the embedder (T-120).

## Reproduce
`python scripts/research/fit_scorer.py collect --suite {dev | locomo --split dev | longmemeval --split dev} --out cache/<suite>.jsonl`, then `loso` / `kfold` with `--mode rescore|params` on the caches.
