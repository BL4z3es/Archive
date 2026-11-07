# ADR-0004: Archive owns a versioned embedding model
Status: Accepted (model chosen in T-008, amendment 2026-11-07)
Date: 2026-11-06

## Context
Axiom-AGI is model-agnostic: the reasoning model changes per task. Retrieval must not change when it does. Memory content is Turkish and English, often mixed in one sentence.

## Decision
- Archive runs its own embedding model locally (CPU is acceptable at this scale) behind the `Embedder` protocol.
- `embedder_id = <model_name>@<revision>:<dim>`; every vector table is bound to exactly one embedder; mixing is an error (`EmbedderMismatch`).
- Switching embedders: register new embedder → create `emb_<slug>` → backfill via `reembed` jobs → evaluate (R11) → atomic swap of `active` → drop old table later.
- Model choice is made by T-008 using the eval harness on a Turkish + English set, with these UNVERIFIED candidates to test:
  - `intfloat/multilingual-e5-small` (384-d)
  - `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-d)
  - `BAAI/bge-m3` (1024-d, heavier)
- Selection criteria, in order: recall@10 on the TR/EN eval set; cross-lingual recall (query in one language, memory in the other); CPU latency per query on the dev laptop; install on win-arm64 and linux-x86_64.

## Amendment 2026-11-07 (T-008): the choice

| Item | Decision |
|---|---|
| Runtime | `fastembed` (ONNX Runtime, CPU). `sentence-transformers` rejected: it needs `torch`, which has no win-arm64 wheel on PyPI (checked 2026-11-07) and is far heavier |
| Model | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, as fastembed serves it: the quantized ONNX export `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q` |
| `embedder_id` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384` (the revision is that ONNX repo's commit) |
| Setting | `ARCHIVE_EMBEDDER=fastembed:<embedder_id>` in production (`.env.example` production block); `fake` stays the default for tests, workers and the laptop |
| Cache | `$HF_HOME/fastembed` (`/srv/archive/data/models/fastembed` on the server: `HF_HOME` is set in both units and in the env file's production block, so deploy hooks and ops commands share it), never the private temp dir |
| Evidence | `context/research/embedder-selection.md`, `evals/reports/2026-11-07-44485b7-seed-minilm.md` |

Why: on the seed suite it beat multilingual-e5-small on the first two criteria, which decide (recall@10 0.933 vs 0.867; cross-lingual recall@10 0.867 vs 0.733; e5-small also failed the gate's mrr and stale_rate checks: mrr 0.576, stale_rate 0.033). Query latency on the build machine's CPU is a tie within noise (p95 8.6 to 8.9 ms vs 8.2 to 10.6 ms across runs); size on disk 235 vs 470 MB. MiniLM runs as Qdrant's optimized ONNX export, e5-small as its own fp32 ONNX: the comparison is of what each runtime path actually serves. `BAAI/bge-m3` was not evaluated: fastembed does not serve it, and the torch path is ruled out above.

Accepted eval regression (R11): recall p95 on the seed suite rises from 8.8 ms (hash embedder) to 20.1 ms, beyond the gate's +25%. Accepted because it is the cost of a real model, every quality metric improves (recall@10 0.827 to 0.933, mrr 0.628 to 0.700, stale_rate and isolation_violations stay 0), and 20 ms is 7% of the 300 ms recall budget. The new `evals/reports/BASELINE.md` is the MiniLM run; the hash-embedder run is kept as `BASELINE-fake.md` for comparisons made with `ARCHIVE_EMBEDDER=fake`.

Known gaps:
- Revision pinning: fastembed on its own fetches the source repo's current head. `FastEmbedEmbedder` therefore downloads exactly the `embedder_id`'s revision with `huggingface_hub.snapshot_download(revision=...)` (weights and tokenizer files only) and hands it to fastembed as `specific_model_path`; an unknown revision is refused. `fastembed` is bounded `<0.10` so its built-in source mapping cannot move under us.
- Windows ARM64: fastembed's dependency `py-rust-stemmers` has no win-arm64 wheel (sdist only, needs a Rust toolchain); `requirements.txt` skips fastembed on ARM64 and the laptop uses `fake`. Unal can try `scripts/bench_embedder.py` there after installing Rust (UNVERIFIED).
- The seed suite has 105 questions; numbers this close are directional, not conclusive.

## Consequences
- Retrieval quality is decoupled from reasoning model churn.
- Re-embedding is a background job, not a migration.
- A deterministic `FakeEmbedder` (hash-based) is used in unit tests.

## Alternatives rejected
- Hosted embedding APIs: vendor lock-in for the one component that must be stable; data leaves the server.
- Using the reasoning model's embeddings: violates the model-agnostic principle.
