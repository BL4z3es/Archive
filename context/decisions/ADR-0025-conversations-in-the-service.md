# ADR-0025: vB5's conversation features in the MCP service

Status: Accepted (Unal asked for it, 2026-12-23)
Date: 2026-12-23
Amended by: ADR-0026 (item 8: a token can be limited to some users)
Amends: ADR-0019 (tools of the service), ADR-0020 items 4 and 6 (plugin), R2 (one memory file). Keeps ADR-0024.

## Context

After T-134 `main` had two halves: the hosted MCP service (graph, tasks, Limbo) and the library `archive.vb5` (conversations, files, users, `no_match`, `date_search`, `updates`). Agents could use only the first.

## Decision

1. **Six tools** (`archive.service.conversations`): `chat_save`, `chat_recall`, `chat_read`, `chat_revise`, `file_add`, `file_list`. The notes and marks of vB5 are part of `chat_recall`, not tools of their own.
2. **A second file**, `ARCHIVE_HOME/conversations.sqlite3`, made on first use. The graph, `ltm_search` and Limbo do not see conversations, so nothing that works today changes and older code ignores the new file (rollback stays possible).
3. **One model in memory:** `Archive.open(loaded_embedder=...)` shares the service's embedder.
4. **Settings:** vB5's defaults for the service's embedder, plus `no_match="flag"`, `date_search="boost"`, `updates="mark"`. `filter` found less (table below).
5. **Full message ids** in the text (`id=s1a2b3c4d5e6f:00003`), never `#3`: a short reference from `chat_recall` would name another node in `memory_revise`.
6. **No delete (ADR-0024).** `chat_revise` corrects a message; vB5's `edit` erases the old words, so the service writes them back as history (an episode with the role `correction`) in the same transaction. A user's own `forget` on the server also removes that history.
7. **Files are sent by the client** as text or base64, at most 4 MiB per request; the server never opens a path an agent names (an agent could name the service's own token file). `ARCHIVE_FILES` says what is read: `text` (PDF, Word, TXT, MD) by default; `ocr`, `audio`, `photo` need models on the server. Reading runs in the background and goes on after a restart. The original is not kept, because secrets in it could not be hidden; the extracted text passes `redact`.
8. **Users** separate memories by name. This is not access control: whoever has the token can name any user.
9. **Plugin 0.3.0:** `archive add <files>` sends files without the model reading them, and a skill explains the tools. The upload is not pre-approved: Claude Code asks before it sends a file.

## Evidence (R11)

`python -m evals.service_chat`, LoCoMo dev (2 conversations, 231 questions), EmbeddingGemma, 8k profile, through the real tools:

| Arm | Recall | Difference | Note on own questions | Note on the other conversation's questions |
|---|---|---|---|---|
| vB5 as the library opens it | 0.9605 | | | |
| with full ids | 0.9584 | -0.0022 [-0.0065, +0.0000] | | |
| **the service (date boost)** | **0.9584** | -0.0022 [-0.0065, +0.0000] | 5.6% | 98.7% |
| with date filter | 0.9497 | -0.0108 [-0.0260, +0.0000] | 4.8% | 96.1% |

Report: `evals/reports/*-service-chat-gemma.md`. Existing tools use the code they used before.

The note was tested on questions about another conversation, the easy case. A question that swaps two people of the same conversation is mostly not caught (`archive/nomatch.py`). Its threshold comes from vB5; whether LoCoMo dev was used to set it is not recorded, so the two note columns may be optimistic.

## Consequences

- An agent searches two memories: `ltm_search` for knowledge, `chat_recall` for conversations and files. The service's instructions and the plugin's skill say which is which.
- Reading a file is slow without a GPU: about 6 KB of text per second on 4 cores with EmbeddingGemma, so 3 MB takes about 8 minutes. Searches meanwhile took 55 ms instead of 28 ms.
- Peak memory grew by about 300 MB while a file was read.
- The deploy installs the `files` extra. easy-deploy installs only when `pyproject.toml` or `requirements.txt` changed, so the version went to 0.6.0 with it.

## Alternatives rejected

- Conversations as nodes of the shared graph: thousands of messages would compete with facts and code in every `ltm_search` and Limbo load, a change to the live memory that needs its own gate.
- One tool per vB5 setting: more to choose from for the agent, nothing gained.
- Saving every Claude Code turn automatically: nobody asked for it, and it would store private text unseen.
