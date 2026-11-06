---
id: T-005
title: TenantRouter, provisioning, per-tenant pools, Archive.for_person
milestone: M1
wave: 2
agent: db-engineer
executor: worker
depends_on: [T-004]
status: todo
---
# T-005: TenantRouter, provisioning, per-tenant pools, Archive.for_person

## Goal
Make `await archive.for_person(pid)` return a working, isolated TenantArchive backed by its own database.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0002-tenancy.md
- context/ARCHITECTURE.md
- context/DATA_MODEL.md
- archive/core.py

## Owns (may create or edit only these)
- archive/tenancy/*
- archive/migrate.py
- tests/integration/test_tenancy.py
- tests/unit/test_tenancy_*.py

## Contract
`tenancy.router.TenantRouter(settings)`: `async open()` (control db pool + control migrations), `async close()`, `db_name_for(person_id) -> str`, `async provision(person_id) -> Tenant`, `async pool(person_id) -> AsyncConnectionPool`, `async drop(person_id)`, `async upgrade_all() -> dict[str, list[int]]`. `Archive.connect` and `Archive.for_person` in core.py already call these lazily (T-002); no core.py edit is needed.

## Requirements
- Provide `archive/migrate.py`: `python -m archive.migrate --control --all-tenants [--status]`, the command easy-deploy's `before_restart` hook runs. Exit non-zero on any failure, printing which tenant failed.
- db name `<ARCHIVE_DB_PREFIX>_p_` + first 16 hex chars of sha256(person_id); control db `<prefix>_control`.
- Provisioning is race-safe: two concurrent `for_person` calls for a new person create one database.
- Creates the `self` entity on provisioning (invariant I6).
- LRU pool cache with size from settings; evicted pools closed cleanly.
- `ARCHIVE_AUTO_PROVISION=false` raises `TenantNotFound`.

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_tenancy.py` passes.
2. Isolation test: write a row via person A's pool, assert it is not visible via person B's pool.
3. Concurrency test: 10 concurrent `provision` calls for the same new person → exactly one database, no errors.
4. `upgrade_all` applies a new dummy tenant migration (created in a temp dir in the test) to every tenant.
5. Reviewer agent verdict: ACCEPT.

## Out of scope
- Any memory logic.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-005: <summary>`. Do not push or open a PR.
