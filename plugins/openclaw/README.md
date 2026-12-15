# Archive memory plugin for OpenClaw

Makes Archive the memory plugin of OpenClaw: one long-term graph shared with all your other agents, memory added before each prompt, every turn logged, and the Archive tools.

## Install

1. Install Archive so the `archive` command is on PATH:

   ```bash
   pip install "archive-memory[embed] @ git+https://github.com/BL4z3es/Archive"
   ```

2. Install this folder as a plugin and select it for the memory slot:

   ```bash
   openclaw plugins install ./plugins/openclaw
   openclaw plugins enable archive-memory
   ```

   Then set `plugins.slots.memory` to `archive-memory` in the OpenClaw config.

## What it does

| OpenClaw | Archive |
|---|---|
| `before_prompt_build` | Returns `prependContext`: task memory if a task is active, else a search of long-term memory |
| `agent_end` | Logs the last user message and the reply as episodes |
| `session_end` | Archives and closes the task |
| Tools (17, listed in `openclaw.plugin.json`) | `task_start`, `memory_remember`, `ltm_search`, `code_memo`, ... |

One Archive session per OpenClaw session key. Config (`plugins.entries.archive-memory.config`): `archiveHome`, `autoRecall` (default true), `logTurns` (default true). The manifest asks for `conversationAccess: ["read"]` (needed for the prompt and turn hooks).

Interface read from OpenClaw `main` on 2026-12-14. Not run inside a real OpenClaw yet (it needs Node 24+): tested with a fake plugin `api` against a real daemon (tests/integration/test_adapters.py). Unverified: the exact `plugins.slots.memory` config syntax, and whether a plain default-export object is accepted where the docs use `definePluginEntry(...)`.
