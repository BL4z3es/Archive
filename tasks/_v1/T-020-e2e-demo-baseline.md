---
id: T-020
title: End-to-end demo scenario and M1 baseline report
milestone: M1
wave: 8
agent: eval-engineer
executor: worker
depends_on: [T-016, T-008]
status: todo
---
# T-020: End-to-end demo scenario and M1 baseline report

## Goal
Prove M1: a scripted multitasking day driven by triggers, through HTTP, with numbers.

## Read first
- CLAUDE.md
- context/RULES.md
- context/CONTEXT.md
- evals/README.md
- context/API.md

## Owns (may create or edit only these)
- scripts/demo_day.py
- evals/datasets/demo_day/*
- evals/reports/*
- docs/M1-REPORT.md

## Contract
`env/bin/python scripts/demo_day.py --base-url ... --token ...` runs the scenario against a live service.

## Requirements
- Scenario: fictional persona; 3 parallel tasks opened by triggers (email, calendar, scheduler); episodes logged; outcomes committed; a knowledge update mid-day; recall and rehydrate at each step.
- Report: eval metrics vs BASELINE, latency table vs ARCHITECTURE §11, invariant check, list of failures observed.

## Acceptance criteria
1. Script runs green against a local service (`env/bin/python -m uvicorn archive.api.app:create_app --factory --port 8796`) on the dev cluster.
2. `docs/M1-REPORT.md` committed with real numbers and an honest failures section.
3. Reviewer agent verdict: ACCEPT.

## Out of scope
- Real WhatsApp/email integrations (Axiom-AGI repo).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-020: <summary>`. Do not push or open a PR.
