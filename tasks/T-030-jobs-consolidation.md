---
id: T-030
title: Job lease token, clean job errors, consolidation off the commit lock (P-7, H-10, P-8)
milestone: M3
wave: 11
agent: pipeline-engineer
executor: local
depends_on: [T-023, T-024, T-025, T-026]
status: todo
---
# T-030: Job lease token, clean job errors, consolidation off the commit lock (P-7, H-10, P-8)

## Read first
- CLAUDE.md
- context/RULES.md
- BOARD Proposed rows P-7, P-8

## Owns (may create or edit only these)
- archive/store/jobs.py
- migrations/tenant/0003_job_lease_token.sql
- archive/worker.py
- archive/consolidate/*
- tests/integration/test_jobs*.py
- tests/integration/test_consolidate_*.py

## Contract
`jobs.claim/complete/fail` gain a lease token; callers updated.

## Requirements
- A worker whose lease expired cannot complete or fail a re-claimed job (token mismatch is a no-op).
- Job error text (H-10) stores the exception class and a message with row content removed (no psycopg DETAIL, no values); `GET /jobs/{id}` returns only that.
- Consolidation embeds summary texts outside COMMIT_LOCK and writes them inside it; commits are not blocked for the embedding time.

## Acceptance criteria
1. Race tests; consolidation idempotency tests still pass; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-030: <summary>`. Do not push or open a PR.
