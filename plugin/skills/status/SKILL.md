---
name: status
description: Show whether Archive is connected, which server it uses, and whether the server answers. Use when the user runs /archive:status or asks if Archive memory works.
allowed-tools:
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/bin/archive" *)
---

Run `sh "${CLAUDE_PLUGIN_ROOT}/bin/archive" status` and report the result in two or three lines.

- Not connected: suggest `/archive:connect`.
- MCP entry missing: suggest `/archive:connect` again (it re-registers).
- Connected, but no `mcp__archive__*` tools in this session: the session started before connecting; a new session loads them.
- Hook switches: `sh "${CLAUDE_PLUGIN_ROOT}/bin/archive" set <recall|block_local_memory|stop_nudge> <on|off>` (only if the user asks to change one).
