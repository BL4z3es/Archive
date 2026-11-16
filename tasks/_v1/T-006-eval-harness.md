---
id: T-006
title: Eval harness, seed dataset, report writer
milestone: M1
wave: 1
agent: eval-engineer
executor: worker
depends_on: [T-002]
status: todo
---
# T-006: Eval harness, seed dataset, report writer

## Goal
Build the measuring stick before the thing it measures: a harness that replays a timeline into a TenantArchive and scores recall.

## Read first
- CLAUDE.md
- context/RULES.md
- evals/README.md
- context/API.md
- context/decisions/ADR-0007-hybrid-retrieval-eval-gate.md
- archive/contracts.py

## Owns (may create or edit only these)
- evals/*.py
- evals/datasets/seed/*
- evals/reports/README.md
- tests/unit/test_evals_*.py

## Contract
`python -m evals.run --suite <name> [--target fake|library] [--out PATH]`. `evals.harness.run_suite(archive: TenantArchiveLike, suite: Path) -> SuiteResult`. `evals.fake.FakeArchive` implements the subset of TenantArchive the harness uses (`log_episode`, `commit`, `commit_status`, `recall`, working sets) in memory with naive substring recall, so the harness is testable before T-012.

## Requirements
- Seed suite: fictional persona, ~60 to 120 timeline events, at least 15 questions per category in evals/README.md, at least 30% Turkish or mixed.
- Labels via `metadata.eval_label`; harness maps labels to returned memory ids through the memories' episode/outcome links (design the mapping and document it in evals/README.md).
- Metrics and gate exactly as evals/README.md. `--compare BASELINE.md` prints pass/fail of the gate.
- Report records git sha, embedder_id, extractor id, dataset sha256.

## Acceptance criteria
1. `env/bin/python -m evals.run --suite seed --target fake` writes a report with every metric.
2. `env/bin/python -m pytest tests/unit/test_evals_*.py` passes, including a test that the gate fails on a synthetic regression.
3. Dataset contains zero real personal data (reviewer checks).
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Implementing real recall.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-006: <summary>`. Do not push or open a PR.
