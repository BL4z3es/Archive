---
id: T-135
title: vB5's conversations and files in the MCP service
executor: manager
depends_on: [T-134]
status: review
---
# T-135: conversations in the service (ADR-0025)

## Goal
Every MCP client can save and search conversations and files, with vB5's date search, missing-answer note, replaced-fact marks and separate users, without a change to the shared graph.

## Owns
`archive/service/conversations.py`, `daemon.py` (dispatch), `config.py` (`ARCHIVE_FILES`), `guide.py`; `loaded_embedder` in `archive/vb3_aio.py`, `_file_text` in `archive/vb42.py`; `evals/service_chat.py`; `tests/integration/test_conversations.py`; `plugin/` (0.3.0: `add`, skill `conversations`); `deploy/easy-deploy.conf` (extra `files`); the documents named in the ADR.

## Done when
- `ruff`, `pytest` pass on Linux, with only the dev extra, and on Windows ARM64.
- `evals.service_chat` shows no significant recall loss against the library on LoCoMo dev.
- An installed `archive serve` answers the new tools over HTTP on a home folder made by the version before.

## Known gaps
- Files cannot be corrected or replaced by an agent; a wrong file goes with `python -m archive.vb5 forget --file` on the server.
- `ocr`, `audio` and `photo` were not run through the service.
- The labels in recalled files are Turkish (`dosya`, `bölüm`), as in vB5.
- `reindex` of `conversations.sqlite3` does not carry the history of corrected messages.
- No held-out run: LoCoMo dev only.
- The plugin's prompt hook still searches the graph only.
