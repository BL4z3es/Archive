---
id: T-009
title: Append-only episode log
milestone: M1
wave: 3
agent: pipeline-engineer
executor: worker
depends_on: [T-005]
status: todo
---
# T-009: Append-only episode log

## Goal
Implement `log_episode` and episode reads used by commit, recall evidence, and rehydrate.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/DATA_MODEL.md
- context/decisions/ADR-0005-verified-commits.md

## Owns (may create or edit only these)
- archive/episodes/*
- archive/commit/scrubber.py
- archive/graph/casefold.py (only if T-011 has not created it)
- tests/unit/test_scrubber.py
- tests/integration/test_episodes.py

## Contract
`episodes.service.log_episode(tenant, EpisodeIn) -> EpisodeRef`; `episodes.service.get_many(tenant, ids) -> list[Episode]`; `episodes.service.recent_for_task(tenant, task_id, limit) -> list[Episode]`. `commit.scrubber.scrub(text) -> tuple[str, int]` (scrubbed text, redaction count). Writes outbox `episode.logged`.

## Requirements
- Write `content_folded = fold(content)` on insert (fold from `archive.graph.casefold`; if T-011 has not landed it yet, implement `fold` in that file exactly as specified in RULES R15 and T-011 takes it over).
- Scrubber lives here because episodes are the first thing stored; it is reused by T-011. Detectors: AWS keys, `sk-`/`sk-ant-` style keys, GitHub tokens, JWTs, private key blocks, generic high-entropy tokens ≥ 32 chars, IBAN (incl. TR), card numbers (Luhn), Turkish national ID pattern (11 digits with checksum).
- Episodes are never updated or deleted outside forget.
- p95 `log_episode` under 30 ms on the dev cluster (measure in test, report the number).

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_scrubber.py tests/integration/test_episodes.py` passes.
2. Scrubber test corpus of at least 40 positives and 40 negatives (including Turkish sentences with numbers that are NOT secrets) with zero false negatives on positives.
3. Isolation test across two tenants.
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Extraction from episodes (T-010/T-011).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-009: <summary>`. Do not push or open a PR.
