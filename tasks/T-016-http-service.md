---
id: T-016
title: HTTP service, worker loop, outbox dispatcher, auth
milestone: M1
wave: 7
agent: api-engineer
executor: worker
depends_on: [T-011, T-012, T-013]
status: todo
---
# T-016: HTTP service, worker loop, outbox dispatcher, auth

## Goal
Expose the library over HTTP exactly as API.md §2 so the Axiom-AGI orchestrator can use Archive from another process.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/decisions/ADR-0008-interface.md
- context/decisions/ADR-0006-audit-separation.md

## Owns (may create or edit only these)
- archive/api/*
- archive/worker.py
- tests/contract/*
- tests/integration/test_api_*.py

## Contract
`archive.api.app:create_app(settings) -> FastAPI`. `python -m archive.worker` runs job workers. Outbox dispatcher delivers to an `EventSink`; default sink logs JSON lines.

## Requirements
- Bind only to `ARCHIVE_HOST` (default 127.0.0.1). `/v1/health` needs no auth and returns no person ids or content.
- `archive.worker` also runs the nightly scheduler: claims due `schedules` rows per tenant (SKIP LOCKED), enqueues a `consolidate` job, sets `next_run_at` from `ARCHIVE_CONSOLIDATE_AT` + `ARCHIVE_TIMEZONE`. Until T-018 lands, the `consolidate` handler is a logged no-op.
- Routes for every endpoint in API.md §2; endpoints whose library method is not implemented yet return 501 with the task id.
- Bearer auth against `ARCHIVE_SERVICE_TOKENS` (comma-separated), constant-time compare.
- Contract test suite in `tests/contract/` runs each case against library and HTTP.
- Graceful shutdown: in-flight jobs finish or release their lease.

## Acceptance criteria
1. `env/bin/python -m pytest tests/contract tests/integration/test_api_*.py` passes.
2. `env/bin/python -m uvicorn archive.api.app:create_app --factory` starts; `curl /v1/health` returns ok.
3. Kill-the-worker test: job resumes after lease expiry, committed once.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Client SDK (T-017)
- per-caller scopes

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-016: <summary>`. Do not push or open a PR.
