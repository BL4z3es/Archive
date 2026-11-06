---
id: T-012
title: Hybrid recall: vector + full-text + graph, RRF, ranking, as-of
milestone: M1
wave: 5
agent: retrieval-engineer
executor: worker
depends_on: [T-011, T-006]
status: todo
---
# T-012: Hybrid recall: vector + full-text + graph, RRF, ranking, as-of

## Goal
Return the right memories, current by default, explainable, within 300 ms p95.

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/decisions/ADR-0007-hybrid-retrieval-eval-gate.md
- evals/README.md
- context/API.md

## Owns (may create or edit only these)
- archive/recall/*
- archive/graph/traverse.py
- tests/unit/test_recall_*.py
- tests/integration/test_recall_*.py
- evals/reports/*

## Contract
`recall.service.recall(tenant, RecallQuery) -> RecallResult`. `graph.traverse.neighbors(conn, entity_id, depth, as_of) -> GraphView`, plus the facade entry points `graph.traverse.entity(tenant, name_or_id) -> EntityView | None` and `graph.traverse.tenant_neighbors(tenant, entity_id, depth, as_of) -> GraphView`. Ranking parameters in `recall.params.RankParams` (defaults from ARCHITECTURE §5).

## Requirements
- Full-text and trigram retrievers query `*_folded` columns with folded query text only (R15).
- Three retrievers run concurrently; fusion and ranking exactly as ARCHITECTURE §5; `why` populated.
- Entity linking on the query uses `graph.casefold.fold` + aliases + trigram.
- As-of semantics as ARCHITECTURE §5. `include_superseded` respected.
- Access stats updated asynchronously (fire-and-forget task or job), never blocking the response.
- Wire `--target library` in the eval harness if T-006 left it stubbed (coordinate: you own only `evals/reports/*`; if harness code changes are needed, report BLOCKED with the exact diff).

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_recall_*.py tests/integration/test_recall_*.py` passes.
2. `env/bin/python -m evals.run --suite seed --target library` produces a report; it becomes the first `evals/reports/BASELINE.md`.
3. `stale_rate == 0` on the knowledge_update category; `isolation_violations == 0`.
4. p95 recall latency reported for 10k fake memories.
5. Reviewer agent verdict: ACCEPT.

## Out of scope
- Working sets (T-013)
- learned rerankers

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-012: <summary>`. Do not push or open a PR.
