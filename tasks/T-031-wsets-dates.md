---
id: T-031
title: Working-set parent pins and relative dates (P-6, P-9)
milestone: M3
wave: 11
agent: retrieval-engineer
executor: local
depends_on: [T-023, T-024, T-025, T-026]
status: todo
---
# T-031: Working-set parent pins and relative dates (P-6, P-9)

## Read first
- CLAUDE.md
- context/RULES.md
- BOARD Proposed rows P-6, P-9

## Owns (may create or edit only these)
- archive/stm/*
- archive/extract/*
- tests/integration/test_stm*.py
- tests/unit/test_extract*.py

## Contract
No API change.

## Requirements
- A child working set does not show pinned items of a closed or expired parent.
- Extractor resolves relative dates (yesterday, last week, dün, geçen hafta, yarın) against the outcome's occurred_at, in ARCHIVE_TIMEZONE.

## Acceptance criteria
1. Tests for each; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-031: <summary>`. Do not push or open a PR.
