---
id: T-021
title: Hardening review: security, performance, encryption-at-rest decision
milestone: M2
wave: 9
agent: reviewer
executor: local
depends_on: [T-014, T-015, T-017, T-018, T-019, T-020, T-022]
status: todo
---
# T-021: Hardening review: security, performance, encryption-at-rest decision

## Goal
Independent review of the whole system before Axiom-AGI depends on it.

## Read first
- CLAUDE.md
- context/RULES.md
- context/RULES.md
- context/ARCHITECTURE.md
- context/DATA_MODEL.md

## Owns (may create or edit only these)
- docs/HARDENING.md
- context/decisions/ADR-0010-encryption-at-rest.md

## Contract
Review output plus one Proposed ADR.

## Requirements
- Security: injection, tenant escape, secret leakage paths, outbox payloads, error bodies.
- Performance: measure every latency budget at 100k memories per tenant; list the worst three and why.
- Encryption at rest: compare disk-level vs pgcrypto field-level for `text`/`content`/`statement`, with impact on full-text and trigram search; propose ADR-0010.

## Acceptance criteria
1. `docs/HARDENING.md` with findings ranked by severity; each blocking finding becomes a Proposed task on BOARD.md.
2. Reviewer agent verdict: ACCEPT.

## Out of scope
- Fixing findings (new tasks).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-021: <summary>`. Do not push or open a PR.
