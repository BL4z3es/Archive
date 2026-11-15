---
id: T-015
title: Implicit feedback signal log
milestone: M2
wave: 6
agent: pipeline-engineer
executor: worker
depends_on: [T-005]
status: todo
---
# T-015: Implicit feedback signal log

## Goal
Log corrections, overrides, re-asks, ignored scheduled tasks for free, for nightly processing.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/DATA_MODEL.md
- context/ARCHITECTURE.md

## Owns (may create or edit only these)
- archive/signals/*
- tests/integration/test_signals.py

## Contract
`signals.service.signal(tenant, FeedbackSignalIn) -> SignalRef`; `signals.service.unprocessed(conn, limit) -> list[Signal]`; `signals.service.mark_processed(conn, ids)`.

## Requirements
- Append-only.
- Validate memory_ids exist (ignore unknown with a warning in the result, do not fail).

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_signals.py` passes, including isolation.
2. Reviewer agent verdict: ACCEPT.

## Out of scope
- Acting on signals (T-018).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-015: <summary>`. Do not push or open a PR.
