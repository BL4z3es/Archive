---
id: T-013
title: Short-term memory: working sets and Recall into them
milestone: M1
wave: 6
agent: retrieval-engineer
executor: worker
depends_on: [T-012]
status: todo
---
# T-013: Short-term memory: working sets and Recall into them

## Goal
Per-task short-term memory with token budgets, eviction, and isolation, plus `recall(task_id=...)` placement.

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/API.md
- context/DATA_MODEL.md

## Owns (may create or edit only these)
- archive/stm/*
- archive/tokens.py
- archive/recall/service.py (only the task_id hook)
- tests/unit/test_stm_*.py
- tests/integration/test_stm_*.py

## Contract
`stm.service`: `open`, `add`, `get`, `close` matching TenantArchive methods. `tokens.CharEstimateCounter` implements `TokenCounter` (ceil(len/3.5), conservative). Adds a hook in `recall.service.recall`: when `task_id` is set, call `stm.service.add_recalled(tenant, task_id, result)`.

## Requirements
- Eviction: lowest score unpinned first; pinned over budget raises `BudgetExceeded`.
- TTL expiry: expired sets behave as closed; a cleanup job kind is not required in M1 (lazy expiry on access).
- `parent_task_id` gives read access to the parent's pinned items only.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_stm_*.py tests/integration/test_stm_*.py` passes.
2. Isolation: 20 parallel tasks each adding items; no task ever sees another's items.
3. Eval `task_isolation` category: `isolation_violations == 0`.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- ContextPack (T-014)

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-013: <summary>`. Do not push or open a PR.
