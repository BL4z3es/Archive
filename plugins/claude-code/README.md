# Archive plugin for Claude Code

Gives Claude Code the Archive three-tier memory (ADR-0018): one long-term graph shared by all your agents, a task-scoped Limbo loaded before each prompt, and code memos.

## No install: connect by URL

The hosted daemon serves MCP itself (T-129). Any MCP host connects with a URL and the daemon's token; nothing is installed on your machine.

```bash
claude mcp add --scope user --transport http archive https://mcp.nebula-studios.net/archive/mcp --header "Authorization: Bearer <ARCHIVE_TOKEN>"
```

| Host | How |
|---|---|
| Claude Code | The command above (`--scope user`: every project) |
| Other hosts with headers (Cursor, Codex, ...) | URL `https://.../archive/mcp`, header `Authorization: Bearer <token>` |
| Hosts without headers | URL `https://.../archive/mcp/<token>`. The token is in the URL: it shows in proxy logs and history. Treat the URL as a password |

What you get: all Archive tools and the usage guide. What you do not get: the hooks (memory loaded before each prompt, turn logging, the memory check). Those need the local install below. Without hooks, memory reaches the model only when it calls a tool.

The token is `ARCHIVE_TOKEN` in `/etc/archive/archive.env` on the server.

## Install (full plugin, with hooks)

1. Install Archive so the `archive` command is on your PATH (Python 3.11+):

   ```bash
   pip install "archive-memory[embed,mcp] @ git+https://github.com/BL4z3es/Archive"
   ```

   Windows: run this in the Python environment whose `Scripts` folder is on PATH, or use `pipx install "archive-memory[embed,mcp] @ git+https://github.com/BL4z3es/Archive"`. From a clone of the repository, `py installer.py` ([BL4z3es/installer](https://github.com/BL4z3es/installer)) sets up `env\` with everything, and `env\Scripts\python main.py` checks it; then put `env\Scripts` on PATH. Check with `archive daemon status`.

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
| `PostToolUse` hook (Edit, Write) | Notes edited files; re-indexes an edited Python file if its folder was indexed |
| `UserPromptSubmit` hook | Logs the prompt. Task active: adds the task and the Limbo memory not shown before. No task: adds long-term memories relevant to the prompt. At most 9,500 characters |
| `Stop` hook | Logs Claude's last reply. Memory check: if Claude edited files in this turn and saved nothing, it is asked once to save what is worth keeping (`memory_remember`, `code_memo`) |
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
| `ARCHIVE_STOP_NUDGE` | `1` | `0`: no end-of-turn memory check |

Archive never deletes. Do not paste secrets into prompts while turn logging is on.

Secret-shaped values (API keys, tokens, private keys, `password=...`) are replaced by `[REDACTED]` before anything is written. Plain-language secrets are not detected.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `/archive:status` fails with `archive: command not found` | Archive is not on PATH for Claude Code. Install it in an environment whose scripts folder is on PATH, then restart Claude Code |
| Claude says the Archive server "failed to connect" | Claude Code caches a failed MCP start for about 15 minutes, even after the cause is fixed (seen with `archive` missing from PATH). Wait, or restart after fixing |
| No memory appears before prompts | Run `/archive:status`. `"ready": false` means the model is still loading (the first start downloads it) |
| Memory from an old Archive version | The SessionStart hook restarts a daemon that runs older code than the installed one |

Claude rarely calls `task_start` on its own (seen in headless tests). Without a task, memory reaches Claude through the prompt recall; Limbo (task memory that follows the plan) is used once a task is started, by Claude or when you ask for it ("start an Archive task for this").
