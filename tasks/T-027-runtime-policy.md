---
id: T-027
title: Runtime policy store and the approved contract rules
milestone: M3
wave: 11
agent: api-engineer
executor: local
depends_on: [T-023, T-024, T-025, T-026]
status: todo
---
# T-027: Runtime policy store and the approved contract rules

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/DATA_MODEL.md
- BOARD approvals 2026-11-08 (Unal's decisions)

## Owns (may create or edit only these)
- archive/policy/*
- migrations/control/0002_policy.sql
- archive/api/app.py
- archive/errors.py (JobNotFound)
- archive/commit/service.py (import change)
- archive/ops.py
- deploy/rm-app.toml
- context/API.md
- context/DATA_MODEL.md
- context/decisions/ADR-0011-runtime-policy.md
- tests/**/test_policy*.py
- tests/integration/test_api_*.py

## Contract
`archive.policy.get(key)` reads a control-db table with a short cache; `archive.ops policy get|set|list|history`; admin HTTP routes; every change audited.

## Requirements
- Policy keys with defaults: input size limits (episode content, recall text and word count, token_budget, ttl), forget rules (min chars, whole words, stopword list TR+EN, max memories per text_match), id rules (task id forbidden chars and names), reads_provision (false), backup destinations (T-034).
- Changes take effect within the cache TTL without a restart; a history table records who/when/old/new; a `policy.changed` outbox event (ids and keys only).
- Over-limit inputs answer 422 validation_failed, never 500. Entity lookup by name moves to `GET /entities?name=`; `/entities/{id}` takes ids. Unknown person on a read answers 404 tenant_not_found. JobNotFound moves into errors.py and API.md.
- ADR-0011 records the decision (Unal approved 2026-11-08).

## Acceptance criteria
1. Tests for each rule at default and after a live change; full suite and contract tests pass; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-027: <summary>`. Do not push or open a PR.
