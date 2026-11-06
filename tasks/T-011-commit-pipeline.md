---
id: T-011
title: Memory Commit Pipeline: resolve, reconcile, supersede, write
milestone: M1
wave: 4
agent: pipeline-engineer
executor: worker
depends_on: [T-005, T-007, T-009, T-010]
status: todo
---
# T-011: Memory Commit Pipeline: resolve, reconcile, supersede, write

## Goal
The heart of Archive: turn a VerifiedOutcome into provenance, entities, bitemporal facts, memories, and embeddings in one transaction.

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/DATA_MODEL.md
- context/decisions/ADR-0003-bitemporal.md
- context/decisions/ADR-0005-verified-commits.md
- context/RULES.md

## Owns (may create or edit only these)
- archive/commit/* (except scrubber.py)
- archive/graph/resolve.py
- archive/graph/reconcile.py
- archive/graph/casefold.py
- tests/unit/test_commit_*.py
- tests/unit/test_casefold.py
- tests/integration/test_commit_*.py

## Contract
`commit.service.commit(tenant, VerifiedOutcome) -> CommitAccepted` (enqueue); `commit.service.status(tenant, job_id) -> CommitStatus`; `commit.service.job_status(tenant, job_id) -> JobStatus` (any job kind, for `GET /jobs/{job_id}`); job handler `commit.jobs.handle_commit(conn, payload) -> CommitResult`. `graph.casefold.fold(s) -> str` is Turkish-aware and reused by recall.

## Requirements
- `graph.casefold.fold` implements RULES R15 exactly. Every write fills the `*_folded` columns (invariant I9).
- Steps exactly as ARCHITECTURE §4. Each step is a separate function with its own unit tests.
- Entity resolution thresholds are settings with defaults; record chosen defaults in the report.
- Reconciliation cases: duplicate, functional supersede, multi-valued add, conflict group. Each has an integration test that checks the DB rows and invariants via `check_invariants`.
- Semantic memory per fact; episodic memory from `summary`; procedural memory per `procedure` learning.
- Embeddings written in the same transaction with the active embedder.
- Outbox `memory.committed` and `memory.superseded`, ids only.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_commit_*.py tests/unit/test_casefold.py tests/integration/test_commit_*.py` passes.
2. Same outcome committed twice (sequentially and concurrently) → one set of rows, second returns `duplicate=True`.
3. Story test: 'lives in Ankara' then later 'moved to İstanbul' → one active fact (İstanbul), one superseded (Ankara) with correct valid_to, invariants clean.
4. Secret in a learning is redacted in every stored column.
5. Casefold test: `fold('İSTANBUL') == fold('istanbul')`, `fold('IŞIK') == fold('ışık')`.
6. Reviewer agent verdict: ACCEPT.

## Out of scope
- Recall (T-012)
- consolidation merges (T-018)

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-011: <summary>`. Do not push or open a PR.
