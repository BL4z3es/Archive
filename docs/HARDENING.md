# HARDENING: security review before Axiom-AGI depends on Archive

| | |
|---|---|
| Task | T-021 (hardening review): security pass by the reviewer agent; performance at 100k memories by the manager |
| Date | 2026-11-07 |
| Commit reviewed | `1e80653` (branch `local/T-021`) |
| Reviewer | `reviewer` agent, independent of the code's authors |
| Machine | Local stand-in, not the VPS: Ubuntu 24.04.5, 4 vCPU Intel Xeon 2.30 GHz, 16 GB RAM, Python 3.12.3, PostgreSQL 16.15 + pgvector stand-in for `archivedev` (UTF8 / C.UTF-8), `ARCHIVE_EMBEDDER=fake` (FakeEmbedder, 32 dims) |
| Scope | `archive/` (api, tenancy, store, commit incl. scrubber, recall, stm, rehydrate, signals, consolidate, embed, extract, ops.py, worker.py, healthcheck.py), `deploy/` (units, easy-deploy.conf, make-env.sh, rm-app.toml, postgres-setup.sh), `.github/workflows/` |
| Not in scope | Fixing findings (they become tasks). `archive/forget/` (T-019) and `archive/client/` (T-017) are covered by the addendum, from their task reviews. |
| Encryption at rest | Decision proposed in [ADR-0010](../context/decisions/ADR-0010-encryption-at-rest.md) (Status: Proposed) |

How evidence was produced: probe scripts (kept outside the repo, in the session scratchpad) ran the real HTTP app in process (`httpx.ASGITransport`) and a real `uvicorn` on `127.0.0.1:18795`, against throwaway databases with prefix `archive_t_t021sec_` on the stand-in dev cluster, all dropped afterwards (`scripts/drop_test_dbs.py --prefix archive_t_t021sec_ --older-than 0` -> `22 of 22 matching databases dropped`). Every number below was observed on this machine unless marked **extrapolated** or **UNVERIFIED**.

## Summary

| Id | Severity | Title |
|---|---|---|
| H-1 | blocking | Scrubber runs in quadratic time on the event loop; one long dash-heavy text freezes the whole service |
| H-2 | blocking | Settings fail open to the dev cluster; any process without the production env writes real memory to `archivedev` |
| H-20 | blocking | recall p95 is 1,329 ms at 100k memories (budget 300 ms): no retriever uses its index (see Performance) |
| H-3 | high | Scrubber coverage gaps against R9 (PIN, CVV, passphrases, Basic auth, PGP keys, spaced ids, ...) |
| H-4 | high | Tenant pools keep idle connections; about 50 active tenants exhaust `max_connections = 100` |
| H-5 | medium | Every request, reads included, provisions a database for an unknown person id; person ids are unbounded |
| H-6 | medium | Unbounded inputs inside the contract turn into 500s and long lock holds |
| H-7 | medium | uvicorn access log writes person ids, task ids and entity names (memory content) to the journal |
| H-8 | medium | No backup exists, and nothing makes a future backup encrypted |
| H-9 | low | Caller identifiers (`outcome_id`, `task_id`) skip the scrubber and reach the outbox, logs and summary memories |
| H-10 | low | Job `error` text can carry row content (psycopg `DETAIL`) and is returned by `GET /jobs/{id}` |
| H-11 | low | NUL bytes in any text or path segment give an unhandled 500 |
| H-12 | low | LRU eviction closes pools that live TenantArchives still hold (PoolClosed, 500); not a tenant escape |
| H-13 | low | install.sh runs, as root, files that the `archive` user owns (on_install) |
| H-14 | low | systemd units lack memory and address-family limits |
| H-15 | low | Extractor egress: any base URL (plain `http` too), memory text to a third-party LLM, prompt injection |
| H-16 | low | Turning on slow-query logging would log memory content (`log_parameter_max_length = -1`) |
| H-17 | low | CI: actions pinned by tag, `secrets: inherit`, no `permissions:` block |
| H-18 | info | One service token for every person; `/v1/health` is open; 422 `loc` echoes sent field names |
| H-19 | info | Unbounded result sizes: hub-entity neighbourhoods, entity facts, rehydrate rendering |
| H-21 | medium | A commit already running when a forget starts can write the forgotten text afterwards |
| H-22 | low | With `entity_ids`, a shared memory's text (and summaries quoting it) can still name the entity; `text_match` covers it |
| H-23 | low | Forgotten outcomes leave redacted `jobs` rows and id-only outbox rows; no retention rule prunes them |
| H-24 | info | Forgetting a current fact retracts the one it superseded |
| H-25 | low | Ids with `/` or equal to `.`/`..` cannot reach their HTTP routes (server decodes `%2F`) |
| H-26 | info | Client SDK differences from the library, documented in its docstring |
| H-27 | low | Forgotten rows survive in WAL, free space and older backups (ADR-0010 T6); no VACUUM or re-apply on restore |
| H-28 | low | `ArchiveClient` accepts plain `http` to a remote host; the token would travel unencrypted off Tailscale |
| H-29 | medium | Forget by `text_match` misses episode senders (`actor`) and caller ids (task, outcome, dedupe key, job result, outbox) |
| H-30 | low | Unsalted selector hash in the audit log confirms a guessed forgotten name |
| H-31 | low | A common 3-letter `text_match` ("the", "bir") still matches most memories; irreversible |
| H-32 | low | httpx INFO logs put person ids and entity names in the orchestrator's logs |

Tenant isolation held in every attempt (see "What was checked and found clean"). No SQL injection was found.

## Blocking

### H-1: Scrubber runs in quadratic time on the event loop

