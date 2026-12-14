"""`archive mcp` with the official MCP client over stdio (ADR-0018)."""

import os
import sys

import pytest

pytest.importorskip("mcp")  # optional extra `mcp`: skip, never fail, without it
pytest.importorskip("anyio")

import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from archive.service.client import ArchiveClient
from archive.service.config import Settings


def test_mcp_round_trip(tmp_path):
    home = tmp_path / "home"
    env = {**os.environ, "ARCHIVE_HOME": str(home), "ARCHIVE_EMBEDDER": "hashing"}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "archive", "mcp", "--session", "mcp-test"], env=env
    )

    async def main():
        async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
            init = await s.initialize()
            assert "long-term memory" in (init.instructions or "")
            names = {t.name for t in (await s.list_tools()).tools}
            assert {"task_start", "memory_remember", "ltm_search", "code_memo"} <= names
            r = await s.call_tool("task_start", {"title": "Fix flaky CI"})
            assert r.content[0].text.startswith("ok: task")
            r = await s.call_tool(
                "memory_remember", {"label": "CI runner", "text": "windows-11-arm", "kind": "fact"}
            )
            assert r.content[0].text.startswith("ok: remembered") and not r.is_error
            r = await s.call_tool("ltm_search", {"query": "CI runner"})
            assert "windows-11-arm" in r.content[0].text
            r = await s.call_tool("memory_remember", {"label": ""})
            assert r.is_error
            # a call tagged by the Claude Code PreToolUse hook goes to its own session
            r = await s.call_tool(
                "task_start", {"title": "Subagent work", "_archive_session": "cc:abc/agent:a1"}
            )
            assert r.content[0].text.startswith("ok: task")
            r = await s.call_tool("task_context", {})
            assert "Task: Fix flaky CI" in r.content[0].text
            r = await s.call_tool("task_context", {"_archive_session": "cc:abc/agent:a1"})
            assert "Task: Subagent work" in r.content[0].text

    try:
        anyio.run(main)
    finally:
        ArchiveClient(Settings(home=home), autostart=False).shutdown()
