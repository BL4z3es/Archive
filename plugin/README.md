# Archive plugin for Claude Code

Makes an [Archive](https://github.com/BL4z3es/Archive) server Claude Code's memory: one long-term memory shared by all your sessions, machines and agents, instead of local memory files.

## Install and connect (about a minute)

```bash
claude plugin marketplace add BL4z3es/Archive
claude plugin install archive@archive
```

Start Claude Code and run `/archive:connect`. It opens a page with two choices:

- **Connect to a server**: paste the server URL (for example `https://mcp.nebula-studios.net/archive/mcp`) and its token.
- **Install locally**: the plugin installs Archive on your machine, runs it on 127.0.0.1 and connects to it (a few minutes the first time: it downloads the embedding model).

The plugin checks the server, saves the settings in `~/.archive/client.json` and adds the `archive` MCP server to Claude Code. Start a new session and it is live.

Without a browser: `/archive:connect --url <URL> --token <TOKEN>` or `/archive:connect --local`.

Needs Python 3.9+ on the machine (3.11+ for a local install). On Windows, Claude Code runs the plugin through Git Bash, and Python from python.org (the `py` launcher) works.

## Every Claude surface

Install on the account, not on one machine: claude.ai, Customize, Plugins, add the marketplace `BL4z3es/Archive`, add `archive`. Then connect the `archive` server and paste an Archive token on the page that opens. The plugin then syncs to Claude Code (CLI and cloud sessions), Desktop, Cowork, web chat and the phone apps. Remove a copy installed with `claude plugin install` first.

| Surface | Tools and skills | Hooks (automatic recall) |
|---|---|---|
| Claude Code on your machine | yes | yes, after `/archive:connect` |
| Claude Code cloud session | yes | only with the two settings below |
| Cowork | yes | run, but need the settings below or a local connect |
| Chat: web, desktop, phone | yes | no, claude.ai ignores hooks in chat |

For hooks in cloud sessions: set the environment variable `ARCHIVE_CLIENT_URL` to your `/mcp` URL, and save the Archive token as a network secret (Bearer) for that host.

The bundled server URL in `.mcp.json` is this project's own server. With another server, connect it with `/archive:connect` and leave the bundled one unconnected.

## Updating

Claude Code does not refresh third-party marketplaces by itself. The plugin checks once a day and tells you at session start when a new version is out. To update:

```bash
claude plugin marketplace update archive
claude plugin update archive@archive
```

Then restart Claude Code.

## Claude Desktop

Desktop signs in with OAuth instead of a header: when it asks to connect or reconnect Archive, approve on the page that opens by pasting the Archive token. For the Chat tab, add a custom connector (Settings, Connectors) with the URL `https://mcp.nebula-studios.net/archive/mcp`.

## What it does

| Part | What |
|---|---|
| MCP server `archive` | all Archive tools (`ltm_search`, `memory_remember`, `task_start`, `code_memo`, ...) |
| SessionStart hook | tells the model to use Archive, shows memory about the current project; starts the local server in local mode |
| UserPromptSubmit hook | searches Archive for each prompt and shows up to 3 new relevant memories |
| PreToolUse hook | blocks writes to `~/.claude/projects/*/memory/` and points to `memory_remember` |
| Stop hook | after a turn with real work and nothing saved, asks once whether something is worth saving |
| Skills | `memory`, `tasks`, `code`, `conversations` (how to use Archive well), `connect`, `status`, `disconnect`, `import` |

`/archive:import` brings existing memory into Archive: local memory files, CLAUDE.md files, past Claude Code sessions, repositories (Python ones are indexed), and a claude.ai data export if you give its path. It is incremental: run it again later and only new material is processed.

**Conversations and files** (0.3.0, needs a server from 2026-12-23 or later): ask Claude to remember a conversation or a document. `sh ~/.claude/plugins/.../scripts/archive add report.pdf --note "..."` sends PDF, Word and text files up to 3 MB; their text becomes searchable, the original is not kept.

Switch a hook off: `sh ~/.claude/plugins/.../scripts/archive set recall off` (or ask Claude: "turn off Archive recall"). Keys: `recall`, `block_local_memory`, `stop_nudge`.
