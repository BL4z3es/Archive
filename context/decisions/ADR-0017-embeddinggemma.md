# ADR-0017: Archive v6, EmbeddingGemma as the default embedder, optional two-stage rerank

Status: Accepted (Unal, 2026-12-08). Locked for the held-out AMB runs (Unal, 2026-12-08: "Lock in gemma, no need to switch later")
Date: 2026-12-08

## Context

T-119 showed that most retrieval misses are ranking failures inside Limbo's candidate pool, and T-121/T-122 showed that re-weighting the existing signals cannot fix them: the embedder is the lever. T-120 and T-124 compared embedders inside Limbo v5 on the dev splits (recall at 4k / 8k / 16k / 32k windows):

| embedder (Limbo v5 otherwise unchanged) | LongMemEval dev, 94 | LongMemEval dev, first 30 | LoCoMo dev, 231 q |
|---|---|---|---|
| model2vec potion-multilingual-128M (v5) | 0.737 / 0.840 / 0.940 / 0.954 | 0.543 / 0.719 / 0.903 / 0.919 | 0.742 / 0.866 / 0.947 / 0.999 |
| EmbeddingGemma-300m, query prompt (v6) | 0.840 / 0.926 / 0.966 / 0.989 | - | 0.869 / 0.957 / 0.992 / 0.999 |
| model2vec writes, Gemma reranks the pool (two-stage) | 0.883 / 0.956 / 0.981 / 0.992 | - | 0.843 / 0.925 / 0.980 / 0.999 |
| granite-embedding-107m-multilingual | - | 0.747 / 0.814 / 0.872 / 0.889 | 0.796 / 0.938 / 0.983 / 1.000 |
| granite-embedding-278m-multilingual | - | 0.689 / 0.749 / 0.836 / 0.883 | 0.823 / 0.943 / 0.982 / 1.000 |
| snowflake-arctic-embed-m-v2.0, query prefix | - | running | 0.779 / 0.898 / 0.975 / 1.000 |
| static retrieval models (potion-retrieval-32M, static-retrieval-mrl-en, static-similarity-mrl-multilingual) | 0.77 / 0.87 / 0.92 / 0.95 at best | - | 0.73 / 0.88 / 0.96 / 1.00 at best |

The two-stage rows use Gemma's query prompt for the reranker's queries too; T-124's first two-stage runs embedded queries as documents and scored lower (LoCoMo 0.765 / 0.888 / 0.979 / 1.000, LongMemEval 0.868 / 0.941 / 0.982 / 0.995). Two-stage is best on LongMemEval (+4.3 / +3.0 points over standalone Gemma at 4k / 8k), standalone Gemma is best on LoCoMo (+2.6 / +3.2); Unal chose standalone Gemma as the default and two-stage as an opt-in flag. EmbeddingGemma with its model-card query prompt is the best single embedder on both suites. The Granite models are strong on short LoCoMo conversations but fall behind model2vec at 16k and 32k on long LongMemEval histories, so they are not usable as a cheap "writer". The English static retrieval models also break Turkish (R10). Turkish/English paraphrase separation (T-120): Gemma 0.698 vs 0.309 unrelated, model2vec 0.388 vs 0.064.

## Decision

1. **Default embedder: EmbeddingGemma-300m** (`get_embedder("gemma")`, `archive.embed.DEFAULT_EMBEDDER`, `MemorySystem.open` default). It runs through ONNX Runtime directly (`archive/embed/gemma.py`), from the pinned ONNX export `onnx-community/embeddinggemma-300m-ONNX@5090578`. Memories are embedded with the document prompt (`title: none | text: `). Its vectors match fastembed's to float noise (cosine 1.0000 on Turkish, English and long texts), but fastembed itself is not used: its dependency `py-rust-stemmers` has no win-arm64 wheel.
2. **Query mode.** Text Archive searches with (task, steps, `ltm_search` queries) goes through `archive.embed.embed_queries`, which calls the embedder's `embed_query` when it has one (Gemma: `task: search result | query: `). Embedders without it (hashing, model2vec) behave exactly as before. The `Embedder` protocol is unchanged: `embed_query` is optional and discovered at runtime.
3. **Two-stage rerank, off by default.** `MemorySystem.open(..., embedder="model2vec", rerank="gemma")`, `Limbo(..., reranker=...)`, `python -m evals.run --rerank <name>`, `ARCHIVE_AMB_RERANK=<name>`. The store keeps the cheap embedder's vectors. At each load, Limbo's whole pool (every scored candidate plus the first backfill batch) is re-ordered by the reranker's weighted cosine to the queries, all of the pool is packable (no `min_score` cut), and backfill fills what is left as before. Reranker vectors are computed on first use and kept for the process (a persistent sidecar is not part of v6).
4. **AMB:** `ARCHIVE_AMB_CONFIG=v6` (now the default) = v5 config and split graphs with Gemma. v1 to v5 keep model2vec as their default embedder, so earlier runs reproduce.
5. **Dependencies (R3):** extra `embed` gains `onnxruntime`, `tokenizers`, `huggingface_hub`. Checked 2026-12-08 with `pip download --only-binary=:all: --platform win_arm64`: every package has a win-arm64 wheel for Python 3.12 and 3.13. On Python 3.11, `pyyaml` (pulled in by `huggingface_hub`, already required by `model2vec`) has no win-arm64 wheel and installs from source; this is not new with v6.

## Consequences

- Cost: a 1.2 GB model download on first use; on the 4-core dev container a query embeds in about 30 ms (model2vec 0.1 ms) and ingest costs about 8 ms per short turn and 50 to 70 ms per long turn. Limbo's scoring weights were tuned with model2vec and are unchanged; v6 adds no new rule or parameter.
- Stores record `embedder_id = embeddinggemma-300m@5090578:768`; a store written by model2vec cannot be opened with Gemma (`EmbedderMismatch`, R7). Moving an existing store means re-embedding.
- `hashing` stays the deterministic no-download embedder for tests and the demo.
- Held-out AMB runs embed once: `ARCHIVE_AMB_EMBED_CACHE` (a vector cache shared by every window's run) filled ahead by `python -m evals.amb.warm`. Limbo embeds a load's query texts once (scoring and backfill share them); results are unchanged.
- Eval reports (R11): `evals/reports/2026-12-08-*-v6.*` (Gemma) and `*-v6rr.*` (two-stage) against the v5 baseline reports on the same dev splits. Held-out runs only after v6 is locked.
