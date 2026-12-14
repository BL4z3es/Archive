"""`archive hook <Event>`: Claude Code hook adapter (ADR-0018, T-127).

Reads the hook's JSON from stdin, forwards it to the daemon, and prints
`additionalContext` for SessionStart and UserPromptSubmit. Stdlib only, so it
starts fast. It never blocks or breaks the host: on any problem it prints
nothing (or only the usage guide) and exits 0.

Sessions: one Archive session per Claude Code session (`session_id`), and one
per subagent (`agent_id`), so two windows in one project and subagents never
replace each other's task. The MCP server cannot see `session_id`, so the
PreToolUse hook adds it to every Archive tool call as `_archive_session`
(`updatedInput`); `archive mcp` removes it and routes the call.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from archive.service.client import ArchiveClient
from archive.service.config import Settings, session_key
from archive.service.guide import GUIDE

HOST = "claude-code"
EVENTS = {
    "SessionStart": "session_start",
    "UserPromptSubmit": "prompt",
    "Stop": "response",
    "SessionEnd": "session_end",
    "SubagentStop": "session_end",  # ends the subagent's own task
}
SESSION_ARG = "_archive_session"  # hidden tool argument, see module docstring
TOOL_PREFIX = "mcp__plugin_archive_"
INJECTS = frozenset({"SessionStart", "UserPromptSubmit"})
MAX_CHARS = 9_500  # Claude Code caps additionalContext at 10,000 characters
TIMEOUT = {
    "SessionStart": 8.0,
    "UserPromptSubmit": 12.0,
    "Stop": 8.0,
    "SessionEnd": 4.0,
    "SubagentStop": 4.0,
}


def claude_key(data: dict[str, Any]) -> str:
    """`claude-code:<session_id>[/agent:<agent_id>]`; without a session id (old hosts,
    tests) the project rule of `config.session_key`."""
    sid = str(data.get("session_id") or "").strip()
    if not sid:
        return session_key(HOST, data.get("cwd"))
    agent = str(data.get("agent_id") or "").strip()
    return f"{HOST}:{sid}" + (f"/agent:{agent}" if agent else "")


def tag_tool_call(data: dict[str, Any], out: TextIO) -> None:
    """PreToolUse: add the session key to an Archive tool call (no daemon needed).

    No permissionDecision: the user's permission rules still apply."""
    name = str(data.get("tool_name", ""))
    args = data.get("tool_input")
    if not name.startswith(TOOL_PREFIX) or not isinstance(args, dict):
        return
    updated = {**args, SESSION_ARG: claude_key(data)}
    payload = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": updated}}
    out.write(json.dumps(payload, ensure_ascii=False))


def _emit(out: TextIO, event: str, text: str) -> None:
    if event in INJECTS and text.strip():
        payload = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
        out.write(json.dumps(payload, ensure_ascii=False))


def handle(event: str, data: dict[str, Any], client: ArchiveClient, out: TextIO) -> None:
    event = (
        event if event in EVENTS or event == "PreToolUse" else str(data.get("hook_event_name", ""))
    )
    if event == "PreToolUse":
        tag_tool_call(data, out)
        return
    name = EVENTS.get(event)
    if name is None:
        return
    payload: dict[str, Any] = {"max_chars": MAX_CHARS}
    if name == "session_start":
        payload["source"] = data.get("source")
    elif name == "prompt":
        payload["prompt"] = data.get("prompt", "")
    elif event == "SubagentStop" and not data.get("agent_id"):
        return
    elif name == "response":
        if data.get("stop_hook_active"):
            return
        payload["text"] = data.get("last_assistant_message") or ""
    health = client.health(timeout=1.0)
    if health is None or not health.get("ready"):
        if name == "session_start":
            if health is None and client.autostart:
                client.spawn()  # loads in the background; later prompts get memory
            _emit(out, event, GUIDE)
        return
    _emit(out, event, client.event(claude_key(data), name, payload, timeout=TIMEOUT[event]))


def run(event: str, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        raw = stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        if not isinstance(data, dict):
            return 0
        handle(event, data, ArchiveClient(Settings.from_env()), stdout)
    except Exception as exc:  # never break the host
        print(f"archive hook {event}: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 0
