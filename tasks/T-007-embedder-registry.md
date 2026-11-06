---
id: T-007
title: Embedder protocol impls, registry, FakeEmbedder, re-embed job
milestone: M1
wave: 2
agent: retrieval-engineer
executor: worker
depends_on: [T-004]
status: todo
---
# T-007: Embedder protocol impls, registry, FakeEmbedder, re-embed job

## Goal
Give Archive its own, versioned embedding layer with a fake for tests and one real implementation behind a setting.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0004-embeddings.md
- context/DATA_MODEL.md
- context/API.md

## Owns (may create or edit only these)
- archive/embed/*
- tests/unit/test_embed_*.py
- tests/integration/test_embed_registry.py

## Contract
`embed.registry`: `async register(conn, embedder: Embedder) -> str` (creates `emb_<slug>` + `emb_<slug>_entities` with HNSW cosine index, inserts into `embedders`), `async activate(conn, embedder_id)`, `async active(conn) -> EmbedderRecord`. `embed.fake.FakeEmbedder(dim=64)`: deterministic hash-based vectors, normalized. `embed.load(settings) -> Embedder`. Re-embed job handler `embed.jobs.handle_reembed(conn, payload)`.

## Requirements
- Real implementation: write it against whichever runtime T-008 will most likely pick, behind a lazy import so the package works without it installed. Do NOT add the runtime to pyproject (T-008 does that).
- Batching: `embed_documents` in batches of 32.
- Slug derived from embedder_id, safe for SQL identifiers, collision-checked.
- Activation is atomic and refuses if the target table is missing vectors for active memories (unless `force=True`).

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_embed_*.py tests/integration/test_embed_registry.py` passes.
2. Registering two embedders creates two tables; querying with a mismatched embedder raises `EmbedderMismatch`.
3. Re-embed job backfills a table for 1,000 fake memories and is resumable after a simulated crash.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Choosing the production model (T-008).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-007: <summary>`. Do not push or open a PR.
