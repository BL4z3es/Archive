"""Text that teaches an agent to use Archive (the MCP `instructions`)."""

GUIDE = """\
Archive is your long-term memory. It is shared by all your sessions and agents, and it keeps \
everything (it never deletes).
1. When you start a distinct piece of work, call task_start(title, instruction, steps). This \
loads the memory relevant to the task ("Limbo"). Call it again when the work changes.
2. Use step_focus / step_done as you work; the loaded memory follows the step in focus.
3. Read the loaded memory first. If something is missing, use ltm_search, then ltm_node.
4. Save what will be useful later with memory_remember: decisions, facts about the user or \
project, preferences, procedures that worked. One idea per node. Link nodes with \
memory_relate. Never store secrets (keys, passwords, tokens). If a memory is wrong (a typo, a \
misunderstanding, an old fact), correct it with memory_revise: everyone then sees the new text.
5. After you read or change a function, write a short memo (1 to 3 sentences: what it does, \
why, traps) with code_memo. Index a Python repository once: code_index(path) for \
folders on the server, code_index_files(repo, files) to send files from your machine.
6. Call task_end when the work is finished.
7. Conversations and files are a second memory, searched only by chat_recall. Save a \
conversation with chat_save when the user wants it remembered or people will ask later who said \
what; save a document with file_add. Correct a message with chat_revise. What you learn from \
them and will need again still goes to memory_remember."""
