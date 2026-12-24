# ADR-0026: a token, a name and rights for each client

Status: Proposed (Unal asked for it, 2026-12-23)
Date: 2026-12-23
Amends: ADR-0019 item 2 (auth is one fixed bearer token), ADR-0021 items 2 and 5 (who may approve, what `/mcp` accepts), ADR-0025 item 8 (`user` is not access control). Keeps ADR-0024 (no delete tool).

## Context

Every client of the service sends the same `ARCHIVE_TOKEN`. So nobody can see which client wrote a node, a client cannot be shut out without a new token for all the others, and every client can read and write everything, including the conversations of every `user`.

## Decision

1. **Clients.** A client has a name, its own token and rights. `ARCHIVE_HOME/clients.json` (mode 600) holds them; of a token only the sha256 is stored. Names are 1 to 32 characters of `a-z 0-9 . _ -`.
2. **The present token stays valid.** `ARCHIVE_TOKEN` (or the random token in `daemon.json`) is the client `owner`, with all rights. It is not in `clients.json`, and the name is reserved.
3. **Rights**, checked by the service before a tool runs:

   | Right | Allows |
   |---|---|
   | `read` | `ltm_*`, `limbo_pin`, and the task tools (`task_*`, `step_*`), because they return loaded memory |
   | `write` | `memory_*`, `code_*`; also lets a task be archived as a node when it ends |
   | `users` | which `user` the chat and file tools may name: all, or a list. The common memory (no `user`) is an entry of its own in the list |

   **A new client can only read facts.** `--write`, `--user`, `--common` and `--all-users` add rights; `--no-read` takes reading away.

   **The user `axiom` is reserved** (`RESERVED_USERS`): only the client `axiom` and `owner` can use it. "All users" does not include it for any other client, and the command line refuses to grant it to one. The client `axiom` gets it like any user, with `--user axiom` or `--all-users`.

   With an empty `users` list the client has no chat or file tools. A tool that no right covers is refused for every client but `owner`. `tools/list` shows a client only the tools it may use, and the `initialize` instructions tell it its limits.
4. **Managed on the server only**: `archive client add | list | set | rotate | remove`. `set` replaces all rights and starts from the same default as `add`. The token is printed once. The service reads the file again when it changes, so a removed client is out at its next request, without a restart. If the file cannot be read, no client but `owner` gets in.
5. **Who wrote a node** is stored in the node's `attrs`, per version: `written_by` (the client that created the node) and `changed_by` (the client that wrote this version, from version 2 on). The service sets both around the store (`archive.service.provenance`); no tool argument can. Nodes from before this change have no `written_by`: their writer is unknown and is not guessed.
6. **Shown** as one line of the node's block in `ltm_search`, `ltm_node` and Limbo: `written by client laptop; changed by client axiom`. The second part is the client of the last change and appears on every node that was changed, also when the same client wrote it. `ltm_history` names the client of each version. Node text that imitates the line is quoted, like the other layout lines.
7. **OAuth.** The consent page takes any client's token, and the connection then acts as that client. Its access and refresh tokens end when the client is removed or its token rotated. Connections made before this change belong to `owner`.
8. **Sessions** of a client are its own: `mcp:<client>:<Mcp-Session-Id>`. A task and its Limbo cannot be read through another client's session id. The keys of `owner` do not change, so running tasks survive the update.

## Consequences

- No schema change: `attrs` is an existing column, so older code opens the file and a rollback stays possible.
- The line costs a few tokens per node that has it, counted against Limbo's budget (R5). Nodes without it render byte for byte as before, so the benchmarks do not change (R8, R11).
- `user` is access control for clients with a list. It does not limit `owner`, and limits clients with all users only for a reserved user.
- A client with `write` can revise any node, also one that another client wrote. The old version and its writer stay in `ltm_history`.
- `write` without `read` still learns whether a label exists, because `memory_remember` says so.
- `code_index` reads Python files on the server; any client with `write` can call it.
- Conversations and files (`conversations.sqlite3`) do not record the client: the request is about nodes of the graph.
- Links (`memory_relate`) do not record the client.
- Plugin 0.3.1: its connection check accepted only servers that offer `memory_remember`, which a client without `write` does not see. Plugin 0.3.0 works with every token that has `write`.

## Alternatives rejected

- A `client` column in `nodes`: a schema step that older code refuses, for a value only shown and never searched.
- The name in the header line, `(id=n1, laptop)`: installed plugins parse the header up to its end and would lose their recall.
- Tokens in environment variables: root edits a file and restarts the service for every client.
- An admin page or an MCP tool for clients: a new way to hand out rights that an agent or a stolen token could use.
- Showing all tools and refusing at the call: agents would keep trying tools they can never use.
