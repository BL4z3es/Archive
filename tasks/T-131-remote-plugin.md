---
id: T-131
title: Remote-only Claude Code plugin, connect page, hooks, skills and import
executor: manager
depends_on: [T-130]
status: review
---
# T-131: remote-only plugin (ADR-0020)

## Goal
Anyone installs the plugin, runs `/archive:connect`, picks "Connect" (URL + token) or "Install locally" on a page served by the Archive server, and is connected in under a minute. Claude Code then uses Archive instead of local memory files, and `/archive:import` brings a machine's existing memory into Archive.

## Read first
`context/decisions/ADR-0020-remote-plugin.md`, `archive/service/daemon.py`, `archive/service/mcp_http.py`, `archive/code/indexer.py`.

## Owns
- `archive/service/connect.py` (new), `archive/service/daemon.py` (connect routes, `code_index_files`), `archive/service/agent_tools.py` and `guide.py` (`code_index_files`), `archive/code/indexer.py` and `__init__.py` (`index_sources`, `parse_index_files`)
- `plugin/` (new), `.claude-plugin/marketplace.json` (new)
- Tests: `tests/unit/test_connect.py`, `tests/integration/test_plugin.py`
- Docs: ADR-0020, `context/API.md` §7, `README.md`, `CLAUDE.md` (repo map), `pyproject.toml` (ruff per-file ignore)

## Done when
- `ruff check`, `ruff format --check` and `pytest -m "not slow"` pass.
- On the VPS, `https://mcp.nebula-studios.net/archive/connect` serves the page and a pairing completes against the live server.

## Known gaps
- The Caddy route for `/archive/connect*` lives in `~/mcp-hub/mcp-hub.caddy` on the VPS (outside this repo).
- The plugin was exercised on Linux; Windows (Git Bash + `py`) and macOS are untested.
