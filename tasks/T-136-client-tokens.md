---
id: T-136
title: A token, a name and rights for each client
executor: manager
depends_on: [T-135]
status: review
---
# T-136: client tokens (ADR-0026)

## Goal
Each client of the service has its own token and name. A node shows which client wrote it and which changed it. A token limits its client: read facts, write facts, and which `user` it can name in the chat and file tools. `ARCHIVE_TOKEN` keeps working with all rights.

## Owns
`archive/service/clients.py`, `archive/service/provenance.py`; `daemon.py`, `mcp_http.py`, `oauth.py` (who a request is from); `archive/context/render.py`, `tools.py` (the client line); `archive/__main__.py` (`archive client`); `tests/unit/test_clients.py`, `tests/integration/test_client_tokens.py`; the connection check in `plugin/` (0.3.1); the documents named in the ADR.

## Done when
- `ruff` and `pytest` pass.
- Tests over HTTP cover: old and new tokens, each right, user isolation, revocation, OAuth.
- The smoke eval gives the same numbers as `main`.

## Known gaps
- Messages, files and links do not record their client.
- `code_index` reads Python files on the server for any client with `write`.
- Nodes from before have no known writer.
