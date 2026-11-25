# ADR-0012: AMB (Agent Memory Benchmark) as an external harness

Status: Accepted
Date: 2026-11-23

## Context

AMB (agentmemorybenchmark.ai, `vectorize-io/agent-memory-benchmark`) is a public, end-to-end benchmark for memory providers: it ingests a dataset into a provider, asks it for context per question, has an answer model reply from that context and a judge model grade the reply. Its leaderboard (hindsight, cognee, hybrid search on LoCoMo, LongMemEval and others) is the closest thing to a neutral comparison Archive can get, and it measures what Archive's own evals do not: answer accuracy, not just retrieval recall.

AMB's own dependency set is large (torch via sentence-transformers, qdrant, cognee, mem0, hindsight, google-genai). R3 forbids adding dependencies to Archive without an ADR.

## Decision

1. AMB is an **external harness**, never an Archive dependency. It is cloned and installed in its own virtual environment, with Archive installed into it (`pip install -e <Archive>[embed]`). `pyproject.toml` does not change.
2. Archive ships an adapter in `evals/amb/`: `graph.py` (no AMB import), `provider.py` (an AMB `MemoryProvider`), `run.py` (launcher that registers the provider) and `report.py` (generated reports, R9). Only `provider.py` and `run.py` import AMB.
3. The adapter builds each isolation unit's graph with the public-benchmark builder (`evals/public/common.py`), so AMB scores the same graph behind docs/RESULTS.md. In RAG mode it returns Limbo's rendered slot verbatim (exactly what the budget counted, R5, R6), with the frozen dev config (v1 by default).
4. AMB's leaderboard answers with `gemini-3.1-pro-preview` and judges with `gemini-2.5-flash-lite`. A run with any other model pair is labelled as such and is never compared to leaderboard numbers as if equal. Same-model comparisons (Archive vs AMB's own baselines, run here) are the paired evidence.
5. R8 applies: AMB questions drawn from Archive's dev split (LoCoMo conversations 1 and 2: `conv-26`, `conv-30`) are not used for reported numbers.

## Consequences

- No Windows ARM64 check is needed for AMB's packages: they are never installed with Archive.
- AMB's optional providers that are not installed are replaced by import stubs in `run.py` (selecting one fails), so a slim AMB install suffices.
- AMB code is used unmodified; anything Archive needs (temperature-0 OpenAI-compatible LLMs, the provider) is registered from the launcher.