| | |
|---|---|
| Where | `archive/commit/scrubber.py:155` (`secret` detector, unbounded `[A-Za-z0-9+/_=-]{32,}`), `:161-171` (`_valid_prefix` tries every `" "`/`"-"` boundary), `:78-83` (`high_entropy`, O(n) per call); called synchronously from `archive/episodes/service.py:50`, `archive/commit/pipeline.py:108` (via `archive/commit/service.py:28` at accept), `archive/stm/service.py:122,188`, `archive/signals/service.py:44` |
| What | A run of token characters containing many `-` (markdown rules, ASCII tables, pasted terminal output) matches the `secret` detector as one span; `_valid_prefix` then calls `high_entropy` on every prefix that ends at a `-`. Time grows with the square of the run length. `scrub` is plain Python inside `async def` handlers, so the whole uvicorn process (every person, `/v1/health`) waits. R16 (the orchestrator never blocks on Archive) breaks on ordinary input. |
| Evidence | `scrub()` timings: `"-" * 16000` 0.38 s, `"-" * 32000` 1.68 s, `"-" * 64000` 6.5 s; `("+" + "-" * 30)` rows, 32k chars, 1.28 s; `"aB3-" * 16000` (64k chars) 7.3 s. Prose and base64 stay linear (32k prose 7.8 ms, 64k base64 0.01 s). Over real uvicorn: `POST /episodes` with a 64 KB `aB3-` body took 7.56 s, and a `GET /v1/health` sent 0.5 s later took **7.01 s** (it waited for the scrub). Extrapolated (quadratic): 128 KB of dashes about 26 s; 1 MB about 27 min. The worker re-scrubs at `pipeline.run` too, so the same input also stalls the job worker. |
| Suggested fix | Make detectors linear: cap the length tested by validators (e.g. test only the whole match and at most a handful of boundaries), or split runs on `-` before testing entropy; bound text sizes at the contract (needs an ADR, R1) and add an ASGI body-size limit; run `scrub` in a worker thread (`asyncio.to_thread`) with a size cap so a slow input never blocks other tenants. Add a timing regression test (64 KB worst case under, say, 50 ms). |
| Proposed task | Scrubber: linear-time detectors, input size limits, off-loop execution |

### H-2: Settings fail open to the dev cluster

| | |
|---|---|
| Where | `archive/config.py:26-31` (defaults `127.0.0.1:5434`, user `archive_dev`, password `archive_dev`, prefix `archive_dev`, `auto_provision=True`); guards only in `deploy/archive.service:25-29`, `deploy/archive-worker.service:19-23`, `deploy/easy-deploy.conf:63-69` (`require_production_env`), `deploy/rm-app.toml` per-action `env` |
| What | Production is protected only where someone remembered to set the environment. Anything else silently connects to `archivedev`, which has a published password, listens on the tailnet and is readable by every claude-tasks sandbox (R18): (1) Axiom-AGI using the library in process (ADR-0008 makes the library a first-class surface) without `/etc/archive/archive.env`; (2) a manual `sudo -u archive /srv/archive/env/bin/python -m archive.ops ...` without `systemd-run` (the RUNBOOK says to use it; nothing enforces it); (3) an `archive.env` edited with dev values: `EnvironmentFile=` overrides the units' production defaults, the units start, and only the deploy hooks notice (they check prefix and port, nothing checks host or password). `/srv/archive/.env` exists (installer.py writes `VIRTUAL_ENV` there) but carries no `ARCHIVE_` values, so it does not help. With `auto_provision=True` the first real write provisions a fresh tenant on the dev cluster without any error. |
| Evidence | From an empty environment in a directory without `.env`: `env -i ... python -c "Settings()"` -> `host 127.0.0.1 port 5434 user archive_dev prefix archive_dev password set True auto_provision True embedder fake`. Prior reviewer note (BOARD Proposed, T-022) recorded the same gap. |
| Suggested fix | Fail closed: require an explicit `ARCHIVE_ENV` (`dev`, `test`, `production`); with no value, refuse to connect unless the process is clearly a dev or test run (e.g. `ARCHIVE_DB_PREFIX` starts with `archive_t_` or equals `archive_dev`). In `production`, refuse a TCP host, port 5434, a non-empty password and any prefix but `archive`; refuse dev settings when the OS user is `archive`. Have `archive.healthcheck` assert the same, so a mis-edited env file fails the deploy and the running service. The embedder fails open the same way: `embedder` defaults to `fake`, so an `archive.env` without `ARCHIVE_EMBEDDER` serves the hash embedder in production, and `archive.healthcheck` still passes because it checks only that a vector of the expected dimension comes back (`archive/healthcheck.py:32-39`); in production, refuse `fake`. |
| Proposed task | Config fails closed outside dev and test (production guard in config and healthcheck) |

## High

### H-3: Scrubber coverage gaps against R9

| | |
|---|---|
| Where | `archive/commit/scrubber.py:89-156` (`DETECTORS`) |
| What | R9 lists credentials, tokens, passwords, card and account numbers and government ids. The detectors depend on a few English and Turkish context words and miss common forms. A personal memory will contain exactly these ("my card PIN is 4821"). |
| Evidence | `scrub()` on each input, redaction count then output: `PIN: 4821` 0 (unchanged); `CVV 123` 0; `password: correct horse battery staple` 1 -> `password: [REDACTED:password] horse battery staple` (only the first word); `my passphrase is tr0ub4dor` 0; `pass: hunter2` 0; `secret: hunter2hunter2` 0; `token: abcd1234efgh` 0; `Authorization: Basic dXNlcjpwYXNzd29yZA==` 0; `https://hooks.slack.com/services/T00000000/B00000000/XXXX...` 0; `-----BEGIN PGP PRIVATE KEY BLOCK----- ... -----END PGP PRIVATE KEY BLOCK-----` 0; a PEM key pasted without its END line: only one 32-char line redacted; `google ya29.a0AfH6SMBx3abcdefghijk` 0; `doğrulama kodu 482193` 0; `pasaport no U12345678` 0. Known misses from T-009 still miss: `password - hunter2` 0, `card 4111.1111.1111.1111` 0, checksum-valid TC kimlik `12345678950` spaced `123 456 789 50` 0 and dotted `123.456.789.50` 0 (unspaced is redacted). Caught correctly: `şifresi 4821`, `parolam benim1234`, `wifi şifresi: Ev2024!`, `sk_live_...`, `npm_...`, `hf_...`, `sk-ant-api03-...`, bare AWS secret, TR IBAN with spaces, OpenSSH key with END line. |
| Suggested fix | Add detectors (PIN/CVV/OTP with Turkish forms `pin`, `şifre`, `kod`, `doğrulama kodu`; `pass`, `passphrase`, `secret`, `token` assignments; whole value to end of line or quote for passphrase forms; `Basic <b64>`; Slack/Discord webhook URLs; PGP blocks; PEM BEGIN without END to end of text; `ya29.`; spaced and dotted TCKN and cards; passport numbers after `pasaport`/`passport`), each with a test, and re-run the I7 invariant over existing tenants after the change. |
| Proposed task | Scrubber coverage round 2 (PIN/CVV/OTP, passphrases, Basic auth, webhooks, PGP, spaced ids) |

