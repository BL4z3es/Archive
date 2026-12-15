---
name: archive-memory
description: How to use Archive long-term memory well. Use when starting or switching work, when you learn something worth keeping (a decision, a fact about the user or project, a procedure that worked), and after reading or changing code.
---

# Archive memory

Archive has three tiers:

| Tier | What it holds | How you use it |
|---|---|---|
| Short-term memory | The current task: instruction, plan steps, notes | `task_start`, `step_add`, `step_focus`, `step_done`, `task_note` |
| Limbo | Long-term knowledge loaded for this task, sized to fit the context | Loaded for you; shown before each prompt; `limbo_pin` keeps a node |
| Long-term graph | Everything, forever, shared by all sessions and agents | `ltm_search`, `ltm_node`, `ltm_history`, `ltm_episodes`; write with `memory_*` |

## Tasks

- Call `task_start(title, instruction, steps)` when a distinct piece of work begins, and again when the work changes. This clears Limbo and loads what is relevant. A good title names the goal ("Fix flaky upload test"), not the conversation ("Help the user").
- Keep the plan current: `step_add`, `step_focus` on the step you work on (memory follows the focus), `step_done` when finished.
- Call `task_end` when the work is finished. The task is archived and linked to the memory it used.
- Each conversation, and each subagent, has its own task. A subagent may call `task_start` for its own work; it does not change the main conversation's task. Everything shares one long-term graph.

## What to remember

Call `memory_remember` once per idea, with a self-contained text:

| Remember | Kind |
|---|---|
| A decision and its reason ("Use SQLite, not Postgres: no server for reviewers") | `fact` |
| How the user wants things done (style, tools, language) | `fact` |
| A procedure that worked, step by step | `skill` |
| A person, project, service, library and what it is to this work | `entity` |
| A term and its meaning here | `concept` |

Then link related nodes with `memory_relate` ("uses", "part of", "decided by", "replaces"). If something changed, `memory_revise` the node; the old version stays as history.

Do not remember: secrets (keys, tokens, passwords), whole files, things that are already obvious from the code, guesses.

## Code memos

- Once per repository (and after big changes): `code_index(path)` makes one node per Python file, class and function. It stores signatures and docstrings, not file contents. Unchanged code is skipped.
- After you read or change a function, write `code_memo(path, qualname, memo)`: one to three sentences on what it does, why it exists, and its traps. This works for any language; for non-Python files it creates the node.
- A memo marked `memo_stale` means the code changed after the memo was written: check it and write it again.

## Reading memory

Read the loaded memory first. If something is missing, `ltm_search` (meaning and keywords), then `ltm_node` for its relations. `ltm_episodes` searches earlier conversations. Short references like `#3` from the loaded memory work in every tool.
