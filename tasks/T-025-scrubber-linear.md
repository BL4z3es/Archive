---
id: T-025
title: Scrubber: linear time, off the event loop, coverage round 2 (H-1, H-3)
milestone: M3
wave: 10
agent: pipeline-engineer
executor: local
depends_on: [T-021]
status: done
---
# T-025: Scrubber: linear time, off the event loop, coverage round 2 (H-1, H-3)

## Read first
- CLAUDE.md
- context/RULES.md
- context/RULES.md R9
- docs/HARDENING.md H-1, H-3
- BOARD Proposed scrubber rows

## Owns (may create or edit only these)
- archive/commit/scrubber.py
- archive/commit/service.py
- tests/unit/test_scrubber*.py
- tests/integration/test_commit_accept*.py

## Contract
`scrub(text) -> (text, count)` unchanged.

## Requirements
- Every detector linear time (no nested quantifiers over the same class); input capped by a size limit taken from settings (runtime policy wiring comes in T-027).
- Accept runs the scrubber off the event loop (`asyncio.to_thread`) so one large text cannot stall other requests.
- Coverage: PIN, CVV, OTP / doğrulama kodu, multi-word passphrases, `pass:`/`secret:`/`token:`, Basic auth, Slack/Discord webhooks, PGP private keys, spaced or dotted TC kimlik and card numbers, `password - x`; Turkish forms.

## Acceptance criteria
1. 64 KB of dashes scrubs in under 50 ms; a timing test guards it.
2. Each new pattern has positive and negative tests; existing tests pass; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-025: <summary>`. Do not push or open a PR.
