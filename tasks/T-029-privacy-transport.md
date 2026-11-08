---
id: T-029
title: Logs and transport privacy (H-7, H-10, H-15, H-28, H-32)
milestone: M3
wave: 11
agent: api-engineer
executor: local
depends_on: [T-023, T-024, T-025, T-026]
status: todo
---
# T-029: Logs and transport privacy (H-7, H-10, H-15, H-28, H-32)

## Read first
- CLAUDE.md
- context/RULES.md
- docs/HARDENING.md

## Owns (may create or edit only these)
- deploy/archive.service
- archive/client/*
- archive/extract/*
- archive/store/jobs.py (error text only)
- archive/worker.py (error text only)
- tests/unit/test_client*.py
- tests/unit/test_extract*.py
- tests/integration/test_jobs*.py

## Contract
No API change.

## Requirements
- API unit runs uvicorn with --no-access-log; an application log line carries method, route template and status only.
- Client refuses plain http unless the host is loopback or a .ts.net name; the httpx logger is set to WARNING by the client.
- Extractor refuses plain http unless loopback; base URL comes from settings only.
- Job error text stores the exception class and a message with row content removed (no psycopg DETAIL).

## Acceptance criteria
1. Tests for each; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-029: <summary>`. Do not push or open a PR.
