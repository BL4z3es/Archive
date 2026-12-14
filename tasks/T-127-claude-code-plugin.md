---
id: T-127
title: Claude Code plugin: MCP connector, hooks that inject Limbo and log turns, skill, marketplace
executor: manager
depends_on: [T-126]
status: in_progress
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
