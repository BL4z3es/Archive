# T-121: frequency-weighted static embeddings (SIF / IDF) for model2vec

Executor: worker session (embedder `archive/embed/weighted.py`, tests); the grid was run by the manager on a larger machine after the worker hit the platform's 2.4 GB memory cap. Dev only (R8), `limbo_v4` (= Archive v5), windows 4096/8192/16384/32768. Reports: `evals/reports/2026-12-08-*-t121.{md,csv}`.

Weights come from the model's own frequency-ranked vocabulary (Zipf): SIF w = a/(a+p), IDF w = log(1+V p); optional removal of a fixed common component (first PC of the Zipf-weighted vocabulary, deterministic and batch-independent). No word lists.

## Result (all-question recall)
| Embedder | LongMemEval 4k / 8k / 16k / 32k | LoCoMo 4k / 8k / 16k / 32k |
|---|---|---|
| model2vec (v5) | 0.737 / 0.840 / 0.940 / 0.954 | 0.742 / 0.866 / 0.947 / 0.999 |
| sif a=1e-4 | 0.744 / 0.866 / 0.939 / 0.967 | 0.730 / 0.870 / 0.952 / 0.999 |
| sif a=1e-4 + pc | 0.715 / 0.861 / 0.940 / 0.963 | 0.742 / 0.874 / 0.949 / 1.000 |
| sif a=1e-3 | 0.742 / 0.856 / 0.937 / 0.956 | 0.738 / 0.865 / 0.945 / 0.999 |
| sif a=1e-3 + pc | 0.744 / 0.843 / 0.939 / 0.954 | 0.750 / 0.875 / 0.959 / 1.000 |
| idf | 0.349 / 0.501 / 0.671 / 0.773 | 0.556 / 0.707 / 0.846 / 0.970 |
| idf + pc | 0.364 / 0.478 / 0.663 / 0.772 | 0.559 / 0.712 / 0.851 / 0.968 |

## Verdict: drop
SIF is level with plain model2vec within noise (-1.2 to +2.6 points, no consistent direction across suites); potion models are distilled with a Zipf-style weighting already, so re-weighting adds nothing. IDF-style weights (rare tokens dominate) are far worse. The static embedder cannot be fixed by token weighting; a stronger signal needs a stronger model (T-120).
