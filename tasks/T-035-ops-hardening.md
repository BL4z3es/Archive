---
id: T-035
title: Ops hardening and housekeeping (H-13, H-14, H-16, H-17, agents, invariants)
milestone: M3
wave: 12
agent: ops-engineer
executor: local
depends_on: [T-027]
status: todo
---
# T-035: Ops hardening and housekeeping (H-13, H-14, H-16, H-17, agents, invariants)

## Read first
- CLAUDE.md
- context/RULES.md
- docs/HARDENING.md

## Owns (may create or edit only these)
- deploy/archive.service
- deploy/archive-worker.service
- deploy/postgres-setup.sh
- .github/workflows/deploy.yml
- .claude/agents/*.md
- context/DATA_MODEL.md (invariant readings)
- docs/RUNBOOK.md
- docs/HARDENING.md (status lines only)

## Contract
No API change.

## Requirements
- Units: MemoryMax, RestrictAddressFamilies, ProtectSystem, NoNewPrivileges where compatible.
- postgres-setup.sh sets log_parameter_max_length = 0 and log_parameter_max_length_on_error = 0.
- CI: actions pinned by commit sha, a minimal `permissions:` block.
- `.claude/agents/*.md` for architect, reviewer, researcher and the engineer roles the task files name.
- DATA_MODEL records the invariant readings (I3, I5, I6). H-13 accepted and documented.

## Acceptance criteria
1. `systemd-analyze verify` where available; CI green; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-035: <summary>`. Do not push or open a PR.
