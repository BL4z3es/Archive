---
id: T-018
title: Nightly consolidation job and report
milestone: M2
wave: 8
agent: pipeline-engineer
executor: worker
depends_on: [T-011, T-015]
status: todo
---
# T-018: Nightly consolidation job and report

## Goal
One batched pass per tenant per night: apply signals, merge duplicate entities, summarise episodes, decay importance, write a report for the Strategy Manager.

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/DATA_MODEL.md
- context/decisions/ADR-0003-bitemporal.md

## Owns (may create or edit only these)
- archive/consolidate/*
- tests/integration/test_consolidate_*.py

## Contract
`consolidate.service.consolidate(tenant, ConsolidateRequest) -> JobRef`; job handler `consolidate.jobs.handle(conn, payload) -> ConsolidationReport`; `latest(tenant) -> ConsolidationReport | None`.

## Requirements
- Steps and order as ARCHITECTURE §8. Entity merge sets `merged_into` and re-points facts by superseding, not updating, them.
- At most one LLM call batch per run; with FakeExtractor the job is fully deterministic.
- Report stats: signals processed by kind, merges, summaries created, conflicts open, memories decayed, and stagnation indicators (re-ask rate trend over the last 7 runs).

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_consolidate_*.py` passes; invariants clean after a run.
2. Running twice on the same window is idempotent.
3. Eval suite after consolidation does not regress beyond the gate.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Changing strategy based on the report (Axiom-AGI Strategy Manager).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-018: <summary>`. Do not push or open a PR.
