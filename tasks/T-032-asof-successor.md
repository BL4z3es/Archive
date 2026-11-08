---
id: T-032
title: As-of through the successor's recorded_at (ADR-0003 amendment)
milestone: M3
wave: 12
agent: db-engineer
executor: local
depends_on: [T-027]
status: todo
---
# T-032: As-of through the successor's recorded_at (ADR-0003 amendment)

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0003-bitemporal.md
- BOARD Proposed as-of rows

## Owns (may create or edit only these)
- archive/recall/service.py (as-of filter only)
- archive/graph/traverse.py (as-of filter only)
- context/decisions/ADR-0003-bitemporal.md
- context/ARCHITECTURE.md §5
- tests/integration/test_asof*.py

## Contract
`as_of` semantics: a row is held at t if recorded_at <= t, valid at t, and not superseded by a successor recorded at or before t.

## Requirements
- No schema change (Unal's decision 2026-11-08). The as-of query joins the successor's recorded_at.
- Late-arriving older functional values: as-of returns one value per functional predicate (clip by successor).

## Acceptance criteria
1. Tests for backdated supersession and late older values; seed gate passes; recall p95 at 100k with as_of stays within budget; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-032: <summary>`. Do not push or open a PR.