### H-4: Tenant pools keep idle connections; about 50 active tenants exhaust the cluster

| | |
|---|---|
| Where | `archive/tenancy/router.py:212-241` (one pool per tenant, cached up to `pool_cache = 64`, `pool_max = 4`), `archive/worker.py:140-173` (each sweep touches every active tenant), `deploy/postgres-setup.sh:138` (`max_connections = 100`) |
| What | psycopg_pool keeps a returned connection until its idle timeout even with `min_size = 0`, so every tenant the worker visits leaves at least one connection open. The API process and the worker process each cache up to 64 pools of up to 4 connections (up to 260 each, 520 together) against a cluster limit of 100. Somewhere around 50 active tenants the worker's sweep alone holds half the cluster; new connections then fail with "too many clients", `/v1/health` answers 503 and easy-deploy rolls back healthy code. ADR-0002 plans for "tens to low thousands" of tenants. |
| Evidence | 6 tenants provisioned (75 to 97 ms each), then one `Worker.sweep()`: connections to the probe's databases went from 1 (control) to 7, and stayed at 8 two seconds later; back to 1 after `archive.close()`. So one idle connection per swept tenant. The 50-tenant figure is **extrapolated** from that (not measured; no load was run). |
| Suggested fix | Size the budget explicitly: `pool_cache * pool_max * processes + control < max_connections - reserve`, checked at startup; give tenant pools a short `max_idle`, and have the worker close (or never cache) a tenant's pool after its sweep; consider raising `max_connections` in `postgres-setup.sh` within the VPS's RAM. Add an integration test that sweeps N tenants and asserts the connection count stays bounded. |
| Proposed task | Bound Postgres connections across tenant pools (API and worker) |

## Medium

### H-5: Every request, reads included, provisions a database

| | |
|---|---|
| Where | `archive/api/app.py:115-122` (`brain`), `archive/core.py:216-218` (`for_person` -> `router.pool`), `archive/tenancy/router.py:145-182`; production keeps `ARCHIVE_AUTO_PROVISION=true` (`.env.example` `#PROD` block) |
| What | Any person id in a URL, on any route, `GET` included, creates `<prefix>_p_<hash>` with all migrations, permanently. Person ids are any string of any length. A typo, a person id derived from untrusted input upstream (a WhatsApp number, an email sender), or a looping caller fills the cluster with databases and feeds H-4. The `deleted` guard prevents re-provisioning a deleted person, but nothing else limits it. |
| Evidence | Three `GET /v1/persons/typo-{i}/working-sets/none` (404 each): tenants 2 -> 5. A 5000-character person id was accepted and provisioned (404 for the missing working set). Provisioning took 75 to 97 ms per tenant on the stand-in. |
| Suggested fix | Provision only on writes that start a brain (`episodes`, `outcomes`, `working-sets` open) or through an explicit provisioning call; reads of an unknown person answer 404 `tenant_not_found` without creating anything; validate person ids (charset and length, e.g. `[A-Za-z0-9_.:@-]{1,200}`, the pattern rm-app.toml already uses). |

### H-6: Unbounded inputs inside the contract

| | |
|---|---|
| Where | `archive/contracts.py` (no `max_length` or list bounds anywhere; `RecallQuery.token_budget`, `WorkingSetOpen.token_budget` / `ttl_seconds`, `RehydrateRequest.token_budget` only `gt=0`); `archive/recall/service.py:126` (one `to_tsquery` term per query word), `:145-148` (one query per `entities` entry); `archive/consolidate/service.py:15-18` (a window without both ends gets no dedupe key); `migrations/tenant/0001_init.sql:134` (`token_budget int`) |
| What | Values the contract accepts make Postgres raise, which surfaces as a bare 500, or hold locks for long. |
| Evidence | Over real uvicorn: recall with 20,000 distinct words (229 KB) -> 500, journal `psycopg.errors.StatementTooComplex: stack depth limit exceeded` (16,000 words still 200 in 0.11 s). `POST /working-sets` with `token_budget: 2147483648` -> 500 `NumericValueOutOfRange: integer out of range`. `ttl_seconds: 10**17` -> 500 `DatetimeFieldOverflow`. Recall with 3,000 `entities` names: 200 in 0.25 s on a one-memory tenant (3,000 sequential queries). No body size limit (uvicorn has none by default). Not run: consolidation windows spanning years, each holding `COMMIT_LOCK` for its whole run (`archive/consolidate/jobs.py:391`), so commits wait; UNVERIFIED duration. |
| Suggested fix | ADR for contract bounds (text lengths, list lengths, `token_budget <= 2^31-1`, `ttl_seconds` cap, `entities <= 50`); cap tsquery terms (e.g. the first 64 distinct terms); ASGI body-size limit; map `psycopg.DataError` and similar to 422. |

### H-7: Access log writes person ids, task ids and entity names to the journal

