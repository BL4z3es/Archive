---
id: T-105
title: LongMemEval and LoCoMo adapters (retrieval-level public benchmarks)
executor: worker
depends_on: [T-101]
status: todo
---
# T-105: LongMemEval and LoCoMo adapters

## Goal
Headline evidence must come from public benchmarks, not only from our own synthetic one. Convert LongMemEval-S and LoCoMo into `World`s so every condition (baselines, Limbo) can be scored on whether the gold evidence turns land in the context window at a fixed token budget. No LLM needed.

## Read first
`CLAUDE.md`, `context/RULES.md` (R8, R9, R12), `evals/README.md` §3.2 and §4, `evals/bench/world.py` (frozen: produce exactly these types), `archive/contracts.py` (`Node`, `NodeKind`, `Edge`, `Episode`, `Task`), `archive/casefold.py`.

## Owns (create or edit only these)
- `scripts/fetch_public.py`
- `evals/public/common.py`, `evals/public/longmemeval.py`, `evals/public/locomo.py`, `evals/public/inspect.py`
- `tests/evals/test_public_adapters.py`, `tests/evals/fixtures/longmemeval_tiny.json`, `tests/evals/fixtures/locomo_tiny.json`
- `.gitignore` (only to add `evals/data/` if it is missing)

Do not edit `evals/bench/world.py`, `evals/conditions/*`, `evals/run.py`, `evals/suites.py` (T-104 owns those), anything under `archive/`, or docs.

## Requirements

### Download
- `python scripts/fetch_public.py longmemeval locomo` downloads with `urllib` (stdlib) into `evals/data/` (create it):
  - `https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json`
  - `https://raw.githubusercontent.com/snap-research/locomo/main/data/locomo10.json`
- Skips files already present, prints size and sha256, writes `evals/data/SOURCES.md` (URL, date, sha256, license note). Never commit anything under `evals/data/`.
- Check LoCoMo's license in its upstream README while you are there and report it (the docs mark it UNVERIFIED).

### Adapters
Each module exposes `load_worlds(split: str | None = None, limit: int | None = None, path: str | None = None) -> Iterator[World]`, streaming (do not build all worlds in memory at once), deterministic, with `World.suite` = `"longmemeval"` / `"locomo"`.

| | LongMemEval-S | LoCoMo |
|---|---|---|
| World | one per question (its own haystack) | one per conversation (10 total) |
| Tasks | one `BenchTask`: title = question, instruction = `"Question date: <question_date>"`, no steps | one `BenchTask` per QA, in file order |
| Gold | turns with `has_answer: true`; if a question has none, all turns of its `answer_session_ids`, and tag those `session_level` | turns whose `dia_id` is in `evidence` |
| Skip | questions with empty gold (abstention, ids ending `_abs`): count and report them | category 5 (adversarial) and empty evidence: count and report |
| Gold tags | the `question_type` (e.g. `multi-session`, `temporal-reasoning`, `knowledge-update`) | `cat<category>` |
| Split | `dev` = first 20% of questions in file order, `test` = the rest, `None` = all | `dev` = conversations 1 and 2 in file order, `test` = 3 to 10 |

Graph per world (`common.py`, shared):
- Every turn becomes a `MEMORY` node: id stable and readable (e.g. `lme:<question_id>:<session_id>:<turn index>` / `loc:<sample_id>:<dia_id>`), label `"<speaker or role> @ <session date>"`, text = turn content capped at 1,500 characters (record the cap in `World.meta`; count and report capped turns and capped gold turns), `lang="en"`.
- Every session becomes an `ENTITY` node (`label = "session <id> <date>"`); edge turn `in session` session (weight 0.5).
- Edge turn `next` following turn in the same session (weight 0.5).
- Entity nodes (`CONCEPT`) for capitalised word tokens and numbers (folded, length >= 3, not in a small English stopword list, not the first word of a sentence) that appear in >= 2 turns and <= 30% of sessions; edge turn `mentions` entity (weight 0.3), at most 5 per turn (most frequent first).
- Every turn is also an `Episode` (`role`, `content` capped the same way, `occurred_at` = session datetime + turn index seconds, `mentions=(node_id,)`), ascending time. Parse both datasets' date formats; if a date fails to parse, use a deterministic fallback and count it.
- Validate every world: unique ids, every edge endpoint exists, every gold id is a node, gold non-empty.

### Inspect
`python -m evals.public.inspect longmemeval|locomo [--split S] [--limit N]` prints per-world counts (nodes, edges, episodes, tasks, gold sizes, capped gold) and totals.

## Acceptance criteria
1. Tests on the two hand-written tiny fixtures (fictional content in each dataset's exact JSON shape): ids, gold mapping, skip counting, splits, edges, entity extraction rules, caps, date parsing, validation errors, determinism.
2. Real data: run `fetch_public.py` and `inspect` on both datasets (`--limit 20` for LongMemEval and all of LoCoMo); paste the totals in your report, plus the skip counts and capped-gold counts.
3. Loading 20 LongMemEval worlds takes < 30 s (report the time).
4. `python -m pytest tests -q` passes; `ruff check` and `ruff format --check` clean.

## Setup
```bash
python3 -m venv env && env/bin/pip install -e '.[dev]'
```

## Out of scope
The runner (T-104), conditions, LLM-graded QA.
