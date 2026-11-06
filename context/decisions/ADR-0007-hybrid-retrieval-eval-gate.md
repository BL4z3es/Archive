# ADR-0007: Hybrid retrieval with RRF; changes are eval-gated
Status: Accepted
Date: 2026-11-06

## Context
Pure vector search misses exact names, dates, and code-like tokens; pure full-text misses paraphrase and cross-lingual matches; neither knows relations. "Judge memory by live daily use" does not tell you whether a change made things better or worse.

## Decision
- Three retrievers: vector ANN, full-text (`simple` + `pg_trgm`), graph expansion from linked entities. Fused with Reciprocal Rank Fusion, then a transparent multiplicative ranker (ARCHITECTURE §5). Every result carries `why`.
- No learned reranker and no LLM at read time in M1 (latency budget, determinism). Revisit with evals.
- `evals/` is built before retrieval (T-006 before T-012). Every retrieval-affecting change ships with an eval delta report; regressions beyond tolerance block merge (R11).

## Consequences
- Slower to "just try" ranking ideas; much harder to regress silently.
- Daily-use judgment still matters: real misses observed in daily use are added to the eval set as regression cases.

## Alternatives rejected
- Vector-only: fails on names/dates, fails silently.
- LLM reranking per query: cost and latency on the orchestrator's hot path.
