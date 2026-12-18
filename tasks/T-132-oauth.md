---
id: T-132
title: OAuth 2.1 on the MCP endpoint for Claude Desktop and claude.ai
executor: manager
depends_on: [T-131]
status: review
---
# T-132: OAuth (ADR-0021)

## Goal
Claude Desktop (and claude.ai connectors) connect to Archive by URL and a consent page instead of asking to reconnect forever.

## Read first
`context/decisions/ADR-0021-oauth.md`, `archive/service/daemon.py`.

## Owns
- `archive/service/oauth.py` (new), `archive/service/daemon.py` (auth, routes), `pyproject.toml` (ruff per-file ignore)
- Tests: `tests/integration/test_oauth.py`
- Docs: ADR-0021, `context/API.md` §7.2, `README.md`, `plugin/README.md`

## Done when
- `ruff check`, `ruff format --check` and `pytest -m "not slow"` pass.
- On the VPS, the public discovery URLs answer and Claude Desktop connects.

## Known gaps
- The Caddy routes live in `~/mcp-hub/mcp-hub.caddy` on the VPS (outside this repo).
