"""Text that teaches an agent to use Archive (MCP instructions, SessionStart hook).

Stdlib only: hooks and the MCP connector import it.
"""

GUIDE = """\
Archive is your long-term memory. It is shared by all your sessions and agents, and it keeps \
everything (it never deletes).
1. When you start a distinct piece of work, call task_start(title, instruction, steps). This \
loads the memory relevant to the task ("Limbo"). Call it again when the work changes.
2. Use step_focus / step_done as you work; the loaded memory follows the step in focus.
3. Read the loaded memory first. If something is missing, use ltm_search, then ltm_node.
4. Save what will be useful later with memory_remember: decisions, facts about the user or \
project, preferences, procedures that worked. One idea per node. Link nodes with \
memory_relate. Never store secrets (keys, passwords, tokens).
5. After you read or change a function, write a short memo (1 to 3 sentences: what it does, \
why, traps) with code_memo. Index a Python repository once with code_index.
6. Call task_end when the work is finished."""

NO_TASK = (
    "Archive: no task is active. Use the memories above where they apply: they are this "
    "user's and project's own rules and facts, and they override general conventions. If "
    "this message starts real work, call task_start (title, steps) first; save new "
    "decisions and facts with memory_remember."
)

STOP_NUDGE = (
    "Archive memory check (once per turn): you changed files in this turn but saved nothing "
    "to long-term memory. If this turn produced something worth keeping later (a decision "
    "and its reason, a project rule, a fact about the user, a procedure that worked), save "
    "it now with memory_remember, one idea per call. For each function you changed in a "
    "meaningful way, write a code_memo (what it does, why, traps). Save lasting knowledge "
    "only: not secrets, not things obvious from the code, not the state of this session "
    "(what is untested, what you plan next). If nothing is worth keeping, do nothing and "
    "finish."
)
