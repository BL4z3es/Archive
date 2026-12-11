---
id: T-115
title: AMB held-out runs with a Claude answer model (Claude Agent SDK)
executor: manager
depends_on: [T-109]
status: in_progress
---
# T-115: AMB on all held-out data, Claude answers

## Why
T-109 scored one conversation (152 questions) with Nemotron answering and judging its own answers. The OpenRouter route to the leaderboard's Gemini pair is blocked (HTTP 402). Unal asked for the answer model to go through the Claude Agent SDK, so a `claude login` (subscription) or an API key is enough to run the benchmark.

## Read first
`context/decisions/ADR-0012-amb-external-harness.md`, `evals/amb/README.md`, `tasks/T-109-amb-adapter.md`.

## Owns
`evals/amb/claude_llm.py` (new), `evals/amb/run.py` (register `claude`), `evals/amb/report.py` (multi-conversation and question-set filters, title), `evals/amb/README.md`, `tests/evals/test_amb_claude_report.py` (new), `evals/reports/*-amb-*.md`, this file.

## Scope
1. AMB LLM `claude` on the Claude Agent SDK: isolated single-turn queries (no tools, no settings, empty cwd, short system prompt), JSON schema enforced through structured output, retries, optional per-call log. `claude-agent-sdk` lives in the AMB environment only (ADR-0012: never an Archive dependency).
2. Runs, fixed before any result was seen:
   - Answer model `claude-sonnet-5-5` at effort `medium`; judge `claude-haiku-5-5` at effort `medium`. A smaller model judges, as on the leaderboard (Gemini 2.5 Flash-Lite judges Gemini 3.1 Pro).
   - History: a first attempt with `claude-opus-5-5` answering hit the subscription's 5-hour limit after ~190 answers (~$0.07 per answer at API rates with structured output and 1-hour cache writes; $0.042 after making calls one-turn without cache writes). Unal switched answers to Sonnet 5.5 (2026-11-25) before any held-out result was complete; all Opus partial outputs were deleted, none are reported.
   - LoCoMo held-out conversations 3 to 10 (`conv-41` to `conv-50`, 1,307 AMB questions): `archive` (window 8192, frozen v1), AMB `bm25`, AMB `qdrant` (the published `hybrid-search` provider, Qwen3-Embedding-0.6B + BM42 on CPU).
   - LongMemEval-S held-out questions (items 100 to 499 of `longmemeval_s_cleaned.json`, Archive's test split by index, abstention questions kept because AMB scores them): `archive`, `bm25`. `qdrant` is not run: embedding ~115k tokens x 400 haystacks on 4 CPU cores is not feasible here.
3. Generated reports (R9), one per dataset, with published leaderboard rows on the same questions as reference only (different models).

## Not in scope
Comparison to leaderboard numbers as if they were equal (ADR-0012 §4). Any tuning on these results.

## Done when
Runs complete, reports in `evals/reports/`, `docs/RESULTS.md` updated by the manager, tests and ruff clean.
