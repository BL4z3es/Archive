---
id: T-128
title: Hermes and OpenClaw adapters over the daemon API
executor: manager
depends_on: [T-126]
status: review
---
# T-128: Hermes and OpenClaw adapters (ADR-0018, step 3)

## Goal
Thin adapters that make Archive the memory provider of Hermes and OpenClaw, as clients of the daemon HTTP API (API.md §7).

## Owns
`archive/integrations/` (Hermes provider), `plugins/hermes/`, `plugins/openclaw/`, `pyproject.toml` (entry point `hermes_agent.memory_providers`), `tests/integration/test_adapters.py`, `tests/integration/openclaw_harness.mjs`.

## Interfaces (read 2026-12-14 from the projects' `main` branches and docs)

### Hermes (NousResearch/hermes-agent)
- `agent/memory_provider.py`: `class MemoryProvider(ABC)`. Abstract: `name` (property), `is_available()`, `initialize(session_id, **kwargs)` (kwargs include `hermes_home`, `platform`, `agent_context` = primary | subagent | cron | flush), `get_tool_schemas()` (OpenAI function schemas without the `type` wrapper). Optional: `system_prompt_block()`, `prefetch(query, *, session_id)`, `sync_turn(user_content, assistant_content, *, session_id, messages, turn_author)`, `handle_tool_call(tool_name, args, **kwargs)` (returns a JSON string), `on_session_end(messages)`, and others.
- Discovery: bundled `plugins/memory/<name>/`, `$HERMES_HOME/plugins/<name>/`, or pip entry point group `hermes_agent.memory_providers`; `register(ctx)` calls `ctx.register_memory_provider(...)`. Selected by `memory.provider` in config.yaml; one external provider at a time.

### OpenClaw (openclaw/openclaw)
- Manifest `openclaw.plugin.json`: `id`, `configSchema` required; memory plugins set `kind: "memory"` and list their tools in `contracts.tools`; non-bundled plugins need conversation access for prompt and turn hooks (`contracts.conversationAccess`).
- Entry: default export `{id, name, description, kind, configSchema, register(api)}` (the docs wrap it in `definePluginEntry`). `api.registerTool(factory(ctx) -> {name, description, parameters, execute(id, params)}, {names})`; `execute` returns `{content: [{type: "text", text}], details}`. Hooks: `before_prompt_build(event{prompt}, ctx)` returns `{prependContext}`; `agent_end(event{messages, success}, ctx)`; `session_end`. Slot: `plugins.slots.memory`. Node 24.16+.

## Mapping
| | Hermes | OpenClaw |
|---|---|---|
| Session key | `hermes:<session_id>[/<agent_context>]` | `openclaw:<ctx.sessionKey>` |
| Memory before a turn | `prefetch` -> `prompt` event, `fresh`, no logging | `before_prompt_build` -> `prompt` event, `fresh`, no logging -> `prependContext` |
| Turn logging | `sync_turn` -> `turn` event | `agent_end` -> last user message and replies -> `turn` event |
| Tools | `get_tool_schemas` / `handle_tool_call` -> `/v1/tools`, `/v1/call` | 17 tools from `tools.json` (test keeps it equal to the daemon's) |
| End | `on_session_end` -> `session_end` (`end`) | `session_end` -> `session_end` (`end`) |

`fresh`: both hosts may keep injected context for one turn only (not documented either way), so every turn gets all relevant memory, not only new memory.

## Results (2026-12-14)
`tests/integration/test_adapters.py` against a real daemon (hashing embedder): 4 passed.
- Hermes: provider registered through `register(ctx)`, subclass of a stand-in `MemoryProvider` with the abstract methods above; tools listed and called; prefetch returns memory on two turns in a row; `sync_turn` logs both sides, prefetch logs nothing; a `subagent` context has its own task; `on_session_end` closes the task. The drop-in folder `plugins/hermes/archive/` imports.
- OpenClaw (Node 22.23.5 runs the plugin module; OpenClaw itself is not installed): 17 tools registered; tool calls reach the daemon; `before_prompt_build` returns `prependContext` with the stored memory; `agent_end` logs the turn; `session_end` closes the task.

## Known gaps
- Not run inside a real Hermes or OpenClaw. UNVERIFIED: the OpenClaw `plugins.slots.memory` config syntax; whether OpenClaw accepts a plain default-export object instead of `definePluginEntry(...)`; Hermes' exact behaviour when a provider's `prefetch` is slow (budget 5 s here).
- Neither host has an end-of-turn memory check like Claude Code's Stop hook: memory writes depend on the agent.
