# ADR-0027: one plugin for every Claude surface

Status: Proposed (Unal asked for it, 2026-12-24)
Date: 2026-12-24
Amends: ADR-0020 items 1 and 2.

## Context

The plugin was installed per machine. claude.ai refuses a plugin with a top-level `bin/` folder, and the MCP entry was only added by a local command, so chat, phone and cloud sessions had nothing.

## Decision

1. The launcher moves from `plugin/bin/` to `plugin/scripts/`.
2. `plugin/.mcp.json` names the hosted server. It signs in with OAuth (ADR-0021); no token is in the repository.
3. Hooks read `ARCHIVE_CLIENT_URL` and `ARCHIVE_CLIENT_TOKEN` when there is no `client.json`. In a cloud session with neither, SessionStart only tells the model to use the Archive tools.

## Consequences

- Hooks still do not run in chat. Recall there depends on the model calling the tools.
- A user of another server sees the bundled server as not connected.
- Old installs need a plugin update.
