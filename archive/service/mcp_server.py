"""`archive mcp`: a stdio MCP server that forwards to the daemon (ADR-0018).

Every MCP host (Claude Code, Claude Desktop, Cursor, Codex, ...) starts this
with a command such as `archive mcp --host cursor`. It starts the daemon if
needed and maps `tools/list` and `tools/call` to `/v1/tools` and `/v1/call`.
A call that carries `_archive_session` (added by the Claude Code PreToolUse
hook) goes to that session; any other call to `--session` or `<host>:<cwd>`.
Needs the optional extra: `pip install "archive-memory[mcp]"`.
"""

from __future__ import annotations

from archive.service.client import ArchiveClient, DaemonUnavailable
from archive.service.config import session_key
from archive.service.guide import GUIDE

SESSION_ARG = "_archive_session"  # see archive.service.hooks


def build_server(client: ArchiveClient, key: str):
    import anyio
    import mcp_types as types
    from mcp.server import Server

    from archive.service.daemon import package_version

    async def list_tools(ctx, params) -> types.ListToolsResult:
        specs = await anyio.to_thread.run_sync(client.tools)
        tools = [
            types.Tool(
                name=f["name"],
                description=f.get("description", ""),
                input_schema=f.get("parameters") or {"type": "object", "properties": {}},
            )
            for f in (s["function"] for s in specs)
        ]
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx, params) -> types.CallToolResult:
        args = dict(params.arguments or {})
        # set by the Claude Code PreToolUse hook: route to that conversation's session
        target = str(args.pop(SESSION_ARG, "") or "").strip() or key
        try:
            text = await anyio.to_thread.run_sync(lambda: client.call(target, params.name, args))
        except DaemonUnavailable as exc:
            text = f"error: Archive daemon unavailable: {exc}"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)],
            is_error=text.startswith("error:"),
        )

    return Server(
        "archive",
        version=package_version(),
        instructions=GUIDE,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def run(host: str = "mcp", session: str | None = None) -> int:
    try:
        import anyio
        import mcp.server.stdio
    except ImportError:
        import sys

        print('archive mcp needs the extra: pip install "archive-memory[mcp]"', file=sys.stderr)
        return 2
    client = ArchiveClient()
    client.ensure(wait=False)  # start loading the model while the host connects
    server = build_server(client, session or session_key(host))

    async def main() -> None:
        async with mcp.server.stdio.stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)
    return 0