| | |
|---|---|
| Where | `deploy/archive.service:35` (uvicorn default access log on), `archive/api/app.py:203` (`GET /entities/{name_or_id}` takes a name in the path) |
| What | Every request line goes to journald: person ids, task ids, and entity names, which are memory content ("Dr. Mehmet Öz"). The journal is not scrubbed, has its own retention, is readable by root and the `adm`/`systemd-journal` groups, and RM's `logs` block shows it on the tailnet. `archive.healthcheck` and `archive.ops` carefully print no person ids; the access log undoes that. |
| Evidence | Real uvicorn log line: `INFO: 127.0.0.1:58510 - "GET /v1/persons/ay%C5%9Fe-yilmaz/entities/Dr.%20Mehmet%20%C3%96z HTTP/1.1" 404 Not Found`. |
| Suggested fix | `--no-access-log` in the unit plus a small middleware that logs method, route template, status and latency; or hash person ids in the log. Prefer ids over names in URLs (name lookup as a POST body or query never logged). |

### H-8: No backup exists, and nothing makes a future backup encrypted

| | |
|---|---|
| Where | `docs/RUNBOOK.md`, `deploy/` (no `pg_dump`, `pg_basebackup` or backup unit anywhere: `grep -i "backup\|pg_dump"` over `docs/` finds nothing) |
| What | A life's memory sits on one VPS disk with no copy. When a backup is added, a `pg_dump` is plaintext whatever disk encryption is used, and RM's Files tool can sync folders to Google Drive. This is the largest at-rest exposure Archive will have (ADR-0010). |
| Suggested fix | ADR-0010 follow-ups: a backup procedure whose output is encrypted to an offline public key before it leaves the cluster directory; never sync plaintext dumps. |

## Low and info

### H-9: Caller identifiers skip the scrubber

| | |
|---|---|
| Where | `archive/commit/pipeline.py:106-119` (scrubs `summary`, `learnings`, `agent_id`; not `outcome_id`, `task_id`), `:495` (`outcome_id` in the `memory.committed` outbox payload), `archive/api/outbox.py:34-42` (LogSink logs payloads), `archive/consolidate/jobs.py:314-324` (task ids written into summary memory text), `archive/episodes/service.py:49-64` (`task_id`), `archive/stm/service.py:121-157` (`task_id`, `parent_task_id`) |
| What | Ids are caller-chosen free text. A secret-shaped id lands in provenance, `jobs.dedupe_key`, the outbox (the audit log, ADR-0006) and, through consolidation, in memory text (I7). Callers are expected to generate ids, so this is low. |
| Evidence | Committing `outcome_id = "o-ghp_A1b2..."` and `task_id = "task-ghp_A1b2..."`: the token appears in `provenance.outcome_id` 1, `provenance.task_id` 1, `jobs.dedupe_key` 1, `outbox_events.payload` 1, `working_sets.task_id` 1 (and `working_sets.goal` 0: goals are scrubbed). |
| Suggested fix | Validate ids against a strict charset and length at the contract (ADR), or reject ids the scrubber flags. |

### H-10: Job error text can carry row content

| | |
|---|---|
| Where | `archive/worker.py:125`, `archive/commit/jobs.py:53` (`f"{type(exc).__name__}: {str(exc)[:500]}"`), returned by `archive/commit/service.py:50,61` through `GET /v1/persons/{pid}/jobs/{job_id}` |
| What | psycopg's `str(exc)` includes the server's `DETAIL`, which quotes row values. Any constraint violation in a job would store and return memory text. Same tenant only. |
| Evidence | `UniqueViolation: duplicate key value violates unique constraint "t_pkey"\nDETAIL:  Key (name)=(Ayşe secret note) already exists.` and `CheckViolation: ... DETAIL:  Failing row contains (other private text, -1).` (temporary table). UNVERIFIED: no reachable trigger in the current pipeline was found (a 3000-character predicate committed fine). |
| Suggested fix | Store `type(exc).__name__`, `exc.sqlstate` and `exc.diag.constraint_name` only. |

### H-11: NUL bytes give an unhandled 500

`archive/api/app.py:77-95` maps only `ArchiveError`, `NotImplementedError` and validation errors. Evidence: episode content `"a\u0000b"` -> 500, commit summary with `\u0000` -> 500 (jsonb), `GET /working-sets/a%00b` -> 500, person id `a%00b` -> 500; journal: `psycopg.DataError: PostgreSQL text fields cannot contain NUL (0x00) bytes`. The body is a generic `Internal Server Error` (nothing leaks). Fix: reject `\x00` at validation (422).

### H-12: Evicted pools fail live TenantArchives

`archive/tenancy/router.py:235-240`. With `pool_cache = 1`: `for_person("a")`, `for_person("b")`, then a's pool -> `PoolClosed`, and `recall` on a -> `PoolClosed` (500 over HTTP). Pools are keyed by database name and a closed pool is never reused for another tenant, so this is availability, not isolation. Already Proposed (T-005 reviewer); with H-4 the cache will be under pressure.

### H-13: install.sh runs archive-owned files as root

`deploy/easy-deploy.conf:79-95`: `on_install` (root) runs `$PREFIX/deploy/make-env.sh` and installs `$PREFIX/deploy/rm-app.toml` into `/etc/remote-manager/apps.d` after `--check-app`. `/srv/archive` is owned by `archive`. Whoever runs code as `archive` outside the units' sandbox can plant a manifest action with `run_as = "root"` or edit the hook, and the next `sudo install.sh` (run "whenever deploy.sh reports drift") executes it. Mitigations that hold today: the units have `ProtectSystem=strict` (the services cannot write `/srv/archive`), the SSH key is a forced command, RM actions are fixed argv, and `deploy.sh` resets the tree on every deploy. Fix: have `on_install` refuse a manifest whose actions are not all `run_as = "archive"`, and compare it with `git show origin/main:deploy/rm-app.toml`.

### H-14: Unit hardening gaps

