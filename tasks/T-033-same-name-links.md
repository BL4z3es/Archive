---
id: T-033
title: Link entities with identical names, keep their records separate
milestone: M3
wave: 12
agent: pipeline-engineer
executor: local
depends_on: [T-027]
status: todo
---
# T-033: Link entities with identical names, keep their records separate

## Read first
- CLAUDE.md
- context/RULES.md
- BOARD approvals 2026-11-08 (Unal: link identical names, memories stay separate)

## Owns (may create or edit only these)
- archive/graph/resolve.py
- archive/graph/traverse.py
- archive/commit/pipeline.py (resolution call only)
- migrations/tenant/0004_same_name.sql
- tests/integration/test_resolve*.py
- tests/integration/test_graph*.py
- context/DATA_MODEL.md

## Contract
Entities with the same folded name but different kinds stay separate records joined by a `same_name` link.

## Requirements
- On resolution, an exact folded-name match of another kind creates (or reuses) a link, not a merge.
- Graph traversal and entity views show linked entities; recall's graph retriever may use them as seeds; forget-by-entity does not follow links (text_match covers names).
- Backfill for existing tenants in the migration.

## Acceptance criteria
1. Teknofest org and event are linked and both reachable in one hop; invariants clean; seed gate passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-033: <summary>`. Do not push or open a PR.
