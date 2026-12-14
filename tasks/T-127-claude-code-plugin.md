---
id: T-127
title: Claude Code plugin: MCP connector, hooks that inject Limbo and log turns, skill, marketplace
executor: manager
depends_on: [T-126]
status: review
---
# T-127: Claude Code plugin (ADR-0018, step 2)

## Goal
Install Archive in Claude Code with two commands. Memory is loaded before each prompt without the agent asking, and turns are logged as episodes.

## Read first
`context/decisions/ADR-0018-plugin-core.md`, `tasks/T-126-plugin-core.md`, `archive/service/`.

## Owns
- `plugins/claude-code/` (new), `.claude-plugin/marketplace.json` (new)
- `archive/service/hooks.py`, the `hook` subcommand in `archive/__main__.py`
- `tests/unit/test_hooks.py`

## Hook design
| Event | Action |
|---|---|
| SessionStart | Ensure the daemon is up (no long wait). Inject the usage guide; if the session has a task, inject its context. |
| UserPromptSubmit | Log the prompt (unless `ARCHIVE_LOG_TURNS=0`). Task active: inject STM + Limbo blocks not injected before. No task: one-line reminder to call `task_start`. |
| Stop | Log the last assistant message from the transcript. |
| SessionEnd | Archive the task (`task_end`). |

## Done when
- Hook tests with recorded Claude Code hook input pass; a hook with the daemon down exits 0 fast.
- Session keys of hooks and MCP connector match for one project.
- Manual check by Unal on Windows ARM: plugin installs, Limbo appears in context.

## Facts used (Claude Code docs, read 2026-12-14)
- `additionalContext` (and plain stdout) is capped at 10,000 characters; longer output goes to a file that Claude is not asked to read. The hook sends at most 9,500.
- Stop input carries `last_assistant_message` (no transcript parsing).
- Hooks and plugin stdio MCP servers both get `CLAUDE_PROJECT_DIR`; the MCP server's working directory is not documented. The session key for host `claude-code` uses `CLAUDE_PROJECT_DIR`.
- SessionEnd hooks share a 1.5 s budget unless a per-hook timeout is set (set: 5 s).

## Results (2026-12-14)
- `claude plugin validate ./plugins/claude-code` and `claude plugin validate .` (Claude Code 2.1.346): passed with warnings (no author, no icon; network hosts not declared). The validator lists all four hooks, the MCP server and the skill.
- Headless run, `claude -p ... --plugin-dir plugins/claude-code` (hashing embedder, scratch project): Claude called `task_start` through the plugin's MCP server; Limbo held a skill stored before the run and Claude answered from it; prompt and reply were logged as episodes; SessionEnd archived the task with a `used` edge to the skill; hooks and MCP server used one session key (2 sessions in the daemon: the seeding session and the project).
- Hook process with the daemon down: exits 0 with no output (tests/integration/test_daemon.py).

## Known gaps
- Not run on Windows ARM64 (Unal: manual check). The plugin needs `archive` on PATH.
- Hooks inject nothing while the model loads (first start downloads EmbeddingGemma).
- `network.hosts` not declared in `plugin.json` (format not checked); the daemon reaches 127.0.0.1 and, for the first model download, huggingface.co.
