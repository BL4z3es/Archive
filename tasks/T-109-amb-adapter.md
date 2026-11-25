---
id: T-109
title: AMB adapter and test run (Agent Memory Benchmark)
executor: manager
depends_on: [T-106, T-107]
status: done
---
# T-109: Archive on AMB

## Read first
`context/decisions/ADR-0012-amb-external-harness.md`, `evals/README.md` §3.2, `evals/public/common.py`.

## Owns
`evals/amb/` (new), `tests/evals/test_amb.py` (new), `evals/reports/*-amb-*.md`, ADR-0012.

## Scope
1. AMB `MemoryProvider` backed by `MemorySystem` + SQLite, one store per isolation unit, graph from `evals/public/common.py`, Limbo slot returned verbatim in RAG mode, per-turn documents in retrieval mode.
2. Launcher registering the provider and temperature-0 OpenAI-compatible LLMs (OpenRouter, NVIDIA) without modifying AMB.
3. Generated report (R9) with accuracy CIs, paired deltas for same-model runs, abstention counts, by-category accuracy.
4. One test run on a held-out LoCoMo conversation (`conv-41`), Archive vs AMB's `bm25` under the same models, published leaderboard runs as reference.

## Done when
`tests/evals/test_amb.py` passes (provider test where `memory_bench` is installed), ruff clean, report in `evals/reports/`.
