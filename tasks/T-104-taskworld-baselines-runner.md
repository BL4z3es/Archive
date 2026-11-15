---
id: T-104
title: TaskWorld benchmark, baselines, metrics, runner and reports
executor: worker
depends_on: [T-101]
status: todo
---
# T-104: TaskWorld benchmark, baselines, metrics, runner and reports

## Goal
The evaluation machinery that turns "Limbo is better" into numbers with confidence intervals: a controlled synthetic bilingual benchmark (TaskWorld), strong baselines, metrics, bootstrap statistics, a runner with a context-window sweep, and generated reports. Limbo itself is plugged in later (T-106) through the condition registry, so you build everything around it without it.

## Read first
`CLAUDE.md`, `context/RULES.md` (R6, R8, R9, R12 matter most), `evals/README.md` (the spec: metrics §1, conditions §2, TaskWorld §3.1, protocol §4, commands §5), `evals/bench/world.py` and `evals/conditions/base.py` (frozen contracts), `archive/contracts.py`, `archive/context/budget.py`, `archive/context/render.py`, `archive/ltm/memory_store.py`, `archive/embed/__init__.py`.

## Owns (create or edit only these)
- `evals/bench/generator.py`, `evals/bench/paraphrases.py` (TR/EN paraphrase bank), `evals/bench/stm_text.py`
- `evals/conditions/__init__.py` (registry), `evals/conditions/baselines.py`, `evals/conditions/packing.py` (shared first-fit packer)
- `evals/metrics.py`, `evals/stats.py`, `evals/report.py`, `evals/run.py`, `evals/suites.py`
- `tests/evals/` (all new tests)

Do not edit `evals/bench/world.py`, `evals/conditions/base.py`, anything under `archive/`, `pyproject.toml`, or docs. Do not create `evals/conditions/limbo.py` or `evals/public/*` (other tasks).

## Requirements

### Registry and suites (the seams T-105 and T-106 plug into)
- `evals/conditions/__init__.py`: `REGISTRY: dict[str, Callable[..., Condition]]`, `register(name)` decorator, `make(name, **kwargs)`. At import it registers the baselines, then tries `import evals.conditions.limbo` (ignore `ImportError`), which will register Limbo conditions itself.
- `evals/suites.py`: `load_worlds(suite: str, split: str | None, limit: int | None) -> Iterator[World]`. `smoke`, `dev`, `test` come from TaskWorld (seeds per `evals/README.md` §3.1). For `longmemeval` and `locomo`, import `evals.public.longmemeval` / `evals.public.locomo` lazily and call their `load_worlds(split, limit)`; if missing, exit with a clear message.

### TaskWorld generator
- `generate(seed: int, suite: str) -> World`, pure and deterministic (`random.Random(seed)`, no global state, no time). Same seed, same World, byte for byte.
- Implement every ingredient in `evals/README.md` §3.1, with fictional names. Labels and texts in Turkish and English (about half each). Skill nodes carry real how-to text.
- Gold sets are correct by construction and carry tags. Enforce and test these properties on generated worlds:
  - `multihop` gold: shortest edge distance >= 2 from every `direct` node of that task, and its text shares no folded token of length >= 4 with the task text.
  - `semantic` gold: shares at most one folded token of length >= 4 with the task text (comes from the paraphrase bank).
  - `crosslingual` gold: node `lang` differs from the task `lang`.
  - Every task has at least one `multihop` and one `semantic` gold node, and gold size between 4 and 12.
  - Distractors exist: for each task at least 3 non-gold nodes with a label sharing a folded token with a gold label.
  - Consecutive tasks: about 1 in 3 pairs share 1 to 3 gold nodes (so clearing is not free).
- Episodes: chat messages that state facts about nodes (`mentions` set), timestamps ascending, interleaved across projects, recency biased toward recent tasks' projects.
- Steps: 2 to 4 per task; `step_gold[step]` is a non-empty subset of `gold`, plus at most 2 step-only nodes. Step text names its target in the task language.
- Sizes per suite as in §3.1 (state the real numbers in your report).

