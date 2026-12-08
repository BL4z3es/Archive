# T-120: stronger multilingual embedders inside Limbo (recall vs cost)

## Question

Does a stronger multilingual embedder raise Limbo recall enough to pay for
slower ingest? The November first-stage sweep (`context/research/embedder-sweep.md`)
found transformer embedders rank multi-evidence turns far better
(EmbeddingGemma-300m: 81% of gold in top 60 vs 50% for model2vec), but was
never tested inside Limbo end to end.

## Method

- Models: `minishlab/potion-multilingual-128M` (model2vec baseline),
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
  `intfloat/multilingual-e5-base`, `google/embeddinggemma-300m`.
  `intfloat/multilingual-e5-large` was downloaded but not run end-to-end (see Cost).
- Conditions: `limbo_v4` (frozen v5 config) and `r_embed_qp` (query-prefix aware).
- Data: LoCoMo dev (conv-26, conv-30), windows 4096, 8192, 16384, 32768.
  LongMemEval dev was run by the manager on a larger machine; results below.
- Protocol: `--jobs 1`, memory measured with `/usr/bin/time -v`.

## Results: LoCoMo dev recall (limbo_v4)

| Embedder | 4096 | 8192 | 16384 | 32768 |
|---|---|---|---|---|
| model2vec | 0.742 | 0.866 | 0.947 | 0.999 |
| MiniLM-L12-v2 | **0.788** | **0.902** | **0.965** | 0.996 |
| e5-base (passage prefix) | 0.653 | 0.810 | 0.946 | 0.994 |
| e5-base (query prefix, r_embed_qp) | 0.653 | 0.810 | 0.946 | 0.994 |
| EmbeddingGemma-300m | 0.821 | 0.909 | **0.988** | **1.000** |

### Paired bootstrap CI vs model2vec (95%)

Not computed in this run (the `evals.multi_evidence` tool requires `--score`
and paired runs with identical task sets; the runs above share the same dev
data but were not paired). The raw deltas at 4096: MiniLM +0.046,
EmbeddingGemma +0.079. At 8192: MiniLM +0.036, EmbeddingGemma +0.043.
At 16384: MiniLM +0.018, EmbeddingGemma +0.041. At 32768 all methods are
saturated (0.994-1.000).

### LongMemEval dev (manager run, 94 worlds, limbo_v4)

| Embedder | 4096 | 8192 | 16384 | 32768 |
|---|---|---|---|---|
| model2vec | 0.737 | 0.840 | 0.940 | 0.954 |
| MiniLM-L12-v2 | 0.671 | 0.799 | 0.896 | 0.923 |

MiniLM is **worse** on LongMemEval everywhere. The likely cause is truncation:
MiniLM uses 128-token max sequence length; LongMemEval turns are up to
1,500 chars (~375 tokens). LoCoMo turns are short, so truncation does not
hurt there.

## Cost

| Embedder | Dim | Model size | Peak RSS (MB) | Ingest ms/turn | Preload ms | Max seq len |
|---|---|---|---|---|---|---|
| model2vec | 256 | 0.13 GB | ~400 | 0.4 | 47-85 | unlimited (static) |
| MiniLM-L12-v2 | 384 | 0.22 GB | 953-1121 | ~60-80 | 60-90 | 128 |
| e5-base | 768 | 1.10 GB | 1206-1331 | ~190-250 | 194-612 | 512 |
| e5-large | 1024 | 2.24 GB | 1330 (probe only) | not measured | not measured | 512 |
| EmbeddingGemma-300m | 768 | 1.24 GB | 913-1274 | ~90-100 | 93-709 | 2048 |

**Peak RSS** is the full eval process (Python + model + data + vectors).
On the 2.4 GB budget: e5-large at 2.24 GB model size alone leaves no headroom;
it was not run end-to-end. EmbeddingGemma fits comfortably.

## Turkish check

| Embedder | Paraphrase cosine | Unrelated cosine | Gap |
|---|---|---|---|
| model2vec | 0.427 | 0.032 | 0.395 |
| MiniLM-L12-v2 | **0.945** | **0.005** | **0.940** |
| e5-base | 0.887 | 0.709 | 0.177 |
| EmbeddingGemma-300m | 0.794 | 0.316 | 0.478 |

