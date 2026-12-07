---
id: T-118
title: Research round 2 - rule-free retrieval improvements on Archive v5 (umbrella)
executor: manager
depends_on: [T-117]
status: in_progress
---
# T-118: Research round 2 (rule-free, from Archive v5)

## Why
Archive v5 answers 91-92% of LongMemEval dev at 16k/32k (Kimi K3.1 Pro / Mistral Large 4), behind hindsight's
published 94.6%. Rule-based add-ons (v7 date phrases, v8 "A and B" splitting) raised offline recall but not
answers and were rolled back (Unal: "the least amount of hardcoded rules"). This round tests general,
data-driven methods. Still no LLM at memory write time; no network at query time.

## Workers
| Task | Question | Owns |
|---|---|---|
| T-119 | Where exactly do v5's remaining evidence misses come from? (diagnosis) | `scripts/research/miss_anatomy.py`, `context/research/T-119-misses.md` |
| T-120 | Does a stronger multilingual embedder raise Limbo recall enough to pay for slower ingest? | `archive/embed/onnx.py`, `evals/conditions/research/embedders.py`, `context/research/T-120-embedders.md` |
| T-121 | Can the static embedder be fixed with frequency weighting (SIF/IDF) at no speed cost? | `archive/embed/weighted.py`, the `"sif"`/`"idf"` branch in `archive/embed/__init__.py`, `context/research/T-121-weighted.md` |
| T-122 | Can Limbo's hand-set scoring weights be learned from data without overfitting? | `evals/conditions/research/learned.py`, `scripts/research/fit_scorer.py`, `context/research/T-122-learned.md` |
| T-123 | Does query-focused extractive compression fit more evidence into the same budget? | `evals/conditions/research/compress.py`, `context/research/T-123-compress.md` |
Each worker may also add its own tests under `tests/` and its reports under `evals/reports/`.

## Protocol (every worker)
- **Baseline = Archive v5** = condition `limbo_v4` on the current graphs (`evals/public/common.py`
  `SPLIT_LONG_TURNS = True`). Run it in every comparison.
- **Dev only (R8):** `--suite dev` (TaskWorld), `--suite longmemeval --split dev` (ADR-0015 split),
  `--suite locomo --split dev` (conv-26, conv-30). Never a test split, never AMB outputs.
- **Data:** `env/bin/python scripts/fetch_public.py longmemeval locomo` (to `evals/data/`, git-ignored, never commit).
- **Runs:** `env/bin/python -m evals.run --suite <s> [--split dev] --embedder model2vec
  --windows 4096,8192,16384,32768 --store memory --jobs 2 --conditions limbo_v4,<yours> --tag <task>`.
  `HF_HUB_OFFLINE=1` once models are cached. `--jobs 2` at most (hosts have run out of memory before).
- **Primary metric:** all-question `recall` and `full_support` per window on LongMemEval and LoCoMo dev, with
  95% paired bootstrap CIs against `limbo_v4` (`python -m evals.multi_evidence --runs <csv> --baseline limbo_v4
  --score --out <md>`, see `context/research/T-112-query.md` for the format). TaskWorld must not drop.
- **Fair grids:** fix each grid before the first run, at most 3 values per parameter, report every value tried.
- **Cost:** report ingest ms/turn and preload ms. Archive's selling point is speed; a method that costs >100 ms
  per query or >10x ingest time needs its gain stated next to its cost.
- **Compute budget:** about 3 hours of eval compute. If short, drop TaskWorld 16k/32k first and say so.
- **Prior work to read first:** `context/research/multi-evidence.md`, `embedder-sweep.md`, `T-112-query.md`,
  and the T-113/T-114 notes on branches `claude/t-113-research-graph-and-84ed`,
  `claude/t-114-research-selection-and-800c` (graph methods and packing diversity showed no gain; relation lines
  cost 35% of tokens, already fixed in v3).

## Deliverable (every worker)
`context/research/T-1xx-*.md`: question, method, grid, results table with CIs, cost, verdict
(**adopt / promising / drop**) and the exact command to reproduce. Code with tests, `ruff check .` and
`ruff format --check .` clean, `pytest -m "not slow"` passing. Commit on the worker branch; do not push.
