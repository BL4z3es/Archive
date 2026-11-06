---
id: T-008
title: Select the production embedding model with evals
milestone: M1
wave: 6
agent: eval-engineer
executor: local
depends_on: [T-003, T-007, T-012]
status: todo
---
# T-008: Select the production embedding model with evals

## Goal
Pick the embedder by measurement on Turkish + English data, add its runtime to the allowlist, and set the default.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0004-embeddings.md
- evals/README.md
- context/research/prior-art.md

## Owns (may create or edit only these)
- context/research/embedder-selection.md
- context/decisions/ADR-0004-embeddings.md
- context/decisions/ADR-0001-stack.md
- pyproject.toml
- uv.lock
- .env.example
- evals/reports/*
- scripts/bench_embedder.py

## Contract
Adds exactly one embedding runtime dependency. Sets `ARCHIVE_EMBEDDER` default.

## Requirements
- Evaluate the ADR-0004 candidates (and at most two more from T-003) on the seed suite with real recall (T-012).
- Measure: recall@10 overall, cross_lingual recall@10, p95 query embed latency on CPU, install result on win-arm64 and linux-x86_64, model size on disk.
- Run on Unal's laptop is not possible from a worker: record Linux numbers and leave a one-command script `scripts/bench_embedder.py` for Unal to run on win-arm64.
- Researcher agent writes the note; eval-engineer runs numbers; manager decides; ADR-0004 status updated to state the choice.

## Acceptance criteria
1. `context/research/embedder-selection.md` with a results table and a recommendation.
2. ADR-0004 and ADR-0001 amended; `python3 installer.py --non-interactive` works with the new dependency (and Unal confirms it on win-arm64).
3. New baseline report committed as `evals/reports/BASELINE.md`.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Fine-tuning any model.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-008: <summary>`. Do not push or open a PR.