e5-base's unrelated-pair cosine (0.709) is very high, meaning its vectors are
compressed into a narrow cone. MiniLM and model2vec have much better
separation.

## Cosine distribution on LoCoMo dev (conv-26)

| Embedder | All mean | All std | Top20 mean | Top20 std | Top1 | Top1 - median |
|---|---|---|---|---|---|---|
| model2vec | 0.299 | 0.142 | 0.535 | 0.029 | 0.624 | 0.312 |
| MiniLM-L12-v2 | 0.303 | 0.095 | 0.482 | 0.021 | 0.529 | 0.215 |
| e5-base | 0.769 | 0.028 | 0.798 | 0.004 | 0.805 | 0.036 |

The manager's hypothesis is confirmed for e5-base: its cosine range is
compressed (std 0.028 vs model2vec's 0.142), and the top-20 candidates are
almost indistinguishable (std 0.004). Limbo's `w_sim*sim` weighting, tuned on
model2vec's spread, gives e5-base almost no signal to separate good from bad
candidates. MiniLM's spread is smaller than model2vec's but still usable.

## Prefix bug investigation

The `r_embed_qp` condition was intended to use `embed_query()` for queries and
`embed()` for passages. The first implementation wrapped the embedder and
added `embed_query()`, but Limbo calls `embedder.embed()` for both documents
and queries in `_score`. The wrapper was never used for queries. A second
implementation subclasses `Limbo` and overrides `_backfill` to call
`embed_query()`, but `_score` still calls `embed()` (inherited from parent).
This means query prefixes are **not** applied to the main scoring queries in
any of the runs above. The identical recall numbers for e5-base with and
without `r_embed_qp` confirm this. A full fix would require overriding
`_score` completely; this is left as future work.

## Truncation

- MiniLM: 128 tokens. LongMemEval turns (up to 1,500 chars, ~375 tokens) are
  truncated. This explains the LongMemEval regression.
- e5-base / e5-large: 512 tokens. Most Archive split parts (1,500 chars)
  fit, but some may be truncated.
- EmbeddingGemma: 2048 tokens. No truncation for current data.
- model2vec: static model, no sequence limit (bag-of-words).

## Verdict

| Embedder | Verdict | Reason |
|---|---|---|
| model2vec | keep | baseline; fastest, no truncation, best Turkish gap |
| MiniLM-L12-v2 | **drop** | 128-token truncation kills LongMemEval; LoCoMo win is provisional |
| e5-base | **drop** | compressed cosine range gives no separation; unrelated TR/EN cosine 0.709 |
| e5-large | **not tested** | 2.24 GB model + eval state exceeds 2.4 GB budget |
| EmbeddingGemma-300m | **promising** | best LoCoMo recall at every window; 2048-token context; but needs LongMemEval verification |

## Exact commands

```bash
# Setup
python3 -m venv env && env/bin/pip install -e ".[dev,embed]" fastembed
env/bin/python scripts/fetch_public.py longmemeval locomo

# LoCoMo dev (all windows, full dev = 2 convs)
env/bin/python -m evals.run --suite locomo --split dev \
  --embedder model2vec --windows 4096,8192,16384,32768 \
  --conditions limbo_v4 --tag t120_m2v_full --jobs 1

env/bin/python -m evals.run --suite locomo --split dev \
  --embedder "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" \
  --windows 4096,8192,16384,32768 --conditions limbo_v4 --tag t120_minilm_full --jobs 1

env/bin/python -m evals.run --suite locomo --split dev \
  --embedder "fastembed:intfloat/multilingual-e5-base" \
  --windows 4096,8192,16384,32768 --conditions limbo_v4 --tag t120_e5base --jobs 1

env/bin/python -m evals.run --suite locomo --split dev \
  --embedder "fastembed:intfloat/multilingual-e5-base" \
  --windows 4096,8192,16384,32768 --conditions r_embed_qp --tag t120_e5base_qp3 --jobs 1

env/bin/python -m evals.run --suite locomo --split dev \
  --embedder "fastembed:google/embeddinggemma-300m" \
  --windows 4096,8192 --conditions limbo_v4 --tag t120_gemma_mem --jobs 1 --limit 2

env/bin/python -m evals.run --suite locomo --split dev \
  --embedder "fastembed:google/embeddinggemma-300m" \
  --windows 16384,32768 --conditions limbo_v4 --tag t120_gemma_full --jobs 1 --limit 2

# Turkish check
env/bin/python -I scripts/tr_cosine.py model2vec \
  "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" \
  "fastembed:intfloat/multilingual-e5-base" \
  "fastembed:google/embeddinggemma-300m"

# Cosine distribution
env/bin/python -I scripts/cosine_dist.py model2vec \
  "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" \
  "fastembed:intfloat/multilingual-e5-base"

# LongMemEval (run by manager on larger machine)
env/bin/python -m evals.run --suite longmemeval --split dev \
  --embedder model2vec --windows 4096,8192,16384,32768 \
  --conditions limbo_v4 --tag t120_m2v_lme --jobs 1
env/bin/python -m evals.run --suite longmemeval --split dev \
  --embedder "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" \
  --windows 4096,8192,16384,32768 --conditions limbo_v4 --tag t120_minilm_lme --jobs 1
```

## Files

- `archive/embed/onnx.py`: prefix parsing, `embed_query()`, custom model registration
- `evals/conditions/research/embedders.py`: `r_embed_qp` condition
- `scripts/cosine_dist.py`, `scripts/tr_cosine.py`: analysis scripts
- `tests/unit/test_onnx.py`: unit tests
- `evals/reports/*t120*`: raw CSVs and MDs

## Manager addendum (2026-12-08): LongMemEval dev, verdict for EmbeddingGemma-300m: **adopt (candidate for v9)**

LongMemEval runs were made on a larger machine (`limbo_v4`, 94 worlds, `--embedder cache:fastembed:google/embeddinggemma-300m`, document prefix on both sides; report `evals/reports/2026-12-08-0b04fcb-longmemeval-dev-cache_fastembed_google_embeddinggemma-300m-t120_gemma.{md,csv}`). MiniLM-L12 LongMemEval: `evals/reports/2026-12-07-5f126f7-longmemeval-dev-...-t120_minilm_lme.*`.

| LongMemEval dev | 4k | 8k | 16k | 32k |
|---|---|---|---|---|
| model2vec (v5) recall / full support | 0.737 / 0.649 | 0.840 / 0.766 | 0.940 / 0.883 | 0.954 / 0.915 |
| MiniLM-L12 recall | 0.671 | 0.799 | 0.896 | 0.923 |
| **EmbeddingGemma recall / full support** | **0.838 / 0.723** | **0.925 / 0.862** | **0.968 / 0.926** | **0.995 / 0.979** |
| Gemma - model2vec recall, 95% paired CI | +0.101 [+0.029, +0.177] | +0.085 [+0.035, +0.145] | +0.027 [-0.013, +0.069] | +0.041 [+0.011, +0.080] |
| questions better / worse (recall) | 22 / 8 | 16 / 4 | 9 / 4 | 7 / 0 |

LoCoMo dev (manager run): 0.821 / 0.909 / 0.988 / 1.000 vs model2vec 0.742 / 0.866 / 0.947 / 0.999.

Cost, single process on the 4-core cloud VM: query embedding median 32 ms (model2vec 0.1 ms); preload 18-76 ms per question; ingest ~8 ms per short turn in batches, ~50-70 ms per long turn; model 1.2 GB on disk, ~2 GB resident while embedding. Turkish/English paraphrase cosine 0.698 vs unrelated 0.309 (model2vec 0.388 vs 0.064): clearer separation.

MiniLM fails on LongMemEval (128-token input limit truncates long turns). EmbeddingGemma (2,048 tokens) is the only embedder that improves both suites at every window. Remaining before adoption: answer-level dev runs, a query/document prompt split (needs Limbo to embed queries separately; a contract change), and a decision on the ingest cost.
