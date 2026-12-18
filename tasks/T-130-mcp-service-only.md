---
id: T-130
title: Archive as a hosted MCP service only: remove plugins, clients and hooks
executor: manager
depends_on: [T-129]
status: review
---
# T-130: MCP service only (ADR-0019)

## Goal
Archive stops being a plugin. Agents connect to one hosted MCP endpoint with a bearer token. Nothing is installed on client machines.

## Read first
`context/decisions/ADR-0019-mcp-service-only.md`, `archive/service/daemon.py`, `archive/service/mcp_http.py`.

## Owns
- Removal: `plugins/`, `.claude-plugin/`, `archive/integrations/`, `archive/service/{client,hooks,mcp_server}.py`, their tests
- `archive/service/daemon.py` (routes), `mcp_http.py` (session routing), `config.py`, `agent_tools.py` (host events), `sessions.py` (turn state), `guide.py`, `archive/__main__.py`
- `main.py`, `pyproject.toml`, `requirements.txt`, `deploy/archive.service`, `deploy/easy-deploy.conf`, `.github/workflows/check.yml`
- Docs: `README.md`, `CLAUDE.md` (repo map), `context/API.md` §7, `context/ARCHITECTURE.md`, ADR-0019

## Done when
- `ruff check`, `ruff format --check` and `pytest -m "not slow"` pass.
- On the VPS, `https://mcp.nebula-studios.net/archive/mcp` answers `initialize` and `tools/list` with the bearer token, and 401 without it.

## Known gaps
- The Caddy route for `/archive/mcp` lives in `~/mcp-hub/mcp-hub.caddy` on the VPS (outside this repo), installed by its owner with sudo.
