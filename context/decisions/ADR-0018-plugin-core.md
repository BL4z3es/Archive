# ADR-0018: Plugin core: one local daemon, agent write tools, MCP connector, code memos

Status: Accepted (Unal, 2026-12-14); clients, hooks, stdio MCP and adapters superseded by ADR-0019
Date: 2026-12-14

## Context

Archive is a Python library (`archive.core.MemorySystem`). STM and Limbo live in process memory, and the model tools (`archive/context/tools.py`) only read. Real agents (Claude Code, Cursor, Codex, Claude Desktop, Unal's own Python agents, later Hermes and OpenClaw) cannot use it:

| Gap | Why it matters |
|---|---|
| No shared process | Plugin hosts start a new process per hook. Loading EmbeddingGemma per hook costs seconds per prompt. |
| No write path for agents | In benchmarks the harness builds the graph. In a real agent nothing writes nodes. |
| No task signal | Limbo preloads on task start. A real chat has no harness that says "new task". |
| No common protocol | Hosts speak MCP; hooks and other frameworks speak JSON over HTTP or stdin. |

Decisions taken by Unal in the 2026-12-14 session: daemon, agent writes via tools, one graph for everything, code as one node per function with a memo (indexer and agent), official `mcp` package, task starts when the agent calls `task_start`, build steps 1 (core + MCP) and 2 (Claude Code plugin) now, step 3 (Hermes/OpenClaw) later.

## Decision

1. **One daemon per user** (`archive daemon run`, `archive/service/daemon.py`). Stdlib `http.server.ThreadingHTTPServer` on `127.0.0.1`, random port, bearer token. `daemon.json` in `ARCHIVE_HOME` (default `~/.archive`) holds pid, port and token. All store and embedder work runs on one worker thread (the SQLite connection is thread-bound; R6). Clients start it on first use. A lock file stops a second daemon.
2. **One long-term graph** (`ARCHIVE_HOME/memory.sqlite3`, `SQLiteLTM`, R2) for all agents and projects. **One `MemorySystem` per session** over that shared store and embedder, so each agent session has its own STM and Limbo. Session key: `ARCHIVE_SESSION`, else `<host>:<cwd>`. STM is saved to `ARCHIVE_HOME/sessions/` after each change and restored when the daemon restarts.
3. **Agent tools** (`archive/service/agent_tools.py`): the five read tools unchanged (delegated to `LTMTools.call`), plus write tools (`memory_remember`, `memory_relate`, `memory_revise`), task tools (`task_start`, `step_add`, `step_focus`, `step_done`, `task_note`, `task_context`, `task_end`) and code tools (`code_index`, `code_memo`). `memory_remember` reuses a node with the same folded label (R10) and kind instead of making a duplicate. `TOOL_SPECS` and `LTMTools` are not changed: the evals use them.
4. **Daemon HTTP API** (API.md §7): `GET /v1/health`, `GET /v1/tools`, `POST /v1/call`, `POST /v1/hook/{event}`, `POST /v1/shutdown`. Every host adapter is a thin client of this API.
5. **MCP connector** (`archive mcp`, `archive/service/mcp_server.py`): a stdio MCP server built on the official `mcp` package that forwards `tools/list` and `tools/call` to the daemon. New optional extra `mcp` (R3). Only the connector imports `mcp`; the daemon and hooks use the stdlib.
6. **Code memos** (`archive/code/indexer.py`, stdlib `ast`): one `entity` node per Python file, class and function (`attrs.type`), id `code:<repo>:<path>:<qualname>`, text = signature + first docstring paragraph + memo. No file contents. Edges `defined in`, `method of`, `calls`. Re-index revises changed code (new version, R4), keeps the memo and sets `memo_stale`; removed code gets `removed: true`, never deleted. `code_memo` lets the agent write a memo for any language (node created if missing).
7. **Additive API changes** (R1): `MemorySystem.end_task()` (archive the task node and clear STM and Limbo) and `Limbo.block(node_id)` (the rendered block of a loaded node, for delta injection). No existing signature changes. `archive/contracts.py` unchanged.
8. **Claude Code plugin** (`plugins/claude-code/`, repo-root `.claude-plugin/marketplace.json`): MCP connector + hooks (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Stop`, `SubagentStop`, `SessionEnd`) + skills `archive-memory` and `status`. One Archive session per Claude Code conversation and per subagent: hooks key on `session_id` / `agent_id`; since an MCP server cannot see them, the PreToolUse hook adds the key to each Archive tool call (`_archive_session`, via `updatedInput`, no permission decision). Keying on the project folder (first version) let two windows in one project, or a subagent, replace each other's task. `UserPromptSubmit` injects STM and only the Limbo blocks not yet injected in this session (injected text stays in the transcript). Hooks never block the host: on any error they print nothing and exit 0.
9. **Data location**: memory lives in `ARCHIVE_HOME`, outside the repository (R12 holds). For plugin use, ADR-0010's "do not store real personal data in a memory file" no longer applies to `ARCHIVE_HOME`; it still applies to anything committed. Turn logging can be turned off (`ARCHIVE_LOG_TURNS=0`).

### R3 check (2026-12-14)

`pip download --only-binary=:all: --platform win_arm64 --python-version <v> mcp` resolved `mcp-2.3.0` with 28 packages for Python 3.11, 3.12 and 3.13. Native packages, all with win-arm64 wheels: `pydantic_core-2.50.5`, `rpds_py-2026.9.1`, `cffi-2.1.1`, `cryptography-51.0.1` (abi3). Everything else is pure Python. `anyio` (pure Python, `anyio-4.16.0-py3-none-any` in the same tree) is imported directly by `archive mcp` and its test, so it is declared in extras `mcp` and `dev` (2026-12-14; CI failed on PR #10 because it was not).

### Amendment (2026-12-14, after live tests in Claude Code 2.1.346)

Headless runs with EmbeddingGemma and a normal coding prompt that did not mention memory showed: Claude Code never called `task_start`, never searched, and never wrote memory, even with the guide and a reminder injected. Changes:

10. **Recall without a task**: when no task is active, the `prompt` event searches long-term memory with the prompt text (vector hits with cosine >= 0.4, lexical hits with cosine >= 0.25, RRF, 5 at most, each once per session) and injects them. Thresholds set from a few Gemma examples, not tuned on a benchmark. Limbo is unchanged; this path is outside the eval harness. After it: Claude followed a stored project rule it had not been told about.
11. **End-of-turn memory check** (Claude Code Stop hook, `ARCHIVE_STOP_NUDGE`): if files were edited in the turn and no memory was written, the stop is blocked once with a short instruction to save lasting knowledge (`memory_remember`, `code_memo`). After it: Claude wrote a useful code memo and did not duplicate a known rule.
12. **Sessions**: one per Claude Code conversation and per subagent (decision 8). A conversation that ends is archived but kept for `--resume` (new `MemorySystem.archive_task()`, additive); `/clear`, logout and subagent stop close it. Hosts without hooks keep `<host>:<cwd>`; a second window uses `archive mcp --session`.
13. **Daemon**: `code_index` parses off the worker and queues store work in steps, so other agents' calls run between them; a client restarts a daemon running older code (`build` in health); prompt hooks restart a stopped daemon; Claude Code re-indexes an edited Python file when its folder was indexed (PostToolUse).
14. **Secrets**: secret-shaped values are replaced by `[REDACTED:<kind>]` before any write (`archive/service/redact.py`). This narrows, does not remove, the R4 risk.
15. **Adapters** (T-128): Hermes (`archive.integrations.hermes`, entry point `hermes_agent.memory_providers`) and OpenClaw (`plugins/openclaw/`). Both inject full relevant memory every turn (`fresh`), because their injected context may last one turn only. Not run inside real Hermes or OpenClaw.

Still not decided by design: whether agents start tasks on their own. Without a task, memory arrives through recall, not Limbo.

## Consequences

- Retrieval (Limbo scoring, packing, search, embedder) is unchanged: no eval gate (R11), v6 numbers stand. The plugin produces no benchmark number; its research value is real usage, kept in episodes and the access log (R4).
- Memory quality depends on the agent calling the write tools well. Not measured.
- Code nodes enter the same graph and can compete for Limbo budget on non-code tasks. UNVERIFIED; a follow-up eval is proposed on the board.
- Secrets typed into a logged turn stay forever (R4). No scrubber in this phase.
- One daemon is a single point of failure for all agents on the machine; hooks degrade to no-ops when it is down.

## Alternatives rejected

| Option | Why not |
|---|---|
| Each agent starts its own Archive | Model loads per agent and per hook (seconds per prompt), concurrent SQLite writers |
| Library only | Claude Code, Cursor and Hermes cannot import Python |
| Stdlib-only MCP server | Unal chose the official package; protocol changes are its maintainers' work |
| LLM extractor that writes nodes from chat logs | Needs a paid endpoint per turn; Unal chose agent-written memory |
| New `NodeKind.CODE` | Contract change for no retrieval gain; `attrs.type` is enough |