`deploy/archive.service:16-52`, `deploy/archive-worker.service:10-44` have `ProtectSystem=strict`, `NoNewPrivileges`, `PrivateTmp`, `ProtectHome` and kernel protections, but no `MemoryMax` (the VPS is shared with Nebula, RM and claude-tasks; H-1 and the embedding model can grow memory), no `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`, `CapabilityBoundingSet=`, `PrivateDevices=true`, `ProtectProc=invisible`, `UMask=0077`, `SystemCallFilter=@system-service`. The model cache under `/srv/archive/data/models` is writable by the service that loads it. UNVERIFIED: `systemd-analyze security` was not run (no systemd here; Unal's step on the VPS).

### H-15: Extractor egress

`archive/extract/openai_compat.py:71-79,162-166`, `archive/config.py` (`extractor_base_url`): any URL is accepted, plain `http://` to a remote host included, so scrubbed memory text and known entity names travel unencrypted. With a hosted provider (OpenRouter, OpenAI), every outcome summary and its episodes leave the box; that is outside every at-rest control in ADR-0010. Episode content is attacker-adjacent (email, WhatsApp, news), so prompt injection can steer extracted learnings (memory poisoning); outcomes with structured `learnings` skip the LLM. Fix: require `https` unless the host is loopback; record the egress in ADR-0010 and the RUNBOOK.

### H-16: Postgres logging would capture memory content if turned on

Observed defaults on PostgreSQL 16.15: `log_statement = none`, `log_min_duration_statement = -1`, `log_min_error_statement = error`, `log_parameter_max_length_on_error = 0`, `log_parameter_max_length = -1`. Today nothing logs parameters. If anyone enables slow-query logging to tune the 100k benchmark, `log_parameter_max_length = -1` logs every bind parameter in full: memory text, episode content, recall queries, into `/var/log/postgresql`. Fix: `postgres-setup.sh` writes `log_parameter_max_length = 0` for the production cluster.

### H-17: CI supply chain

`.github/workflows/deploy.yml:18,20,53`: `actions/checkout@v5`, `actions/setup-python@v6`, `BL4z3es/easy-deploy/.github/workflows/deploy.yml@v1` are tags, not commit SHAs; the deploy job passes `secrets: inherit` (the VPS SSH key) to the reusable workflow; no `permissions:` block, so `GITHUB_TOKEN` gets the repository default. A moved tag runs new code with the deploy key (the key is a forced command to `deploy.sh`, which limits it). Fix: pin to SHAs, pass only the four named secrets, `permissions: contents: read`.

### H-18: Info

- One shared bearer token authorises every person (ADR-0008 accepts this for M1; CONTEXT: Archive trusts its caller). A leaked token reads every brain. Per-caller or per-person tokens are the M2 option ADR-0008 names.
- `/v1/health` needs no auth and reveals the deployed commit and embedder id (`{"status":"ok","db":"ok","embedder_id":"fake-hash@1:32","commit":"1e80653"}`); no person ids, no content. It is also reachable on the tailnet through RM's app proxy (behind an RM session).
- 422 bodies echo the names of unexpected fields: `{"loc":["body","sk-SECRETKEYNAME0123456789abcdef"],"msg":"Extra inputs are not permitted"}` (known open note from T-016). Values are never echoed.
- `deploy/postgres-setup.sh:168` gives the single production role `archive` `CREATEDB` and ownership of every tenant database. Isolation is enforced by Postgres against code bugs, not against a compromised service or OS user `archive` (relevant to ADR-0010).

### H-19: Unbounded result sizes

`archive/graph/traverse.py:73-106`: `neighbors` caps depth at 2 but not breadth; the `self` entity at depth 2 returns most of a brain in one response. `archive/graph/traverse.py:127-141`: entity view returns all current facts as subject. `archive/rehydrate/service.py:167-171` re-renders the whole draft for every candidate item (quadratic in working-set size; working-set budgets go up to 2^31-1). UNVERIFIED: not timed. Fix: limits and pagination in a later contract revision.

## What was checked and found clean

| Area | Checked | Result |
|---|---|---|
| SQL injection | Every `execute` in `archive/` and `scripts/drop_test_dbs.py` | Dynamic identifiers always go through `psycopg.sql.Identifier`: database names (`router.py` CREATE/DROP), embedder tables (`registry.py`, names from `slug()`: regex `[a-z0-9_]` plus a sha256 prefix), vector tables in recall and `consolidate/jobs.py:_copy_vector`, invariant checks. f-strings interpolate only module constants (`TENANT_COLS`, `COLS`, `FACT_COLS`, `OPEN_CLAUSE`, `valid_clause`/`memory_filter` fragments) and `int(params.hnsw_ef_search)`. `drop_test_dbs.py` matches with `starts_with`, not `LIKE`, and refuses prefixes outside `archive_t_`. |
| tsquery input | `recall/service.py:120-137` builds `to_tsquery` from `\w+` words of folded text | Fuzzed all 1,832 `\w` characters outside letters (categories M, N, P, S, C up to U+30000) through `fold` and `to_tsquery`: 0 errors. `_`, `a_b`, 3000-char words parse. Only H-6's term count fails. |
| Tenant escape, HTTP | Two persons (alice, bob) over the in-process app | With alice's URL and bob's ids: read bob's job -> 404 `job_not_found`; add bob's memory to alice's working set -> 422 `memory_id does not exist`; open a child of bob's task -> 404; get bob's task -> 404; entity by bob's id -> 404; neighbours of bob's entity -> 200 with empty graph; recall "Ankara" with bob's entity id and name -> only alice's memories; signal on bob's memory -> stored without it, warning `unknown memory id ignored`. |
| Tenant escape, internals | `router.py`, `core.py`, `worker.py`, `api/outbox.py`, `consolidate/jobs.py` | One database per person; pools keyed by database name; an evicted pool is closed, never reused (H-12); the worker sweeps tenants one at a time with that tenant's pool; jobs, outbox and consolidation read only the tenant's own database; LogSink labels events with the database name, not the person id. `parent_task_id`, `memory_id`, `entities` and `episode_ids` can only resolve inside the caller's database. |
| Auth | `api/app.py:98-112,262-270`, route dependency on the persons router | No header, wrong token, `Basic <token>`, `/v1/%70ersons/...`, trailing slash: all 401 before body parsing. `//v1/persons/...` -> 404. Empty `ARCHIVE_SERVICE_TOKENS` refuses everything (`ok and presented`, covered by `test_no_tokens_configured_refuses_all`). `hmac.compare_digest` against every token. `/docs`, `/openapi.json` -> 404. |
| Error bodies | 401, 404, 422, 500 bodies | `ArchiveError` messages carry no content (all messages read); 422 detail is `loc` + `msg` only (bad literal, bad JSON: `{"loc":["body","9"],"msg":"JSON decode error"}`); unhandled errors answer plain `Internal Server Error` with the traceback only in the journal. |
| Outbox payloads (I8) | Rows after commits and episodes | `episode.logged {"episode_id"}`, `memory.committed {outcome_id, created_fact_ids, created_memory_ids, superseded_fact_ids}`; `consolidation.finished` stats are counts and signal kinds. `store/outbox.py:emit` refuses `text`/`content`/`statement` keys at any depth. (Ids themselves: H-9.) |
| Job payloads | `jobs.payload` after committing a summary with `password is hunter2` | `hunter2` absent; episodes stored as `... password is [REDACTED:password] ...`. |
| Healthcheck and ops output | `archive/healthcheck.py`, `archive/ops.py`, `archive/migrate.py` | Print exception type names, database names and the canary id only; `ops consolidate` refuses an unprovisioned person instead of provisioning one. |
| RM manifest | `deploy/rm-app.toml` | argv only, every action `run_as = "archive"`, `person_id` constrained by `pattern` and `max_length`, production actions name the production socket explicitly, `eval-seed` points at the dev cluster with a day-stamped `archive_t_` prefix. |
| Units and env file | `deploy/archive.service`, `archive-worker.service`, `make-env.sh` | `User=archive` (install.sh refuses root), bind `127.0.0.1:8795`, `--no-proxy-headers`, `ProtectSystem=strict` with only `data/` writable; `/etc/archive` 0750 root:archive, `archive.env` 0640 written via `mktemp` + `mv` under `umask 027`, token never printed. |
| Network exposure | units, easy-deploy.conf (`PORT=8795`, no `SITE`), postgres-setup.sh | API on loopback only; reachable from the tailnet only through RM's per-app proxy port, which requires an RM session and still needs the bearer token. Production cluster: no TCP listener, `pg_hba` peer for `postgres` and `archive` only. |
| Extractor secrets | `extract/openai_compat.py` | Errors name HTTP status or exception kind only; the API key is never in a message; inputs to the LLM are already scrubbed. |
| CI deploy gate | `.github/workflows/deploy.yml` | `deploy` runs only on `refs/heads/main` after `check`; pull requests never deploy. |
| Unit tests | `env/bin/python -m pytest tests/unit -q` | `306 passed in 1.30s` |

## Addendum: forget/export and client SDK

Added by the manager after T-017 and T-019 merged. The evidence comes from the two task reviews (independent reviewer agents, probes against the stand-in dev cluster) and the regression tests they produced. It covers only what those reviews ran; it is not a second full pass.

### Forget (T-019)

What the first review found, all fixed before the merge and pinned by tests in `tests/integration/test_forget.py`:

| Was | Now | Test |
|---|---|---|
| Forgetting a semantic memory left its fact `active`, still shown by `entity()` and export | The fact goes with its memory | `test_superseded_history_pointing_at_forgotten_is_retracted` |
| Forgetting an entity revived duplicates merged into it (`merged_into = NULL`) | Merged duplicates are forgotten with it | `test_entity_forget_takes_merged_duplicates` |
| `text_match` left the text in working-set items and goals, entity names and summaries, signal payloads, and `jobs.payload` (the commit's outcome and the forget's own `text_match`) | No copy in the content columns: in the test's tenant, a scan of every text, jsonb, array and tsvector column of every table finds nothing. The fixture puts the text only in content (memories, facts, entities, episodes' content and metadata, working sets, signals, job payloads); caller ids and episode senders are not covered (H-29, H-9) | `test_text_match_leaves_no_copy_anywhere`, `test_redacted_forget_payload_reruns_as_noop`, `test_queued_commit_holding_the_text_is_failed` |
| `text_match="a"` deleted every memory, and "Can" matched "cancel" | Folded, at least 3 characters, whole words only; LIKE wildcards are literal. A common 3-letter word is still accepted (H-31) | `test_short_or_partial_text_match_cannot_wipe_a_tenant` |

