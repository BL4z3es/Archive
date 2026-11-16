---
id: T-003
title: Research prior art in agent memory systems and benchmarks
milestone: M1
wave: 1
agent: researcher
executor: local
depends_on: []
status: todo
---
# T-003: Research prior art in agent memory systems and benchmarks

## Goal
Find what existing systems and papers already learned so Archive copies the good parts and avoids known failures, within its constraints.

## Read first
- CLAUDE.md
- context/RULES.md
- context/CONTEXT.md
- context/ARCHITECTURE.md
- context/decisions/README.md

## Owns (may create or edit only these)
- context/research/prior-art.md
- context/research/README.md

## Contract
Note structure from the researcher agent definition.

## Requirements
- Cover at least: Mem0, Zep/Graphiti (bitemporal graph), Letta/MemGPT, A-MEM, LangMem or similar; benchmarks LongMemEval and LoCoMo. Verify each name and claim against primary sources.
- For each: memory model, write path (what triggers a write), conflict/update handling, retrieval method, reported results and on which benchmark, license.
- Map findings onto Archive's ADRs: which ADR each finding supports, challenges, or refines.
- List concrete eval questions worth stealing for `evals/` categories (patterns only, no copied datasets unless licensed).
- End with at most 5 recommendations, each tagged `adopt now`, `revisit M2`, or `reject`, with reasons.

## Acceptance criteria
1. `context/research/prior-art.md` exists, every claim linked or marked UNVERIFIED.
2. Recommendations reference ADR numbers.
3. Manager reads it and records accepted recommendations on BOARD.md (proposed tasks or ADR amendments).
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Changing ADRs directly (propose only).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-003: <summary>`. Do not push or open a PR.
