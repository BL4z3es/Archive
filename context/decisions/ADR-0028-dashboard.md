# ADR-0028: numbers for Remote Manager

Status: Proposed (Unal asked for it, 2026-12-24)
Date: 2026-12-24
Amends: ADR-0019 (every route needs a token).

## Context

Unal wants to see in Remote Manager (BL4z3es/RM, the control panel of the server) how big Archive is, if it works, and what is in it. RM shows a page of an app if the app returns a widget document on a local address. RM sends no token, and a manifest must not contain one.

## Decision

1. **Two routes**, `GET /rm/widgets` (a widget document) and `GET /rm/health` (200, or 503 if the service could not start), in `archive.service.dashboard`.
2. **No token, but only for RM on the same machine.** A request must have the header `X-RM-App`, which a page of another site cannot send, and must not have `X-Forwarded-For`, which the public proxy always adds. All other requests get 401 as before. The proxy also has no public path to `/rm`.
3. **Numbers and client names only.** Counts, sizes, dates, versions and the rights of clients. Never a label, a text, or a `user` of the conversations. So a program on the server that sends the header learns nothing about the content.
4. **Own read-only connections.** The page reads the SQLite files itself and does not use the worker thread. It cannot change the memory, and nothing is written to the access log.
5. The manifest is `deploy/rm-app.toml`. The owner installs it, because RM accepts only files of root.

## Consequences

- RM shows state, size, contents, writes per day and clients, and it can restart the service.
- Nodes from before ADR-0026 appear as `not recorded`.

## Alternatives rejected

- A token in the manifest: RM has no place for it, and it would be a second copy of a secret.
- A timer that pushes to RM: a second process, a second token, and old numbers.
- A new right for clients: the numbers are for the owner of the server, not for an agent.
