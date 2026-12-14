---
id: T-126
title: Plugin core: daemon, agent write tools, MCP connector, Python client, code memos
executor: manager
depends_on: [T-106]
status: in_progress
---
# T-126: Plugin core (ADR-0018, step 1)

## Goal
Make Archive usable by real agents: one local daemon owns the long-term graph and the embedder; every agent session gets its own STM and Limbo; agents read and write memory through tools; any MCP host connects through `archive mcp`; Python agents use `ArchiveClient`; Python code is indexed as one node per function with a memo.

## Read first
`context/decisions/ADR-0018-plugin-core.md`, `context/API.md` §3 to §7, `archive/core.py`, `archive/context/tools.py`.

## Owns
- `archive/service/` (new), `archive/code/` (new)
- `archive/__main__.py` (CLI subcommands), `archive/core.py` (`end_task` only), `archive/limbo/limbo.py` (`block` only)
- `pyproject.toml` (extra `mcp`, console script `archive`)
- `context/API.md` §6 and §7, `context/ARCHITECTURE.md` (module rows, §6), `README.md` (plugin section), `CLAUDE.md` (repo map)
- `tests/unit/test_agent_tools.py`, `tests/unit/test_code_indexer.py`, `tests/unit/test_service_sessions.py`, `tests/integration/test_daemon.py`, `tests/integration/test_mcp_stdio.py`

## Not in scope
Limbo scoring or packing, `TOOL_SPECS`, `LTMTools`, evals, v6 config, branch `2204a`.

## Done when
- Old tests unchanged and green; new tests green; ruff clean.
- Daemon autostarts from a client, survives a restart with the task restored, keeps two sessions apart over one graph.
- An MCP SDK client lists the tools and runs `task_start` -> `memory_remember` -> `ltm_search`.
- Real-embedder numbers (model load, write latency, indexing speed) measured and recorded below.
