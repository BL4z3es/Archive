---
name: disconnect
description: Disconnect Claude Code from Archive (removes the MCP entry and saved token; local data is kept). Use only when the user runs /archive:disconnect or explicitly asks to disconnect Archive.
disable-model-invocation: true
allowed-tools:
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive" *)
---

Run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive" disconnect` and report the result in one line. Memory on the server is not touched.
