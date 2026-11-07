# Embedder selection (T-008)

| Field | Value |
|---|---|
| Task | T-008 |
| Date | 2026-11-07 |
| Decision | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` via `fastembed` (ADR-0004 amendment) |

## 1. Question

Which embedding model and runtime should Archive own (ADR-0004), judged in order by: recall@10 on the Turkish + English seed suite, cross-lingual recall, CPU latency per query, install on win-arm64 and linux-x86_64?

## 2. Candidates

| Candidate | Source | In this run | Why |
|---|---|---|---|
| `intfloat/multilingual-e5-small` (384-d) | ADR-0004 | yes | via fastembed `add_custom_model` from the model repo's `onnx/model.onnx`, `query: ` / `passage: ` prefixes as its card says |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-d) | ADR-0004 | yes | built into fastembed (quantized ONNX export `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`) |
| `BAAI/bge-m3` (1024-d) | ADR-0004 | no | not served by fastembed 0.9.1 (`TextEmbedding.list_supported_models()`, checked); the torch path is ruled out (section 4) |
| `Alibaba-NLP/gte-multilingual-base` | T-003 | no | needs `trust_remote_code` (runs repo code at load, T-003 prior-art note) |
| `Qwen/Qwen3-Embedding-0.6B` | T-003 | no | not served by fastembed; 0.6B parameters, UNVERIFIED but likely slow on the VPS CPU |
| hash `FakeEmbedder` (64-d) | T-007 | yes | reference: what the first baseline used |

## 3. Results

Machine: the manager's build container (Linux x86_64, 4 vCPU, 16 GB RAM, Python 3.12.3), NOT the VPS and NOT the laptop. Database: the local stand-in for `archivedev` (PostgreSQL 16.15, pgvector 0.6.0). Command: `scripts/bench_embedder.py --eval` (query latency over the 105 seed questions, one at a time after warm-up) and `python -m evals.run --suite seed --target library --repeat 3` (identical metrics across replays).

| Embedder | recall@5 | recall@10 | cross-lingual recall@10 | mrr | stale_rate | query embed p50 / p95 ms | eval recall p95 ms | load s (first, incl. download) | on disk |
|---|---|---|---|---|---|---|---|---|---|
| hash FakeEmbedder | 0.747 | 0.827 | 0.467 | 0.628 | 0.000 | 0.0 / 0.1 | 8.8 (`BASELINE-fake.md`, median of 5) | 0 | 0 |
| multilingual-e5-small | 0.760 | 0.867 | 0.733 | 0.576 | 0.033 | 4.9 / 10.6 (reviewer rerun: 4.5 / 8.2) | 23.8 (rerun 21.7) | 17.9 | 470 MB (fp32 ONNX) |
| **paraphrase-multilingual-MiniLM-L12-v2** | **0.840** | **0.933** | **0.867** | **0.700** | **0.000** | **3.8 / 8.9** (rerun 3.7 / 8.6) | **20.1** (rerun 19.7) | 5.2 (31 s on the very first download) | 235 MB (Qdrant's optimized ONNX export) |

Query latency is a tie within noise between the two models on this machine; the decision rests on recall@10 and cross-lingual recall@10, and e5-small additionally fails the gate's mrr and stale_rate checks against the hash baseline. On-disk sizes are the ONNX files (235,052,644 and 470,268,510 bytes).

Per category with MiniLM (`evals/reports/2026-11-07-44485b7-seed-minilm.md`): single_hop recall@10 1.0, multi_hop 0.933, temporal 0.933, knowledge_update 0.933, cross_lingual 0.867; stale_rate 0 and isolation_violations 0 everywhere.

## 4. Install

| Package | linux-x86_64 | win-arm64 | Source |
|---|---|---|---|
| `fastembed` 0.9.1 | wheel (py3-none-any) | wheel (py3-none-any) | PyPI JSON, 2026-11-07 |
| `onnxruntime` 1.31.1 | wheel | wheel | PyPI JSON |
| `tokenizers` 0.23.3 | wheel | wheel | PyPI JSON |
| `numpy`, `pillow`, `mmh3` | wheels | wheels | PyPI JSON |
| `py-rust-stemmers` 0.1.8 (fastembed dependency) | wheel | **no wheel in any release; sdist only (needs a Rust toolchain)** | PyPI JSON |
| `torch` 2.15.0 (for sentence-transformers) | wheel | **no wheel** | PyPI JSON |

So production (the VPS, linux-x86_64) installs everything; the laptop gets `fastembed` excluded by an environment marker and uses the hash embedder, which is what tests use anyway. Whether `py-rust-stemmers` builds on win-arm64 with a Rust toolchain is UNVERIFIED; Unal can try it and then run `py scripts/bench_embedder.py`.

## 5. What it means for Archive

- Cross-lingual recall (Turkish query, English memory and the reverse) is where the hash embedder failed (0.467); MiniLM nearly doubles it (0.867). That is the main reason to own a real model (ADR-0004).
- e5-small was worse than MiniLM on this suite despite its stronger TR-MTEB retrieval score in the T-003 note. Possible reasons: short single-sentence memories, the prefix convention, or the suite's size. UNVERIFIED which; worth re-running when the suite grows (regressions set).
- Recall latency stays far inside the 300 ms budget (eval p95 20 ms on this machine). The VPS CPU is shared with Nebula, RM and claude-tasks; T-021 measures there.

## 6. Recommendation

Adopt MiniLM-L12 via fastembed now (done in ADR-0004 and ADR-0001, `requirements.txt`, `.env.example`). Re-run `scripts/bench_embedder.py --eval` on the VPS (Unal) and whenever the eval set grows; revisit e5-small and a multilingual model with a larger context in M2 if real use shows long memories.
