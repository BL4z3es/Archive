---
id: T-017
title: Python client SDK
milestone: M2
wave: 8
agent: api-engineer
executor: worker
depends_on: [T-016]
status: todo
---
# T-017: Python client SDK

## Goal
Give the Axiom-AGI repo a typed client with the same method names as the library.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- archive/contracts.py

## Owns (may create or edit only these)
- archive/client/*
- tests/integration/test_client.py

## Contract
`archive.client.ArchiveClient(base_url, token).for_person(pid)` → object with TenantArchive's method names, async, using httpx.

## Requirements
- Maps HTTP errors back to `archive.errors` exceptions.
- Retries idempotent calls (GET, commit with outcome_id) with backoff; never retries non-idempotent ones.

## Acceptance criteria
1. `env/bin/python -m pytest tests/integration/test_client.py` passes against an in-process app.
2. Reviewer agent verdict: ACCEPT.

## Out of scope
- Packaging/publishing.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-017: <summary>`. Do not push or open a PR.
