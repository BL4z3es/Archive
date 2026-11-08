---
id: T-028
title: Forget: senders, caller ids, running commits, keyed hash (H-21, H-29, H-30, H-31)
milestone: M3
wave: 12
agent: db-engineer
executor: local
depends_on: [T-027]
status: todo
---
# T-028: Forget: senders, caller ids, running commits, keyed hash (H-21, H-29, H-30, H-31)

## Read first
- CLAUDE.md
- context/RULES.md
- docs/HARDENING.md addendum
- archive/forget/core.py docstring

## Owns (may create or edit only these)
- archive/forget/*
- archive/commit/jobs.py
- tests/integration/test_forget.py
- docs/RUNBOOK.md (forget residue section)

## Contract
`forget` API unchanged; rules read from the policy store.

## Requirements
- text_match also matches episodes.actor: those episodes are deleted (or redacted when a surviving memory cites them).
- Caller ids holding the text (task ids, outcome ids, dedupe keys, jobs.result, memory.committed payloads) are replaced by `forgotten:<hmac>` so dedupe still works.
- A commit job re-reads its job row under COMMIT_LOCK and stops if a forget redacted it (H-21).
- selector_hash is an HMAC with a per-tenant secret created at provisioning and destroyed with the tenant (H-30).
- Stopword refusal and the max-memories cap come from policy (H-31). RUNBOOK gains the residue note (WAL, free space, old backups) and a VACUUM step.

## Acceptance criteria
1. Full-column scan after forgetting a sender's name finds nothing; race test for H-21; full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-028: <summary>`. Do not push or open a PR.
