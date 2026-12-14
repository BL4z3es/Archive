"""Archive as a Hermes Agent memory provider (T-128).

Hermes (NousResearch/hermes-agent) loads one external memory provider, chosen
with `memory.provider: archive` in its config.yaml. This module is found
through the pip entry point `hermes_agent.memory_providers` (pyproject.toml) or
by copying `plugins/hermes/archive/` to `$HERMES_HOME/plugins/archive/`.

It imports `agent.memory_provider.MemoryProvider`, so it only loads inside a
Hermes environment. Interface read from Hermes `main` on 2026-12-14 (see
tasks/T-128-agent-adapters.md). Mapping:

| Hermes call | Archive |
|---|---|
| `initialize(session_id, agent_context=..)` | session `hermes:<id>[/<context>]`; starts it |
| `system_prompt_block()` | the usage guide |
| `prefetch(query)` | `prompt` event, `fresh` (full relevant memory each turn), no logging |
| `sync_turn(user, assistant)` | `turn` event: both logged as episodes |
| `get_tool_schemas()` / `handle_tool_call()` | the daemon's tools; result `{"result": text}` |
| `on_session_end(messages)` | `session_end` (task archived and closed) |
"""

from __future__ import annotations

import json
from contextlib import suppress
from typing import Any

from agent.memory_provider import MemoryProvider  # Hermes

from archive.service.client import ArchiveClient, DaemonUnavailable
from archive.service.guide import GUIDE

PREFETCH_TIMEOUT = 5.0
MAX_CHARS = 9_000


class ArchiveMemoryProvider(MemoryProvider):
    """One instance per Hermes agent (Hermes creates a new provider per agent)."""

    def __init__(self) -> None:
        self._client: ArchiveClient | None = None
        self._key = "hermes:default"

    # --------------------------------------------------------------- required
    @property
    def name(self) -> str:
        return "archive"

    def is_available(self) -> bool:
        return True  # local daemon, no key; started on first use

    def initialize(self, session_id: str, **kwargs: Any) -> None:
        context = str(kwargs.get("agent_context") or "primary")
        self._key = f"hermes:{session_id}" + ("" if context == "primary" else f"/{context}")
        self._client = ArchiveClient()
        with suppress(DaemonUnavailable):
            self._client.ensure(wait=False)

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        try:
            specs = self._c().tools()
        except DaemonUnavailable:
            return []
        return [
            {"name": f["name"], "description": f["description"], "parameters": f["parameters"]}
            for f in (s["function"] for s in specs)
        ]

    # --------------------------------------------------------------- optional
    def system_prompt_block(self) -> str:
        return GUIDE

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        payload = {"prompt": query, "fresh": True, "log": False, "max_chars": MAX_CHARS}
        try:
            return self._c().event(self._key, "prompt", payload, timeout=PREFETCH_TIMEOUT)
        except DaemonUnavailable:
            return ""

    def sync_turn(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
        messages: list[dict[str, Any]] | None = None,
        turn_author: dict[str, Any] | None = None,
    ) -> None:
        turn = {"user": user_content, "assistant": assistant_content}
        with suppress(DaemonUnavailable):
            self._c().event(self._key, "turn", turn, timeout=10)

    def handle_tool_call(self, tool_name: str, args: dict[str, Any], **kwargs: Any) -> str:
        try:
            text = self._c().call(self._key, tool_name, dict(args or {}))
        except DaemonUnavailable as exc:
            text = f"error: Archive daemon unavailable: {exc}"
        return json.dumps({"result": text}, ensure_ascii=False)

    def on_session_end(self, messages: list[dict[str, Any]]) -> None:
        with suppress(DaemonUnavailable):
            self._c().event(self._key, "session_end", {"reason": "end"}, timeout=10)

    def _c(self) -> ArchiveClient:
        if self._client is None:
            self._client = ArchiveClient()
        return self._client


def register(ctx: Any) -> None:
    """Hermes plugin entry point."""
    ctx.register_memory_provider(ArchiveMemoryProvider())
