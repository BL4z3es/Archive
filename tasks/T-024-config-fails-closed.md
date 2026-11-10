---
id: T-024
title: Settings fail closed outside dev and test (H-2)
milestone: M3
wave: 10
agent: ops-engineer
executor: local
depends_on: [T-021]
status: done
---
# T-024: Settings fail closed outside dev and test (H-2)

## Read first
- CLAUDE.md
- context/RULES.md
- docs/HARDENING.md H-2
- context/decisions/ADR-0009-deployment.md
- docs/RUNBOOK.md
- archive/ops.py (eval_seed, manager amendment)
- tests/unit/test_deploy_files.py (ExecStart lines, manager amendment)

## Owns (may create or edit only these)
- archive/config.py
- archive/healthcheck.py
- tests/unit/test_config*.py
- tests/unit/test_healthcheck*.py
- .env.example
- deploy/archive.service
- deploy/archive-worker.service
- deploy/easy-deploy.conf
- deploy/rm-app.toml
- docs/RUNBOOK.md

## Contract
`Settings` gains `env: Literal['dev','test','production']` (ARCHIVE_ENV, default dev).

## Requirements
- production: refuse a TCP host, port 5434, a non-empty password, any prefix but `archive`, and the `fake` embedder (clear error at startup).
- dev/test: refuse when the OS user is `archive` or `/etc/archive/archive.env` exists and ARCHIVE_ENV is not set (a production box without the env).
- Units, hooks and RM actions set ARCHIVE_ENV=production; healthcheck asserts the same and fails the deploy otherwise.

## Acceptance criteria
1. Unit tests for every refusal; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-024: <summary>`. Do not push or open a PR.
