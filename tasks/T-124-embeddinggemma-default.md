---
id: T-124
title: Embedder comparison and Archive v6 (EmbeddingGemma default, optional two-stage rerank)
executor: manager
depends_on: [T-120]
status: review
---
# T-124: Embedder comparison and Archive v6

## Goal
Compare retrieval-oriented embedders inside Limbo v5 on the dev splits (EmbeddingGemma, Snowflake arctic-embed v2.0, IBM Granite multilingual, static retrieval models), including a cheap-writer / strong-reranker design, and ship the winner as the default.

## Decision (Unal, 2026-12-08)
"Standalone Gemma. Not the dual ones, but create an extra flag so there is support for that as well, just no dual step by default." Recorded in ADR-0017.

## Owns
`archive/embed/gemma.py`, `archive/embed/__init__.py`, `archive/limbo/limbo.py` (query mode, rerank), `archive/context/tools.py` (query mode), `archive/core.py`, `evals/run.py` (`--rerank`), `evals/embed_cache.py` (`embed_query`), `evals/amb/provider.py` (v6, `ARCHIVE_AMB_RERANK`), `pyproject.toml`, `context/decisions/ADR-0017-embeddinggemma.md`, doc lines in `context/` and `CLAUDE.md`, `tests/unit/test_query_rerank.py`, `tests/unit/test_gemma.py`, two test call sites in `tests/integration/test_core.py`.

## Results
ADR-0017, table. Research scratch (Granite/arctic registrations, static-model loader, research conditions) was run uncommitted on Unal's instruction ("Test all, do not commit"); only the numbers are recorded. arctic-embed-l-v2.0 and the score-blend variants were cancelled once Unal chose standalone Gemma.
