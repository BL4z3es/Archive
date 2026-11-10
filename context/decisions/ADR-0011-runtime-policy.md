# ADR-0011: Runtime policy store for limits and switches
Status: Accepted (approved by Unal 2026-11-08, recorded in tasks/BOARD.md)
Date: 2026-11-08

## Context
The T-021 findings and the M3 review produced rules the service should enforce: size limits on input, a safer `forget`, safe task ids in web addresses, and no database created by a read. Unal approved all of them and added: "make these changes changeable on the go. I do not want a hardcoded system." A constant in the code means a deploy (and, in production, Unal's root step) to loosen a limit that blocks real work, or to tighten one during an incident.

## Decision
- **One policy store** in the control database (`migrations/control/0002_policy.sql`): `policy(key, value jsonb, updated_at, updated_by)` and an append-only `policy_history(key, old_value, new_value, changed_by, changed_at, reason)`. Both are additive (R17).
- **A typed registry** (`archive/policy/registry.py`) lists every known key with type, default and description. Unknown keys and wrong types are refused (`422 validation_failed`). A key with no row uses its default, so an empty table is a valid state.
- **Reads** go through `await policy.get(key)` with an in-process cache of the whole table, `ARCHIVE_POLICY_CACHE_SECONDS` long (default 30). A change made by any process shows up in every other within that time, with no restart. An unreachable store or a missing table keeps the last loaded values, or the defaults, and logs a warning. `policy.peek` serves code that cannot await (the scrubber's worker thread) from the rows already loaded.
- **Writes** go through one function (`policy.set_value`): validate, then write the row and the history row in one transaction. A reason is mandatory. The caller is recorded: `api` for `PUT /v1/admin/policy/{key}`, `cli:<os user>` for `python -m archive.ops policy set`. Writes stay off Remote Manager: only `policy list` is an RM action.
- **Keys** (defaults in API.md): `limits.*` (episode content, outcome summary, recall text and words, token budget, ttl, scrubber window), `forget.*` (min chars, whole words, stopwords, max memories per text match), `ids.*` (forbidden task id characters and names), `tenancy.reads_provision`.
- **Enforcement** answers `422 validation_failed` with a message naming the key and the limit, never the input. The size and id limits are enforced in the HTTP layer; the forget rules in `archive.forget` (so the library and the worker apply them); the scrubber window in the scrubber.
- **Reads do not create a person's database** while `tenancy.reads_provision` is false: they answer `404 tenant_not_found`. Writes provision as before.
- **Contract changes carried by this ADR (R1):** `JobNotFound` (code `job_not_found`, 404) moves into `archive/errors.py` and the API.md error table (`archive.commit.service.JobNotFound` stays importable); entity lookup by name moves to `GET /v1/persons/{pid}/entities?name=` and `/entities/{id}` takes ids only.

## Consequences
- **No hardcoded floors.** The owner chose this, so a policy change can switch a safeguard off: `forget.min_chars` 0, an empty `forget.stopwords`, `forget.max_memories_per_text_match` very large, `forget.whole_words` false. The registry validates type and sanity (an integer limit is at least 1, `forget.min_chars` at least 0), not wisdom. The protection is that every change is attributed and audited: who, when, old and new value, why. `policy history` and `policy_history` answer "who loosened this".
- **Whoever holds the service token can change policy** over HTTP (the same bearer as every route). The CLI needs a shell as the `archive` user. Anyone who can change the policy can switch off the rules; the token boundary is unchanged (ADR-0008, loopback only).
- **A bounded delay.** A change takes up to the cache time to reach a process that did not make it; the process that made it (the API's own `PUT`) sees it at once. Lower the time with `ARCHIVE_POLICY_CACHE_SECONDS`.
- **R2.** The cache holds configuration, loaded from Postgres and dropped after seconds, not memory or state a request depends on; Postgres stays the only datastore.
- **No control-level outbox.** The outbox lives in tenant databases, and policy is not per person, so no `policy.changed` event is emitted today; `policy_history` is the record. When a control-level outbox exists, the event carries key names only, never values.
- **Library parity.** The size and id limits and the unknown-person 404 are HTTP rules. A library caller bypasses them; the forget rules and the scrubber window apply to both.
- **Worker and scrubber.** A process that never calls `policy.get` (a bare worker) scrubs with the constant window (65536) until some `get` loads the table; the forget job reads the policy itself.

## Alternatives rejected
- **Constants and environment variables:** a change needs a restart or deploy, and leaves no audit trail.
- **A policy file in the repository or `/etc`:** deploy-time again, and the history would live in git or nowhere.
- **Hardcoded floors under the policy:** safer, but the owner explicitly declined them; the audit trail is the safeguard instead.
- **A cache invalidation channel (LISTEN/NOTIFY):** immediate, but more moving parts for a setting that changes rarely; a 30 second TTL is enough.
