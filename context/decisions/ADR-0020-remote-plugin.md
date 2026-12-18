# ADR-0020: a remote-only Claude Code plugin on top of the MCP service

Status: Proposed (Unal asked for it, 2026-12-18)
Date: 2026-12-18
Amends: ADR-0019 items 3 and 4 (routes; no plugin). The service stays MCP-only for agents.

## Context

ADR-0019 made Archive one hosted MCP endpoint. Connecting still meant copying a long `claude mcp add` command with a token, and nothing told the model to prefer Archive over Claude Code's local memory files, so they kept growing next to it. Unal wants a plugin again, built from scratch, that is remote-only, connects in under a minute through a page on the server ("Install locally" or "Connect" with URL and token), hooks Claude Code into Archive as far as possible, and imports a machine's existing memory.

## Decision

1. **The plugin is a thin client.** `plugin/` (marketplace `.claude-plugin/marketplace.json`, install `claude plugin install archive@archive`) has no Archive code: one stdlib Python 3.9+ file (`plugin/lib/archive_plugin.py`) behind a POSIX `sh` launcher (Git Bash on Windows). It talks to the server only through MCP `tools/call` and the connect routes below.
2. **MCP stays native.** On connect the plugin runs `claude mcp add --transport http --scope user archive <url> --header "Authorization: Bearer <token>"`; it prints the command if `claude` is not on PATH. No stdio bridge: no runtime is needed for the tools, and the same entry works for any MCP host. A new session loads the tools.
3. **Pairing through a connect page** (`archive.service.connect`, served by the daemon without auth under `/connect`; Caddy forwards `/archive/connect*`): the plugin asks for a pairing code (`POST /connect/new` returns a code to show and a secret to keep), opens `/connect?code=...`, and polls with the secret. The page offers **Connect to a server** (URL prefilled with this server, token) or **Install locally**. The plugin receives the choice, checks it (`tools/list` must contain `memory_remember`), saves `~/.archive/client.json` (mode 600), registers the MCP entry and reports back; the page shows the result, or the error so the person can fix the token. Pairings live in memory for 15 minutes (at most 500); the token is handed out once and then dropped; nothing is logged.
4. **Install locally** creates `~/.archive/local/env`, installs `archive-memory[embed]` from the GitHub zip of `main` (no git needed; falls back to the light install with the hashing embedder when no wheel exists), runs `archive serve` on a free port from 8742 with a random token, and connects to `http://127.0.0.1:<port>/mcp`. The SessionStart hook restarts it when it is down.
5. **Hooks** (all fail open, never block Claude Code on an error):
   - SessionStart: a short primer (use Archive, not local memory files) plus `ltm_search` on the project name; if not connected, a one-line hint to run `/archive:connect`.
   - UserPromptSubmit: `ltm_search` on the prompt, at most 3 hits not yet shown in this conversation (state in `~/.archive/recall/`), 3 s timeout.
   - PreToolUse (Write, Edit, MultiEdit, NotebookEdit): denies writes under `~/.claude/projects/*/memory/` and points to `memory_remember`.
   - Stop: after a turn with real work (3+ edits, or Bash in bulk) and no Archive write, asks once to save what is worth keeping.
   Each can be switched off (`archive set recall|block_local_memory|stop_nudge off`).
6. **Skills**: `memory`, `tasks`, `code` (model-invoked usage guides) and `connect`, `status`, `disconnect`, `import` (user commands, `/archive:<name>`).
7. **Import** (`/archive:import`): `archive import scan` digests local memory files, CLAUDE.md files, Claude Code transcripts (prompts, results, files changed; secrets redacted), git repositories (remote, languages, README start) and an optional claude.ai export into ~40 KB chunks plus a manifest. The skill turns them into deduplicated nodes with a stated budget (one idea per node, under ~80 words, ~1 entity + 5 to 20 facts per project), fans chunks out to subagents, indexes Python repos and records what was imported (`archive import mark`), so re-runs are incremental.
8. **New MCP tool `code_index_files(repo, files[{path, source}])`**: the server cannot read client machines, so the plugin sends a repo's Python files (at most 200 files and 3 MiB per call). It shares `index_sources` with `code_index`; a client sending batches cannot report deleted files, so only definitions gone from a sent file are marked removed.

## Consequences

- Connecting is: install the plugin, `/archive:connect`, pick on the page, new session. No env vars, no copied tokens.
- Prompt recall and the end-of-turn check are back, but client-side and over MCP: the server still has no hook or `/v1` client API.
- `/connect` is public; a pairing code is short-lived and the poll secret never reaches the browser. Someone who sees a live pairing link could submit their own server first; the person sees the server URL on the page and in Claude Code.
- The plugin needs Python 3.9+ on the client (3.11+ for a local install). Without Python the hooks do nothing and connect prints how to install it.
- Hook searches run in the shared default session `mcp:remote`, not the agent's MCP session (a hook cannot learn Claude Code's `Mcp-Session-Id`); they only read.

## Alternatives rejected

- A stdio bridge as the plugin's MCP server (tools appear without a new session): needs a Python process for every tool call and a `python` that Claude Code can spawn directly, which Windows does not guarantee.
- `userConfig` prompts in `plugin.json`: no page, no local-install choice, and values cannot be checked before saving.
- A loopback redirect (`http://127.0.0.1:<port>/callback`) instead of polling: fails when Claude Code runs over SSH while the browser is on a laptop.
