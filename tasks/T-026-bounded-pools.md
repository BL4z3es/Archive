---
id: T-026
title: Bounded Postgres connections across tenant pools (H-4, H-12)
milestone: M3
wave: 10
agent: db-engineer
executor: local
depends_on: [T-021]
status: todo
---
# T-026: Bounded Postgres connections across tenant pools (H-4, H-12)

## Read first
- CLAUDE.md
- context/RULES.md
- docs/HARDENING.md H-4, H-12
- context/decisions/ADR-0002-tenancy.md

## Owns (may create or edit only these)
- archive/tenancy/*
- archive/core.py (pool resolution only)
- archive/worker.py (sweep only)
- tests/integration/test_tenancy*.py
- tests/integration/test_router*.py

## Contract
`Archive.for_person` and `TenantArchive` API unchanged.

## Requirements
- Idle pools close after a timeout; a global connection cap across all pools stays below max_connections with headroom.
- A TenantArchive never holds a closed pool: it resolves its pool through the router per use (or ref-counts), so LRU eviction cannot cause PoolClosed.
- Worker sweeps release each tenant's pool when done.

## Acceptance criteria
1. A test with more tenants than the cap stays within the cap and never raises PoolClosed; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-026: <summary>`. Do not push or open a PR.
