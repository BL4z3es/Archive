"""`archive hook <Event>`: Claude Code hook adapter (ADR-0018, T-127).

Reads the hook's JSON from stdin, forwards it to the daemon, and prints
`additionalContext` for SessionStart and UserPromptSubmit. Stdlib only, so it
starts fast. It never blocks or breaks the host: on any problem it prints
nothing (or only the usage guide) and exits 0.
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
}
INJECTS = frozenset({"SessionStart", "UserPromptSubmit"})
MAX_CHARS = 9_500  # Claude Code caps additionalContext at 10,000 characters
TIMEOUT = {"SessionStart": 8.0, "UserPromptSubmit": 12.0, "Stop": 8.0, "SessionEnd": 4.0}


def _emit(out: TextIO, event: str, text: str) -> None:
    if event in INJECTS and text.strip():
        payload = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
        out.write(json.dumps(payload, ensure_ascii=False))


def handle(event: str, data: dict[str, Any], client: ArchiveClient, out: TextIO) -> None:
    event = event if event in EVENTS else str(data.get("hook_event_name", ""))
    name = EVENTS.get(event)
    if name is None:
        return
    payload: dict[str, Any] = {"max_chars": MAX_CHARS}
    if name == "session_start":
        payload["source"] = data.get("source")
    elif name == "prompt":
        payload["prompt"] = data.get("prompt", "")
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
    key = session_key(HOST, data.get("cwd"))
    _emit(out, event, client.event(key, name, payload, timeout=TIMEOUT[event]))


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
