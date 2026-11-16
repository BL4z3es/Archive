---
id: T-103
title: Short-term memory, Limbo preloader, context assembler, LTM tools
executor: worker
depends_on: [T-101]
status: todo
---
# T-103: Short-term memory, Limbo preloader, context assembler, LTM tools

## Goal
The two tiers that enter the context window: `ShortTermMemory` (the current task) and `Limbo` (task-scoped swap memory preloaded from the long-term graph), plus assembly of both into a `ContextPack` and the model-facing tools that search long-term memory. This is the research contribution; the algorithm is fixed in `context/ARCHITECTURE.md` §2 and must be implemented exactly as written.

## Read first
`CLAUDE.md`, `context/RULES.md`, `context/CONTEXT.md`, `context/ARCHITECTURE.md` (§2 to §4 are the spec), `context/API.md` §3 to §5 (signatures), `archive/contracts.py` (`Task`, `Step`, `StepStatus`, `LimboConfig`, `LimboEntry`, `PreloadReport`, `ContextBudget`, `ContextPack`, `LongTermStore`), `archive/context/render.py`, `archive/context/budget.py`, `archive/ltm/memory_store.py`, `archive/embed/hashing.py`.

## Owns (create or edit only these)
- `archive/stm/short_term.py` and `archive/stm/__init__.py` (export `ShortTermMemory`)
- `archive/limbo/limbo.py` and `archive/limbo/__init__.py` (export `Limbo`)
- `archive/context/assembler.py`, `archive/context/tools.py`
- `tests/unit/test_stm.py`, `tests/unit/test_limbo.py`, `tests/unit/test_assembler.py`, `tests/unit/test_tools.py`

Do not edit contracts, `render.py`, `budget.py`, the stores, the embedders, `pyproject.toml`, or docs. If the spec is ambiguous, pick the reading that keeps outputs deterministic, implement it, and record it under Assumptions.

## Requirements
- Signatures exactly as `context/API.md` §3 to §5. `ShortTermMemory.render` format exactly as shown there.
- `Limbo` implements ARCHITECTURE §2.1 to §2.5: queries and weights, `sim`/`txt`/`ref`/`act` components, seeds, spreading activation with `sqrt(degree)` damping, embedding expansion, scoring, `min_score`, first-fit greedy packing with `render_node` + `node_relations(store, id, 4, prefer=kept candidate ids)`, `entry.tokens = counter.count(block + "\n")`, pins first, access logging (`PRELOAD`, with task id; refocus logs only newly loaded ids), `clear()` on preload. Every `LimboConfig` switch (`use_graph`, `use_expand`, `use_text`) must actually disable its component: these are the paper's ablations.
- `PreloadReport.elapsed_ms` measured with `time.perf_counter`. `candidates` = number of scored candidates before `min_score` filtering.
- Determinism: same store, STM and config give byte-identical `render()` and identical `entries`. Sort every set you iterate.
- `Limbo.__init__` raises `EmbedderMismatch` if `store.embedder_id != embedder.embedder_id`.
- Assembler: headers and layout exactly as ARCHITECTURE §3; `frame_tokens(stm_text, counter)` counts the full frame with an empty Limbo body; `assemble` builds the `ContextPack`.
- Tools: `TOOL_SPECS` in OpenAI function-calling format for `ltm_search`, `ltm_node`, `ltm_history`, `ltm_episodes`, `limbo_pin` (ARCHITECTURE §4). `LTMTools.call(name, arguments)` accepts a dict or a JSON string, never raises on bad model input (returns `"error: ..."`), logs `SEARCH`/`READ` access with `task_id()`. `search()` = RRF (k=60) of `knn(embed(query), 2k)` and `text_search(query, 2k)`.
- No new dependencies. Tests use `InMemoryLTM` + `HashingEmbedder` + the `clock` fixture from `tests/conftest.py`.

## Acceptance criteria (each needs a test)
1. STM: start replaces state and returns the previous task; add/move/status/focus semantics; focus turns `todo` into `doing`; `render` golden-string test; `NoActiveTask`, `NotFound`, `DuplicateId` raised where specified.
2. Limbo, on a hand-built graph of ~15 nodes:
   a. a node reachable only through 2 edges from a kNN seed is loaded with `use_graph=True` and not with `use_graph=False`;
   b. a hub connected to every node does not outrank a directly relevant node (degree damping);
   c. embedding expansion pulls in a near-duplicate of a top node only when `use_expand=True`;
   d. budget is respected for budgets 0, tiny, medium, huge (`counter.count(limbo.render()) <= budget`), and a larger budget loads a superset in score order;
   e. `preload` after a task change clears pins and old entries; `refocus` keeps pins and reports `evicted`;
   f. refocus on a step whose text matches a different cluster changes what is loaded;
   g. access log: preload logs every loaded id once with reason `preload` and the task id; refocus logs only new ids;
   h. determinism: two fresh runs give identical `render()`;
   i. `EmbedderMismatch`, `NoActiveTask` cases.
3. Assembler: layout golden test; `frame_tokens` plus Limbo body tokens equals `ContextPack.tokens` within the counter's rounding (state the bound you test).
4. Tools: each tool happy path and error path (unknown tool, unknown node, malformed JSON); `search` returns fused results containing both a lexical-only and a vector-only hit; access logging.
5. `python -m pytest tests -q` passes (all suites, nothing broken); `python -m ruff check . && python -m ruff format --check .` clean.
6. Report: the preload time for a 3,000-node random graph (hashing embedder, budget 6,000) measured on the worker machine.

## Setup
```bash
python3 -m venv env && env/bin/pip install -e '.[dev]'
```

## Out of scope
`archive/core.py` (the facade, T-106), eval conditions, any LLM code.
