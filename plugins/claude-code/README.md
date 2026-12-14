# Archive plugin for Claude Code

Gives Claude Code the Archive three-tier memory (ADR-0018): one long-term graph shared by all your agents, a task-scoped Limbo loaded before each prompt, and code memos.

## Install

1. Install Archive so the `archive` command is on your PATH (Python 3.11+):

   ```bash
   pip install "archive-memory[embed,mcp] @ git+https://github.com/BL4z3es/Archive"
   ```

   Windows: run this in the Python environment whose `Scripts` folder is on PATH, or use `pipx install "archive-memory[embed,mcp] @ git+https://github.com/BL4z3es/Archive"`. Check with `archive daemon status`.

2. In Claude Code:

   ```
   /plugin marketplace add BL4z3es/Archive
   /plugin install archive@archive
   ```

   For local development instead: `claude --plugin-dir plugins/claude-code`.

The first session starts the Archive daemon. The first start downloads EmbeddingGemma (about 300 MB, once); until the model is ready, prompts get no memory.

## What it adds

| Part | What it does |
|---|---|
| MCP server `archive` | Tools: `task_start`, `step_*`, `task_*`, `memory_remember`, `memory_relate`, `memory_revise`, `ltm_search`, `ltm_node`, `ltm_history`, `ltm_episodes`, `limbo_pin`, `code_index`, `code_memo` |
| `SessionStart` hook | Usage guide, and the current task and memory if the session has one (again after compaction) |
| `PreToolUse` hook (Archive tools only) | Tags each Archive tool call with this conversation (and subagent), so the call reaches the right session |
| `UserPromptSubmit` hook | Logs the prompt; adds the task and memory not shown before (at most 9,500 characters) |
| `Stop` hook | Logs Claude's last reply |
| `SubagentStop` hook | Archives the subagent's own task |
| `SessionEnd` hook | Archives the task |
| Skill `archive-memory` | When to start tasks, what to remember, how to write code memos |
| Skill `/archive:status` | Shows whether the daemon runs and the model is ready; fails visibly if `archive` is not on PATH |

One Claude Code conversation = one Archive session with its own task; each subagent gets its own session too. Two windows in the same project do not touch each other's task. All conversations, projects and agents share one long-term graph.

If memory seems missing, run `/archive:status` first.

## Settings (environment)

| Variable | Default | Meaning |
|---|---|---|
| `ARCHIVE_HOME` | `~/.archive` | Where the memory and daemon files live |
| `ARCHIVE_LOG_TURNS` | `1` | `0`: do not log prompts and replies |
| `ARCHIVE_PROFILE` | `small-8k` | Limbo size: a profile name or a window size in tokens |
| `ARCHIVE_EMBEDDER` | `gemma` | Embedder; fixed for a memory file once it has data |

Archive never deletes. Do not paste secrets into prompts while turn logging is on.