### Baselines (`baselines.py`)
`no_memory`, `recency`, `bm25`, `vector_rag`, `hybrid_rrf`, `graph_bfs`, `ppr`, `oracle`, exactly as §2. Shared rules:
- Query text = task title + instruction, plus the step text when `step` is given.
- Node conditions rank candidates, then pack with `packing.pack(store, ranked_ids, budget, counter)` that renders with `render_node(node, node_relations(store, id, 4, prefer=ranked_ids))`, counts `block + "\n"`, first-fit greedy, joins with `"\n"`. Return `LoadResult(ids, counter.count(text), ms, text)`.
- `recency` packs `"[<iso time>] <role>: <content>"` lines newest first; loaded ids = union of mentions of included episodes.
- `ppr`: personalised PageRank, alpha 0.5 restart to seeds weighted by kNN score, 20 iterations, over current edges treated as undirected with edge weights; pure Python or numpy, no new dependency.
- Candidate pool for ranked baselines: top 200 (enough to fill a 128k window).

### Metrics, stats, runner, report
- `metrics.py`: per load point `recall`, `precision`, `f1`, `full_support`, `leak` (task start only), `recall@<tag>`, `tokens`, `ms` (§1).
- `stats.py`: `bootstrap_ci(values, n=1000, seed=0) -> (mean, lo, hi)`, `paired_bootstrap(a, b, n=1000, seed=0) -> (mean_diff, lo, hi, p_le_0)`, resampling over tasks (all load points of a task move together).
- `run.py` CLI: `--suite`, `--split`, `--seeds` (override), `--limit`, `--windows` (default `4096,8192,32768,131072`), `--embedder` (`hashing` default, `model2vec`), `--conditions` (default: all registered), `--set cond.param=value` (repeatable, passed to the condition factory as kwargs, values parsed as JSON when possible), `--out-dir` (default `evals/reports`), `--store memory|sqlite` (sqlite only if `archive.ltm.sqlite_store` imports).
- For each world: embed every node's `embed_text()` once (cache per world); for each condition and window: fresh store filled with the world (nodes with vectors, edges, episodes), `setup`, walk tasks/steps, STM text from `stm_text.render_stm(bt, step)`, budget = `compute_budget(profile_for_window(W), counter.count(stm_text)).limbo_tokens`; assert `result.tokens <= budget`; assert non-oracle conditions never touch gold (enforce by passing a `BenchTask` copy with empty gold fields to every condition except `oracle`).
- Report (`report.py`): markdown with run config (suite, split, seeds, windows, embedder, git short sha, conditions, `--set` values), a table per window (condition rows; mean and 95% CI for recall, precision, f1, full_support, leak, tokens, ms), a per-tag recall table, and, when a condition named `limbo` exists in the run, a paired-bootstrap table `limbo` vs every other non-oracle condition per window. End with a fixed "Threats to validity" section (synthetic benchmark designed by the authors; heuristic gold for public sets; hashing embedder has no semantics). Also write a CSV with one row per (world seed, condition, window, task, step). File names `<YYYY-MM-DD>-<shortsha>-<suite>[-<split>].md/.csv`.

## Acceptance criteria
1. `python -m evals.run --suite smoke` finishes in < 60 s with the hashing embedder and writes both files; the report contains every baseline.
2. Sanity ordering on `smoke` and `dev` (assert in tests at 8192 tokens): `oracle` recall = 1.0 wherever gold fits the budget; `no_memory` recall = 0; `vector_rag` and `bm25` recall > 0.
3. Tests: generator determinism and every gold property above over seeds 0..4; packer budget invariant on random inputs; each baseline on a tiny hand-built world; metrics and bootstrap on known inputs; registry `make` and `--set` parsing; leak computed only at task start.
4. `python -m pytest tests -q` passes; `ruff check` and `ruff format --check` clean.
5. Report: generated sizes per suite, smoke and full dev-suite runtimes, and the smoke report's 8192-token table pasted in your final message.

## Setup
```bash
python3 -m venv env && env/bin/pip install -e '.[dev]'
```

## Out of scope
Limbo conditions (T-106), public benchmark adapters (T-105), LLM-graded QA, plots.