Checked clean by the review:
- `confirmed=True` is required at the API (409) and again in the job handler.
- The delete is one transaction under `COMMIT_LOCK`, so a crash rolls back. A re-claimed job is a no-op.
- All SQL is parameterised, and table names go through `sql.Identifier`.
- The `memory.forgotten` outbox event carries counts and a selector hash only (I8). The hash itself is a guessing oracle (H-30).
- Tenants stay isolated.

Remaining, ranked:

- **H-21 (medium): a commit already running when a forget starts can write the forgotten text afterwards.**
  - The running commit holds its payload in memory and waits for the commit lock. The forget fails only queued commit jobs.
  - Proposed task: "Commit re-reads its job under the commit lock and stops if a forget redacted it".
- **H-29 (medium): `text_match` does not reach episode senders or caller ids.**
  - Episodes match on `content_folded` and `metadata` only (`archive/forget/core.py`), never `actor`.
  - Forgetting a person by name therefore leaves every episode they sent (a WhatsApp or email sender) with its content, unless the body names them.
  - The name also stays where callers put it:
    - task ids (`episodes.task_id`, `working_sets.task_id`);
    - outcome ids (`provenance.outcome_id`, `jobs.dedupe_key`);
    - `jobs.result`;
    - the `memory.committed` outbox payload.
    These extend H-9.
  - Reproduced by the T-021 reviewer: after `text_match="Selma"`, a full scan still found "Selma" in those seven columns.
  - Proposed task: "Forget matches `episodes.actor` (delete or redact those episodes) and redacts caller ids that contain the text".
