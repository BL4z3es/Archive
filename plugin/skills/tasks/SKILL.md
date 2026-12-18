---
name: tasks
description: Track multi-step work in Archive's short-term memory so the right long-term memory is loaded and the work is archived. Use when you start a distinct piece of work with several steps (a feature, a bug hunt, a migration, research), when the work changes direction, and when it is finished.
---

# Tasks in Archive

Archive keeps one current task per MCP session. Starting a task loads the relevant long-term memory ("Limbo"); finishing it archives the task, linked to the memory it used.

1. `task_start(title, instruction, steps)` when distinct work begins. Title = the goal ("Fix flaky upload test"), not the conversation. Steps = your plan, 3 to 8 short items. Pass `refs` with node ids you already know matter.
2. Read the loaded memory it returns before you plan further.
3. `step_focus("s2")` when you move to a step: memory follows the step. `step_add` when the plan grows. `step_done("s2")` when finished.
4. `task_note(text)` for things you must not lose during this task (an error message, an intermediate finding). Durable knowledge goes to `memory_remember` instead.
5. `task_context(full=false)` shows what is newly loaded; `full=true` the whole task.
6. `task_end()` when the work is finished, after saving what is worth keeping (decisions, procedures, traps) with `memory_remember`.

Small questions and one-line edits need no task.
