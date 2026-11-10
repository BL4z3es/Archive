---
id: T-023
title: Recall at 100k memories within budget (H-20)
milestone: M3
wave: 10
agent: retrieval-engineer
executor: local
depends_on: [T-021]
status: done
---
# T-023: Recall at 100k memories within budget (H-20)

## Read first
- CLAUDE.md
- context/RULES.md
- context/ARCHITECTURE.md §5 and §11
- docs/HARDENING.md (Performance at 100k, H-20)
- evals/README.md

## Owns (may create or edit only these)
- archive/recall/*
- tests/integration/test_recall_*.py
- tests/unit/test_recall_*.py
- scripts/bench_100k*.py
- evals/reports/hardening/*
- evals/reports/BASELINE*.md (only if the gate tolerance rules allow a re-baseline, with the reason)

## Contract
`recall(tenant, q, params, *, bump_access)` unchanged.

## Requirements
- Vector retriever uses the HNSW index: a subquery ordered by distance only, ties sorted in an outer query (determinism kept), `hnsw.ef_search` from RankParams.
- Full-text retriever ranks a capped candidate set (index-backed), never every match of a common term.
- Graph retriever caps fan-out per hop, ranks and limits in SQL, and stops expanding when depth 1 already yields enough.
- No change to RRF, multipliers or the why field.

## Acceptance criteria
1. `scripts/bench_100k.py --n 100000` recall p95 <= 300 ms and recall-with-entities p95 <= 300 ms on the local stand-in; rehydrate p95 well under 400 ms; results committed under evals/reports/hardening/<date>/.
2. Seed eval gate passes against BASELINE.md with `--repeat 3` identical (MiniLM and hash).
3. Full suite passes; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-023: <summary>`. Do not push or open a PR.