- **H-30 (low): the selector hash is unsalted sha256 over the raw `text_match`.**
  - It is stored in the `memory.forgotten` event (Axiom's audit log, ADR-0006) and in the redacted forget job.
  - Anyone holding the audit log can confirm a guessed forgotten name. The reviewer's probe matched "Selma" and rejected two other names.
  - Proposed: a keyed hash (HMAC with a per-tenant secret) or a hash over ids only. ARCHITECTURE §10 says only "selector hash", so either fits.
- **H-31 (low, irreversible): a common 3-letter word still matches most memories.**
  - Examples: "the", "and", Turkish "bir".
  - It needs `confirmed=True`, but the loss cannot be undone.
  - Proposed on BOARD: a stopword list or a match-count cap that asks for re-confirmation.
- **H-22 (low): with `entity_ids`, a shared memory survives as the contract says.**
  - Only the forgotten id is removed from it, so its text, and a consolidation summary quoting it, can still name the entity. This is documented in `archive/forget/core.py`.
  - `text_match` removes the name everywhere.
- **H-23 (low): the job layer cannot hard-delete.**
  - A forgotten outcome's `jobs` row survives as `{"redacted": true}`, and the `outbox_events` rows carry ids only.
  - Neither holds content (caller ids aside, H-29), and nothing prunes old rows (H-8's backup procedure should include a retention rule).
  - Pruning has a cost: the surviving commit row's `dedupe_key` is what stops a re-sent outcome with the same `outcome_id` from re-inserting forgotten content. A prune has to keep that protection, for example a tombstone of the key.
- **H-27 (low): a forget deletes rows, but Postgres keeps the old tuples.**
  - They stay in WAL and free space until vacuum and checkpoints recycle them, and in every backup taken before the forget.
  - This is ADR-0010's threat T6. Only per-tenant key destruction would close it, and the ADR does not adopt that.
  - The forget path runs no `VACUUM`. Proposed: "after a forget, `VACUUM` the touched tables and record the forget so a restore from an older backup re-applies it".
  - Still owed: ADR-0010 follow-up step 7 puts this residue note in docs/RUNBOOK.md, which has nothing on forget yet.
- **H-24 (info): forgetting a current fact retracts the one it superseded.**
  - The person then has no current value for that predicate. This is conservative and documented.

### Export (T-019)

The review found, all clean:
- The GraphBundle carries no episode text, only `episode_count`.
- It excludes merged entities and superseded or retracted facts.
- Facts appear only between exported entities.
- Depth is clamped to 0..2, and the bundle records the clamped depth.
- A bundle seeded with another tenant's entity id leaks nothing.

Export has no HTTP route (API.md lists it in the library table only).

### Client SDK (T-017)

The review found:
- The token travels only in `Authorization: Bearer`. It never appears in URLs, exception text or debug logs (probe).
- Path segments are percent-encoded.
- Only GETs and `commit` are retried, with no retry on 4xx.
- `commit_status` on a non-commit job raises `JobNotFound`, as the library does. Round 1 found it returning a made-up status; that is fixed.

Remaining:
- **H-25 (low): ids containing `/`, or equal to `.` or `..`, cannot reach their routes.**
  - Entity names such as "CI/CD" are an example.
  - The cause is server side: Starlette decodes `%2F` before matching, and httpx removes dot segments.
  - This is on BOARD Proposed as an API.md change.
- **H-28 (low): `ArchiveClient` accepts any `base_url`, plain `http` to a remote host included.**
  - The bearer token would then cross the network unencrypted. The deployment is loopback or Tailscale only (ADR-0009), which encrypts the hop.
  - The SDK does not check this. Proposed: refuse `http://` unless the host is loopback or a `.ts.net` name.
- **Checked clean:** the client never logs request bodies, and does not retry non-idempotent calls (review probe).
- **H-32 (low): httpx logs every request URL at INFO,** for example `HTTP Request: GET .../v1/persons/<pid>/entities/<name>`.
  - An orchestrator logging at INFO therefore records person ids and entity names. This is the client-side twin of H-7. The token is not exposed.
- **H-26 (info): differences from the library are documented in the client's module docstring.**
  - Transport errors surface as `httpx.TransportError`.
  - The SDK defines its own `Unauthorized` and `JobNotFound` classes.
  - `job_status` answers `CommitStatus` for commit jobs.

## Performance at 100k memories

Measured by the manager. Machine: the manager's build container (Linux x86_64, 4 vCPU, 15 GB RAM), NOT the VPS. Database: the local stand-in for `archivedev` (PostgreSQL 16.15, pgvector 0.6.0), default Postgres settings. Every number below comes from the files in `evals/reports/hardening/2026-11-07/`. All timings are warm-cache: each probe runs after warm-up calls or after an earlier probe on the same tenant. A cold HNSW index was much slower in the second reviewer's first run (median 96.8 ms, max 526.7 ms for the vector subquery, against 2.2 to 2.5 ms on reruns), so the first recalls after a restart will be slower than these figures.

Data (`scripts/bench_100k.py`): 60 outcomes committed through the real pipeline, then 100,000 memories in total bulk-loaded by SQL with Turkish and English sentences (55% episodic, 30% semantic, 10% procedural, 5% summary), 0 to 3 entity links each, 15,140 facts over 3,019 entities, and a 384-d vector per memory with its HNSW index. The database is 456 MB. The 384-d hash embedder stands in for MiniLM-L12 (same dimension and index). MiniLM's own query embedding adds p95 8.9 ms (`context/research/embedder-selection.md`), which the recall rows below do not include. The synthetic corpus is dense: 10 person names and 8 cities recur in most sentences, so full-text and graph matches cover more rows than real memories probably would (UNVERIFIED for real data).

Commands: `env/bin/python scripts/bench_100k.py --n 100000 --reps 100 --prefix archive_t_bench100k1 --out evals/reports/hardening/2026-11-07/bench-100k.json` (load 196.5 s, log in `bench-100k.log`), then `scripts/bench_100k_split.py`, `scripts/bench_100k_explain.py` and `scripts/bench_100k_variants.py` with `archive_t_bench100k1`, against the same tenant (outputs `split-100k.txt`, `explain-100k.txt`, `variants-100k.txt`), and `scripts/bench_100k_commit.py archive_t_bench100k1 --n 30` (output `commit-100k.txt`). Drop the tenant afterwards with `scripts/drop_test_dbs.py --prefix archive_t_bench100k1 --older-than 0`.

| Operation | n | p50 ms | p95 ms | Budget p95 | |
|---|---|---|---|---|---|
| `log_episode` | 100 | 1.3 | 1.9 | 30 ms | within |
| `commit` (accept) | 100 | 1.0 | 2.7 | 50 ms | within |
| `commit` (processed, accept to done) | 30 | 62.7 | 1104.7 | 10 s | within, at 11% of budget (`commit-100k.txt`) |
| `recall` (k=10) | 100 | 609.8 | 1328.6 | 300 ms | **over, 4.4x** |
| `recall` with `entities` | 100 | 651.2 | 1305.4 | 300 ms | **over, 4.4x** |
| working set add | 100 | 1.7 | 2.4 | 50 ms | within |
| working set get | 100 | 0.7 | 0.9 | 50 ms | within |
| `rehydrate` (4k budget) | 33 | 216.6 | 357.5 | 400 ms | within, at 89% of budget (it runs two recalls) |

These are library calls (no HTTP). UNVERIFIED (inferred, not measured here): comparing the M1 demo's HTTP numbers with library numbers suggests the HTTP layer adds a few ms per call.

`commit` processed: each outcome carries three learnings (a functional `lives_in` on an existing person and city, so supersession runs; a `knows` to a new entity; one without a subject), and its job runs right after the accept (`drain(limit=1)`), so there is no worker idle poll in these numbers. The spread (p50 63 ms, p95 1,105 ms, max 1,531 ms) is not explained by this run; a per-step split is part of the H-20 follow-up.

### Worst three and why

1. **recall, p95 1,329 ms (budget 300).** The three retrievers run in parallel, so recall takes as long as the slowest one plus ranking. Median and max per retriever over 24 calls, 8 queries run 3 times each (`split-100k.txt`; its `n` column is the result count, 50):

   | Retriever | median ms | max ms |
   |---|---|---|
   | graph | 476.3 | 845.2 |
   | full-text | 313.9 | 465.0 |
   | vector | 56.5 | 66.4 |
   | entity linking (inside graph) | 14.5 | 19.4 |

   The causes, from `EXPLAIN (ANALYZE)` (`explain-100k.txt`):
   - **Graph** (`archive/recall/service.py:162-189`): depth-2 expansion from 2 seed entities reached 301 entities. `entity_ids && <301 ids>` then matched 14,167 memories. The planner chose a seq scan over all 100k rows (261.9 ms). All 14k rows, each with `word_similarity` computed, go back to Python to be sorted. Depth 1 with the ranking and `LIMIT` in SQL: median 29.6 ms, max 57.2 ms (`variants-100k.txt`).
   - **Full-text** (`service.py:120-137`): the `tsv @@ tq OR q <% text_folded` filter matches about 25k of the 100k rows, so the planner chooses a parallel seq scan and computes `ts_rank_cd` + `word_similarity` on every match (382.6 ms). Both GIN indexes are usable: with `enable_seqscan = off` the second reviewer got a BitmapOr of `memories_tsv_idx` and `memories_text_folded_idx` at 154.9 ms, about half the recall budget for one retriever, because every match is still ranked. A `UNION` of two capped, index-backed candidate sets brings the median down to 124.4 ms, but the max stays at 390.6 ms: `ts_rank_cd` still ranks every match of a common term. It needs a cap that does not rank everything, for example GiST trigram KNN (`<<->`) for the fuzzy side.
   - **Vector** (`service.py:110-113`): `ORDER BY e.vec <=> q, m.text_folded, m.valid_from` has tie-break columns (added in T-012 for deterministic replays), so pgvector cannot use the HNSW index. Every recall computes the distance to all 100k vectors and sorts them (58.3 ms in `explain-100k.txt`; it grows linearly with the tenant). An HNSW subquery ordered by distance alone, with the ties sorted in an outer query, takes 2.0 ms median and 3.7 ms max (`variants-100k.txt`), with the same determinism (the tie-break moves outside). Caveat: in that variant run `hnsw.ef_search` was left at pgvector's default 40, so it returned 40 rows, not 50. The shipped code sets 100.
2. **recall with `entities`, p95 1,305 ms (budget 300, 4.35x).** The same retrievers; the named entities are added to the graph seeds, so the cause and the fix are those of 1.
3. **rehydrate, p95 358 ms (budget 400, 89%).** Inside the budget, but it runs one recall per kind (semantic, procedural) with `kinds` filters, so it inherits recall's scans. Fixing recall fixes it. With the real embedder, two query embeddings add up to about 18 ms.

Every other budget is far inside its limit at 100k. As a share of budget: `commit` processed 11%, `log_episode` 6.3%, `commit` accept 5.4%, working set add 4.8%, working set get 1.8%. The write path is not at risk at this size.

Not measured here: entity resolution with many more entities (this tenant has 3,019; at 100k entities the trigram `word_similarity(...) >= t` form in `link_entities` and `graph/resolve.py` is a seq scan, the same pattern as full-text). Concurrent load, and the VPS CPU shared with Nebula, RM and claude-tasks, are also not measured (Unal: rerun `scripts/bench_100k.py` on the VPS against the dev cluster).

Finding **H-20 (blocking)**: recall misses its p95 budget 4.4x at 100k memories, so Axiom-AGI's per-turn recall would take over a second for a long-lived person. Proposed task: "Recall at 100k: index-backed retrievers (HNSW subquery, capped full-text/trigram candidates, graph fan-out cap with ranking and LIMIT in SQL) plus a 100k latency test in CI-optional form". Acceptance: recall p95 at most 300 ms on `scripts/bench_100k.py`, and the seed eval gate unchanged (R11, `--repeat 3` identical).
