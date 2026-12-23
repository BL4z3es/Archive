# ADR-0024: Permanent delete only on a user's explicit request, never by an agent

Status: Accepted (Unal, 2026-12-23)
Date: 2026-12-23
Amends: R4

## Context

R4 says long-term memory never forgets. vB5 adds `forget` (delete a message, session, user or file for good) and `edit` (replace a message's text everywhere, without history). People need both: personal data must be erasable. An agent does not: a confused or prompt-injected agent with a delete tool could erase the memory of every session.

## Decision

1. `forget`, `edit` and the store calls under them (`purge_nodes`, `rewrite_node`) exist in the Python library and its command line only. They run on an explicit user request.
2. The MCP service offers no delete tool. Agents correct memory with `memory_revise` (or `memory_remember` with the same label): the new text replaces the old one in search and Limbo, and the old version stays in `ltm_history`. The service's instructions tell agents to do this for typos and misunderstandings.
3. Everything else in R4 stands.

## Consequences

- A wrong memory stops showing up as soon as it is revised (`test_a_wrong_memory_is_corrected_not_deleted`).
- Known gap: an agent cannot close a wrong link (`memory_relate` has no counterpart).
- Erasing something from the hosted memory for good needs the library on the server.
