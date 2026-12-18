---
id: T-133
title: MCP replies with real chunked framing
executor: manager
depends_on: [T-131]
status: review
---
# T-133: chunked MCP replies

## Goal
Claude Code connects through Norton's HTTPS scanning on Unal's Windows PC.

## Context
The server sent `Content-Length` replies (checked over HTTP/1.1 and HTTP/2 from the VPS). On the PC they arrived as `Transfer-Encoding: chunked` with no chunk framing, so Claude Code failed with InvalidHTTPResponse. A reply that was chunked at the source (httpbin) came through the same Norton intact.

## Owns
`archive/service/daemon.py` (`_write_chunked`), `tests/integration/test_mcp_http.py`, `context/API.md` §7.2.

## Done when
- `ruff`, `pytest -m "not slow"` pass; through Caddy the reply is valid chunked.
- Claude Code on the PC lists the Archive tools (needs Unal's check).

## Known gaps
Unproven that Norton passes origin-chunked replies for this server; if not, the fallback is a Norton exclusion for mcp.nebula-studios.net.
