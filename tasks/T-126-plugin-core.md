---
id: T-126
title: Plugin core: daemon, agent write tools, MCP connector, Python client, code memos
executor: manager
depends_on: [T-106]
status: review
---
# T-126: Plugin core (ADR-0018, step 1)

## Goal
Make Archive usable by real agents: one local daemon owns the long-term graph and the embedder; every agent session gets its own STM and Limbo; agents read and write memory through tools; any MCP host connects through `archive mcp`; Python agents use `ArchiveClient`; Python code is indexed as one node per function with a memo.

## Read first
`context/decisions/ADR-0018-plugin-core.md`, `context/API.md` §3 to §7, `archive/core.py`, `archive/context/tools.py`.

## Owns
- `archive/service/` (new), `archive/code/` (new)
- `archive/__main__.py` (CLI subcommands), `archive/core.py` (`end_task` only), `archive/limbo/limbo.py` (`block` only)
- `pyproject.toml` (extra `mcp`, console script `archive`), `context/RULES.md` R3 (lists the extra)
- `context/API.md` §6 and §7, `context/ARCHITECTURE.md` (module rows, §6), `README.md` (plugin section), `CLAUDE.md` (repo map)
- `tests/unit/test_agent_tools.py`, `tests/unit/test_code_indexer.py`, `tests/unit/test_service_sessions.py`, `tests/integration/test_daemon.py`, `tests/integration/test_mcp_stdio.py`

## Not in scope
Limbo scoring or packing, `TOOL_SPECS`, `LTMTools`, evals, v6 config, branch `2204a`.

## Done when
- Old tests unchanged and green; new tests green; ruff clean.
- Daemon autostarts from a client, survives a restart with the task restored, keeps two sessions apart over one graph.
- An MCP SDK client lists the tools and runs `task_start` -> `memory_remember` -> `ltm_search`.
- Real-embedder numbers (model load, write latency, indexing speed) measured and recorded below.

## Results (2026-12-14)

R3 check: see ADR-0018 (all native packages of `mcp` 2.3.0 have win-arm64 wheels for Python 3.11, 3.12, 3.13).

Measured on the Linux cloud container (4 CPUs, CPU only), EmbeddingGemma (`embeddinggemma-300m@5090578:768`), fresh `ARCHIVE_HOME`, through `ArchiveClient`:

| What | Result |
|---|---|
| Daemon start including model load (model already in the Hugging Face cache) | 7.0 s |
| `memory_remember`, 20 calls | median 42 ms, max 78 ms |
| `task_start` (Limbo preload, 21 nodes in the graph) | 58 ms |
| `ltm_search` | 34 ms |
| `code_index` of `archive/` (40 files, 440 nodes, 1,043 edges) | 16.6 s |
| Re-index, no change | 0.12 s |

UNVERIFIED: speed on Unal's Windows ARM64 laptop.

Retrieval unchanged: `python -m evals.run --suite smoke` on `main` (`0ccdc66`) and on this branch (`b3ec80d`): 4,480 rows, every column identical except `ms` (timing).

## Known gaps
- One worker thread: a long `code_index` blocks every other agent until it ends (about 26 nodes/s above). Index folder by folder in big repositories.
- `calls` edges are name matches: plain `f()` / `Cls()` (same file first, else unique in the repository) and `self.m()` in the same class. Imported aliases and other attribute calls are not linked.
- Code-node crowding, measured (`python -m evals.code_crowding --suite dev --embedder gemma`, report `evals/reports/2026-12-14-b371e8c-code-crowding.md`): TaskWorld dev, `limbo`, 456 code nodes of `archive/` added. Full support 0.881 -> 0.870 at 4k, unchanged at 8k and 32k; code takes 1 to 2% of the Limbo slot. Point estimates, no confidence intervals; TaskWorld topics are far from Archive's code, so a graph whose code is close to its tasks may lose more.

## CI fix and installer (2026-12-14)
- Every `check` run on PR #10 failed: `tests/integration/test_mcp_stdio.py` imported `anyio` before skipping without `mcp`, and CI installed only `.[dev]`; the collection error stopped pytest, so no other test ran in CI. Reproduced in fresh Python 3.12 venvs (`.[dev]` only: that one error, 325 others pass; full: 326 pass with `HF_HUB_OFFLINE=1` and an empty model cache).
- Fix: `anyio` declared (extras `mcp`, `dev`); the test skips without `mcp` or `anyio`; `archive mcp` imports `anyio` lazily and prints the install hint without the extra.
- One dependency list, `requirements.txt` (`-e .[dev,embed,mcp]`), for BL4z3es/installer and CI. `main.py` checks every dependency (the installer runs it and installs what it names). CI jobs: `check` (requirements.txt, `main.py`, ruff, pytest, smoke, offline), `minimal` (`.[dev]` only), `windows-arm64` (`windows-11-arm`).
- Installer bugs (endless loop on a failed install, `.env` lines appended every run, `input()` without a terminal, dotenv checked outside the venv): fixed in BL4z3es/installer by a separate PR.
