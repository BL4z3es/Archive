# ADR-0019: Archive is a hosted MCP service only

Status: Accepted (Unal, 2026-12-18)
Date: 2026-12-18
Amended by: ADR-0026 (item 2: a token per client)
Supersedes: ADR-0018 items 5 (stdio MCP connector), 8 (Claude Code plugin), the hook events and 15 (Hermes, OpenClaw adapters). Items on agent tools, sessions, code memos and the single worker thread stay.

## Context

ADR-0018 shipped Archive as a plugin: a local daemon per user, a stdio `archive mcp` per host, Claude Code hooks that injected Limbo before each prompt, and Hermes and OpenClaw adapters over the `/v1` HTTP API. Since then Archive runs hosted on one server (PR #11, #12) and serves MCP over Streamable HTTP itself (T-129, PR #13). Every client needed `pip install`, environment variables and a plugin, while a URL and a bearer token now cover every MCP host.

## Decision

1. Archive is one MCP service: `archive serve` (alias `archive daemon run`) listens on 127.0.0.1 and answers MCP on `POST /mcp`. A reverse proxy serves it publicly (`https://mcp.nebula-studios.net/archive/mcp`).
2. Auth is one fixed bearer token (`ARCHIVE_TOKEN`), as `Authorization: Bearer <token>` or, for hosts that cannot send headers, as `/mcp/<token>`.
3. The only other route is `GET /v1/health` (token required), for deploy checks. `/v1/tools`, `/v1/call`, `/v1/hook/*` and `/v1/shutdown` are removed.
4. Removed: `plugins/` (Claude Code, Hermes, OpenClaw), `.claude-plugin/`, `archive.service.client`, `archive.service.hooks`, `archive.service.mcp_server` (stdio), `archive.integrations`, the `mcp` extra, the CLI commands `mcp`, `hook`, `call`, `index` and `daemon start|stop|status`, the settings `ARCHIVE_URL`, `ARCHIVE_SESSION`, `ARCHIVE_LOG_TURNS`, `ARCHIVE_STOP_NUDGE`, and the host-event code in `AgentTools` (prompt recall, turn logging, end-of-turn check).
5. Session = MCP session: `mcp:<Mcp-Session-Id>`, else `mcp:remote`. The graph is shared by all sessions.

## Consequences

- Clients install nothing: `claude mcp add --transport http archive <url> --header "Authorization: Bearer <token>"`, or the same URL and header in any MCP host.
- Memory is no longer pushed into the prompt. The agent pulls it with tools, as the MCP `instructions` (`GUIDE`) tell it to. Turns are not logged as episodes.
- `code_index` reads paths on the server, so it indexes only repositories checked out there. `code_memo` works from anywhere.
- No new dependencies: the MCP server is stdlib (R3).
- The research code (store, STM, Limbo, evals) and the `2204a` branch are untouched.

## Alternatives rejected

- Keep the plugins next to the service: two ways to connect, each with its own failure modes, and the hooks need a local install, which is what this change removes.
- The official `mcp` SDK server (Starlette and uvicorn): more dependencies for the same JSON-over-HTTP exchange that `mcp_http` already does in about 130 lines.
