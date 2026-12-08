# ADR-0004: Archive owns a versioned embedding model
Status: Accepted (PoC: hashing@v1 for tests, model2vec potion-multilingual-128M for runs v1-v5 (ADR-0010), EmbeddingGemma-300m from v6 (ADR-0017))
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

## Consequences
- Retrieval quality is decoupled from reasoning model churn.
- Re-embedding is a background job, not a migration.
- A deterministic `FakeEmbedder` (hash-based) is used in unit tests.

## Alternatives rejected
- Hosted embedding APIs: vendor lock-in for the one component that must be stable; data leaves the server.
- Using the reasoning model's embeddings: violates the model-agnostic principle.
