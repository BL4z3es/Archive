---
id: T-004
title: Schema, migration runner, job queue
milestone: M1
wave: 1
agent: db-engineer
executor: worker
depends_on: [T-002]
status: todo
---
# T-004: Schema, migration runner, job queue

## Goal
Create the control and tenant schemas from DATA_MODEL.md, a migration runner, and the SKIP LOCKED job queue.

## Read first
- CLAUDE.md
- context/RULES.md
- context/DATA_MODEL.md
- context/decisions/ADR-0002-tenancy.md
- context/decisions/ADR-0003-bitemporal.md
- context/ARCHITECTURE.md

## Owns (may create or edit only these)
- migrations/control/*
- migrations/tenant/*
- archive/store/*
- tests/integration/invariants.py
- tests/integration/test_migrations.py
- tests/integration/test_jobs.py
- tests/unit/test_store_*.py

## Contract
`store.migrate.apply(conn, kind: Literal['control','tenant']) -> list[int]` (applied versions). `store.jobs`: `enqueue(conn, kind, payload, dedupe_key=None) -> UUID`, `claim(conn, kinds, lease_seconds) -> Job | None`, `complete(conn, job_id, result)`, `fail(conn, job_id, error, retry: bool)`. `tests/integration/invariants.py`: `async def check_invariants(conn) -> list[str]` returning violated invariant ids I1..I8.

## Requirements
- Database names always come from `<ARCHIVE_DB_PREFIX>_control` / `<prefix>_p_<hash>`; tests use the `db_prefix` fixture from T-001.
- Include the `*_folded` columns, the `schedules` table and invariant I9 from DATA_MODEL.md.
- Expand-only migrations (R17): each must be safe for the previous commit's code, because easy-deploy rollback does not undo it. Write the rule into the runner's module docstring and a test that fails on `DROP`/`RENAME` in a migration file unless it carries a `-- contract-phase:` comment naming the earlier deploy.
- SQL exactly per DATA_MODEL.md. `emb_<slug>` tables are NOT in migrations; T-007 creates them at embedder registration.
- Seed `predicates` with ~30 common predicates (functional flag set thoughtfully: `lives_in` functional, `likes` not). List them in the migration file comment.
- Migration runner records versions, refuses to run if the database has a higher version than the code knows.
- Jobs: lease expiry re-queues; `attempts` capped at 5 then `failed`; dedupe_key unique per kind.

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_migrations.py tests/integration/test_jobs.py` passes against the dev cluster.
2. Applying migrations twice is a no-op.
3. Two concurrent `claim` calls never return the same job (test with asyncio.gather).
4. `check_invariants` returns `[]` on an empty migrated tenant and detects a deliberately broken row for at least I1, I2, I3.
5. Reviewer agent verdict: ACCEPT.

## Out of scope
- TenantRouter (T-005)
- embedder tables (T-007)

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-004: <summary>`. Do not push or open a PR.
