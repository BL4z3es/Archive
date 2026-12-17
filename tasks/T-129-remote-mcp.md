---
id: T-129
title: Remote MCP: the daemon serves MCP over Streamable HTTP, no client install
executor: manager
depends_on: [T-126]
status: review
---
# T-129: Remote MCP (ADR-0018 connector, second transport)

## Goal
Connect any MCP host to the hosted daemon by URL. Nothing to install on the client machine.

## Read first
`archive/service/daemon.py`, `archive/service/mcp_server.py`, `context/decisions/ADR-0018-plugin-core.md`.

## Owns
- `archive/service/mcp_http.py` (new), the `/mcp` routes in `archive/service/daemon.py`
- `tests/integration/test_mcp_http.py` (new)
- `plugins/claude-code/README.md` (section "No install: connect by URL")

## Design
| Item | Decision |
|---|---|
| Transport | Streamable HTTP, `POST /mcp`, one JSON response per request; `GET`/`DELETE` answer 405 (allowed by the spec) |
| Dependencies | None: stdlib, in the daemon process (R3 unchanged). The `mcp` extra stays for `archive mcp` (stdio) |
| Auth | The daemon's bearer token; or `/mcp/<token>` for hosts that cannot set headers |
| Sessions | `_archive_session` argument, else `mcp:<Mcp-Session-Id>`, else `mcp:remote` |
| Origin | Local daemon refuses non-local `Origin` (DNS rebinding); hosted daemon relies on the token |
| Protocol versions | Echo 2024-11-05, 2025-03-26, 2025-06-18, 2025-11-25; else 2025-06-18 |

## Done when
- Tests over real HTTP pass (lifecycle, auth, sessions, batch, origin).
- The official `mcp` SDK client (`streamable_http_client`) connects, lists and calls tools.

## Known gaps
- Hooks (Limbo before each prompt, turn logging) still need the local `archive` command. A URL-only client gets tools and the usage guide only.
- UNVERIFIED: the VPS Caddy fragment (in `~/mcp-hub`, not in this repo) forwards `/archive/mcp` to `127.0.0.1:8042/mcp`.
