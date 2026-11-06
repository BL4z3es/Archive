---
id: T-014
title: Re-hydration ContextPack builder
milestone: M2
wave: 7
agent: retrieval-engineer
executor: worker
depends_on: [T-013]
status: todo
---
# T-014: Re-hydration ContextPack builder

## Goal
Build the deterministic, token-budgeted prompt section the Model Router injects on every model handoff.

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/API.md

## Owns (may create or edit only these)
- archive/rehydrate/*
- tests/unit/test_rehydrate_*.py
- tests/integration/test_rehydrate_*.py

## Contract
`rehydrate.service.rehydrate(tenant, RehydrateRequest, counter: TokenCounter | None) -> ContextPack`.

## Requirements
- Sections and order exactly as ARCHITECTURE §7; budget split with documented priorities (pinned never dropped; facts before recent before procedures before open).
- Text format: markdown headers per section; JSON format: same content as objects. Both deterministic.
- p95 under 400 ms.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_rehydrate_*.py tests/integration/test_rehydrate_*.py` passes.
2. Determinism test: 5 calls → byte-identical `content`.
3. Budget test: `tokens <= token_budget` for budgets 256, 1k, 4k, 16k.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Model-specific tokenizers (injected by the router later).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-014: <summary>`. Do not push or open a PR.
