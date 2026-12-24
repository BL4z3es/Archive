"""MCP over Streamable HTTP: the only way to use Archive (T-129, ADR-0019).

Any MCP host connects by URL; nothing is installed on the client machine:

    claude mcp add --transport http archive https://HOST/archive/mcp \\
        --header "Authorization: Bearer $ARCHIVE_TOKEN"

Stdlib only, no `mcp` package: the daemon answers JSON-RPC on `POST /mcp` with
one JSON response per request (the spec allows a server to answer without SSE).
`GET /mcp` is 405: the server sends no requests or notifications of its own.

| Route | Auth |
|---|---|
| `POST /mcp` | `Authorization: Bearer <token>`: `ARCHIVE_TOKEN` or a client's own (ADR-0026) |
| `POST /mcp/<token>` | token in the path, for hosts without headers (shows in logs) |

Session routing (one Archive session = one task and Limbo; the graph is shared):
`mcp:<Mcp-Session-Id>` (the id this server gives at `initialize`), else `mcp:remote`;
for a client other than `owner`: `mcp:<client>:<Mcp-Session-Id>` or `mcp:<client>:remote`.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from typing import Any

from archive.service.clients import OWNER, Client
from archive.service.guide import GUIDE

DEFAULT_SESSION = "mcp:remote"
LATEST = "2025-06-18"
SUPPORTED = frozenset({"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"})

# JSON-RPC error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


def _error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _result(rid: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def mcp_tools(specs: list[dict]) -> list[dict[str, Any]]:
    """OpenAI function specs (`Engine.specs`) as MCP tool definitions."""
    out = []
    for f in (s["function"] for s in specs):
        out.append({
            "name": f["name"],
            "description": f.get("description", ""),
            "inputSchema": f.get("parameters") or {"type": "object", "properties": {}},
        })  # fmt: skip
    return out


class McpHandler:
    """Answers one JSON-RPC message. Transport-free, so tests need no HTTP."""

    def __init__(
        self,
        specs: Callable[[], list[dict]],
        call: Callable[[str, str, dict, Client], str],
        version: str,
    ) -> None:
        self._specs = specs
        self._call = call
        self._version = version

    def handle(
        self, msg: Any, mcp_session: str | None, client: Client = OWNER
    ) -> tuple[dict | None, str | None]:
        """Return (response or None for a notification, new Mcp-Session-Id or None)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(None, INVALID_REQUEST, "not a JSON-RPC 2.0 message"), None
        method = msg.get("method")
        rid = msg.get("id")
        if not isinstance(method, str):
            return None, None  # a response from the client: this server sends no requests
        if "id" not in msg:
            return None, None  # notification (initialized, cancelled, ...)
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            return _error(rid, INVALID_PARAMS, "params must be an object"), None
        if method == "initialize":
            asked = params.get("protocolVersion")
            new_id = secrets.token_hex(16)
            return _result(rid, {
                "protocolVersion": asked if asked in SUPPORTED else LATEST,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "archive", "version": self._version},
                "instructions": "\n".join(x for x in (GUIDE, client.describe()) if x),
            }), new_id  # fmt: skip
        if method == "ping":
            return _result(rid, {}), None
        if method == "tools/list":
            specs = [s for s in self._specs() if client.offers(s["function"]["name"])]
            return _result(rid, {"tools": mcp_tools(specs)}), None
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or not name:
                return _error(rid, INVALID_PARAMS, "tools/call needs a name"), None
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                return _error(rid, INVALID_PARAMS, "arguments must be an object"), None
            target = f"mcp:{mcp_session}" if mcp_session else DEFAULT_SESSION
            text = self._call(client.session(target), name, dict(args), client)
            return _result(rid, {
                "content": [{"type": "text", "text": text}],
                "isError": text.startswith("error:"),
            }), None  # fmt: skip
        if method in ("resources/list", "prompts/list"):
            key = method.split("/")[0]
            return _result(rid, {key: []}), None
        return _error(rid, METHOD_NOT_FOUND, f"method not found: {method}"), None

    def handle_body(
        self, body: Any, mcp_session: str | None, client: Client = OWNER
    ) -> tuple[Any | None, str | None]:
        """One message or a batch (protocol 2025-03-26). None: nothing to send (202)."""
        if isinstance(body, list):
            if not body:
                return _error(None, INVALID_REQUEST, "empty batch"), None
            out, new_id = [], None
            for m in body:
                r, nid = self.handle(m, mcp_session, client)
                new_id = new_id or nid
                if r is not None:
                    out.append(r)
            return (out or None), new_id
        return self.handle(body, mcp_session, client)
