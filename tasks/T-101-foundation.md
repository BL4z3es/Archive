---
id: T-101
title: Foundation: contracts, reference store, budget, rendering, docs, tooling
executor: manager
depends_on: []
status: done
---
# T-101: Foundation

Contracts (`archive/contracts.py`, `errors.py`), Turkish folding, token counter, `HashingEmbedder`, `InMemoryLTM` reference store, budget from the model window, canonical node rendering, eval contracts (`evals/bench/world.py`, `evals/conditions/base.py`), LTM contract tests, pyproject, CI, and the rewritten context docs (ADR-0010).

Acceptance: `pytest` green (SQLite contract params skip until T-102), `ruff` clean.
