---
id: T-116
title: Limbo v3, relation lines only if room (ADR-0013)
executor: manager
depends_on: [T-114]
status: in_progress
---
# T-116: Limbo v3

## Why
T-114's `render0` (no relation lines) gained multi-evidence recall on all three dev suites at 4k and 8k with no loss. Unal chose "links only if room" as Archive's default, with an option to force links (2026-11-30).

## Owns
`archive/contracts.py` (`LimboConfig.relations`), `archive/limbo/limbo.py`, `context/ARCHITECTURE.md` §2.4, `context/decisions/ADR-0013-relations-if-room.md`, `evals/conditions/limbo.py` (`frozen_config` pin, `limbo_v3`), `evals/amb/provider.py` (`v3`), `tests/unit/test_limbo.py`, `tests/evals/test_limbo_v3.py`, this file.

## Done when
1. Dev: `limbo` reproduces earlier rows exactly; `limbo_v3` meets the T-111 bar.
2. Fresh TaskWorld seeds 300-309 (clean test) and public test splits (post-hoc) reported.
3. AMB `archive` v3 runs next to v1 under the same NIM models (T-115 queue).
