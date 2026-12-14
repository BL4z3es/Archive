# Archive memory provider for Hermes Agent

Makes Archive the external memory of Hermes Agent (NousResearch/hermes-agent): one long-term graph shared with all your other agents, memory recalled before each turn, every turn logged, and the Archive tools.

## Install

1. Install Archive into Hermes' Python environment:

   ```bash
   pip install "archive-memory[embed] @ git+https://github.com/BL4z3es/Archive"
   ```

   This registers the provider through the entry point `hermes_agent.memory_providers`. Without pip, copy this folder to `$HERMES_HOME/plugins/archive/` instead (Archive must still be importable).

2. Select it in Hermes' `config.yaml`:

   ```yaml
   memory:
     provider: archive
   ```

Hermes runs one external memory provider at a time.

## What it does

| Hermes call | Archive |
|---|---|
| `initialize` | Session `hermes:<session_id>`; subagents and other agent contexts get their own (`/subagent`) |
| `system_prompt_block` | The usage guide |
| `prefetch` | Relevant memory for the message: task memory if a task is active, else a search of long-term memory. All of it every turn |
| `sync_turn` | Logs the user message and the reply as episodes |
| Tools | `task_start`, `memory_remember`, `ltm_search`, `code_memo`, ... (17) |
| `on_session_end` | Archives and closes the task |

Memory lives in `~/.archive` (`ARCHIVE_HOME`); the Archive daemon starts on first use.

Interface read from Hermes `main` on 2026-12-14. Not run inside a real Hermes yet: tested against a stand-in for `agent.memory_provider.MemoryProvider` (tests/integration/test_adapters.py).
