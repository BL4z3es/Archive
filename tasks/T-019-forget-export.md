---
id: T-019
title: Forget (hard delete) and subgraph export
milestone: M2
wave: 8
agent: db-engineer
executor: worker
depends_on: [T-011, T-016]
status: todo
---
# T-019: Forget (hard delete) and subgraph export

## Goal
Let the user make Archive truly forget, and define the GraphBundle format for future team knowledge transfer.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/DATA_MODEL.md
- context/RULES.md

## Owns (may create or edit only these)
- archive/forget/*
- archive/graph/export.py
- context/research/graphbundle-format.md
- tests/integration/test_forget.py
- tests/integration/test_export.py

## Contract
`forget.service.forget(tenant, ForgetRequest) -> JobRef`; requires `confirmed=True` else `NotConfirmed`. `graph.export.export_subgraph(conn, entity_ids, depth) -> GraphBundle` (versioned JSON), and the facade entry point `graph.export.tenant_export(tenant, entity_ids, depth) -> GraphBundle`.

## Requirements
- Forget removes memories, facts, embeddings, working-set items, and episode content that reference the selector; episodes are redacted to `[FORGOTTEN]` rather than deleted if other memories cite them (document the rule).
- Emits `memory.forgotten` with counts and a selector hash only.
- GraphBundle includes provenance summaries but no episode text.

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_forget.py tests/integration/test_export.py` passes.
2. After forget, full-text and vector search for the forgotten text return nothing; invariants clean.
3. Reviewer agent verdict: ACCEPT.

## Out of scope
- Import of bundles (M3).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-019: <summary>`. Do not push or open a PR.
