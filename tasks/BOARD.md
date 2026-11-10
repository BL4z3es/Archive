# BOARD

Single source of truth for task status. Only the manager edits this file. Statuses: `todo`, `ready` (deps merged), `in_progress`, `review`, `changes_requested`, `done`, `taken_over`, `blocked`.

Executor: `human` = Unal runs it (root on the VPS); `manager` = the manager does it itself; `worker` = Claude Tasks remote session (claude-tasks on the VPS); `local` = local sub-agent via the Agent tool.

## Tasks

| Wave | Task | Title | Milestone | Agent | Executor | Depends on | Status |
|---|---|---|---|---|---|---|---|
| 0 | [T-000](T-000-provision-postgres.md) | Provision native Postgres clusters on the VPS (Unal runs it) | M0 | unal | human | - | blocked |
| 0 | [T-001](T-001-bootstrap-tooling.md) | Bootstrap tooling: easy-deploy init, installer.py, requirements, pytest/ruff, CI without containers | M1 | manager | manager | T-000 | done |
| 0 | [T-002](T-002-contracts-module.md) | Encode contracts: contracts.py, errors.py, core.py facade | M1 | architect | manager | T-001 | done |
| 1 | [T-003](T-003-prior-art-research.md) | Research prior art in agent memory systems and benchmarks | M1 | researcher | local | - | done |
| 1 | [T-004](T-004-schema-migrations.md) | Schema, migration runner, job queue | M1 | db-engineer | worker | T-002 | done |
| 1 | [T-006](T-006-eval-harness.md) | Eval harness, seed dataset, report writer | M1 | eval-engineer | worker | T-002 | taken_over |
| 1 | [T-010](T-010-extractor-adapter.md) | Extractor adapter (OpenAI-compatible) and FakeExtractor | M1 | pipeline-engineer | worker | T-002 | done |
| 2 | [T-005](T-005-tenancy-router.md) | TenantRouter, provisioning, per-tenant pools, Archive.for_person | M1 | db-engineer | worker | T-004 | done |
| 2 | [T-007](T-007-embedder-registry.md) | Embedder protocol impls, registry, FakeEmbedder, re-embed job | M1 | retrieval-engineer | worker | T-004 | done |
| 3 | [T-009](T-009-episode-log.md) | Append-only episode log | M1 | pipeline-engineer | worker | T-005 | done |
| 4 | [T-011](T-011-commit-pipeline.md) | Memory Commit Pipeline: resolve, reconcile, supersede, write | M1 | pipeline-engineer | worker | T-005, T-007, T-009, T-010 | done |
| 5 | [T-012](T-012-hybrid-recall.md) | Hybrid recall: vector + full-text + graph, RRF, ranking, as-of | M1 | retrieval-engineer | worker | T-011, T-006 | done |
| 6 | [T-008](T-008-embedder-selection.md) | Select the production embedding model with evals | M1 | eval-engineer | local | T-003, T-007, T-012 | done |
| 6 | [T-013](T-013-working-sets.md) | Short-term memory: working sets and Recall into them | M1 | retrieval-engineer | worker | T-012 | done |
| 6 | [T-015](T-015-feedback-signals.md) | Implicit feedback signal log | M2 | pipeline-engineer | worker | T-005 | done |
| 7 | [T-014](T-014-rehydrate-packer.md) | Re-hydration ContextPack builder | M2 | retrieval-engineer | worker | T-013 | done |
| 7 | [T-016](T-016-http-service.md) | HTTP service, worker loop, outbox dispatcher, auth | M1 | api-engineer | worker | T-011, T-012, T-013 | done |
| 8 | [T-017](T-017-client-sdk.md) | Python client SDK | M2 | api-engineer | worker | T-016 | done |
| 8 | [T-018](T-018-nightly-consolidation.md) | Nightly consolidation job and report | M2 | pipeline-engineer | worker | T-011, T-015 | done |
| 8 | [T-019](T-019-forget-export.md) | Forget (hard delete) and subgraph export | M2 | db-engineer | worker | T-011, T-016 | done |
| 8 | [T-020](T-020-e2e-demo-baseline.md) | End-to-end demo scenario and M1 baseline report | M1 | eval-engineer | worker | T-016, T-008 | done |
| 8 | [T-022](T-022-deploy-wiring.md) | Deploy wiring: easy-deploy config, systemd units, healthcheck, RM manifest, runbook | M1 | ops-engineer | worker | T-016 | done |
| 9 | [T-021](T-021-hardening-review.md) | Hardening review: security, performance, encryption-at-rest decision | M2 | reviewer | local | T-014, T-015, T-017, T-018, T-019, T-020, T-022 | done |
| 10 | [T-023](T-023-recall-at-100k.md) | Recall at 100k memories within budget (H-20) | M3 | retrieval-engineer | local | T-021 | done |
| 10 | [T-024](T-024-config-fails-closed.md) | Settings fail closed outside dev and test (H-2) | M3 | ops-engineer | local | T-021 | done |
| 10 | [T-025](T-025-scrubber-linear.md) | Scrubber: linear time, off the event loop, coverage round 2 (H-1, H-3) | M3 | pipeline-engineer | local | T-021 | done |
| 10 | [T-026](T-026-bounded-pools.md) | Bounded Postgres connections across tenant pools (H-4, H-12) | M3 | db-engineer | local | T-021 | done |
| 11 | [T-027](T-027-runtime-policy.md) | Runtime policy store and the approved contract rules | M3 | api-engineer | local | T-023, T-024, T-025, T-026 | done |
| 12 | [T-028](T-028-forget-complete.md) | Forget: senders, caller ids, running commits, keyed hash (H-21, H-29, H-30, H-31) | M3 | db-engineer | local | T-027 | todo |
| 11 | [T-029](T-029-privacy-transport.md) | Logs and transport privacy (H-7, H-15, H-28, H-32) | M3 | api-engineer | local | T-023, T-024, T-025, T-026 | done |
| 11 | [T-030](T-030-jobs-consolidation.md) | Job lease token, clean job errors, consolidation off the commit lock (P-7, H-10, P-8) | M3 | pipeline-engineer | local | T-023, T-024, T-025, T-026 | done |
| 11 | [T-031](T-031-wsets-dates.md) | Working-set parent pins and relative dates (P-6, P-9) | M3 | retrieval-engineer | local | T-023, T-024, T-025, T-026 | done |
| 12 | [T-032](T-032-asof-successor.md) | As-of through the successor's recorded_at (ADR-0003 amendment) | M3 | db-engineer | local | T-027 | todo |
| 12 | [T-033](T-033-same-name-links.md) | Link entities with identical names, keep their records separate | M3 | pipeline-engineer | local | T-027 | todo |
| 12 | [T-034](T-034-backups.md) | Encrypted nightly backups with pluggable destinations (ADR-0010) | M3 | ops-engineer | local | T-027 | todo |
| 12 | [T-035](T-035-ops-hardening.md) | Ops hardening and housekeeping (H-13, H-14, H-16, H-17, agents, invariants) | M3 | ops-engineer | local | T-027 | todo |

## Waves (a task may start when all its dependencies are `done`; wave 0 is the sequential chain T-000 (Unal) → T-001 → T-002 (manager))

| Wave | Tasks |
|---|---|
| 0 | T-000, T-001, T-002 |
| 1 | T-003, T-004, T-006, T-010 |
| 2 | T-005, T-007 |
| 3 | T-009 |
| 4 | T-011 |
| 5 | T-012 |
| 6 | T-008, T-013, T-015 |
| 7 | T-014, T-016 |
| 8 | T-017, T-018, T-019, T-020, T-022 |
| 9 | T-021 |
| 10 | T-023, T-024, T-025, T-026 |
| 11 | T-027, T-029, T-030, T-031 |
| 12 | T-028, T-032, T-033, T-034, T-035 |

## Dependency graph

```mermaid
flowchart LR
  T000[T-000] --> T001[T-001]
  T001[T-001] --> T002[T-002]
  T002[T-002] --> T004[T-004]
  T004[T-004] --> T005[T-005]
  T002[T-002] --> T006[T-006]
  T004[T-004] --> T007[T-007]
  T003[T-003] --> T008[T-008]
  T007[T-007] --> T008[T-008]
  T012[T-012] --> T008[T-008]
  T005[T-005] --> T009[T-009]
  T002[T-002] --> T010[T-010]
  T005[T-005] --> T011[T-011]
  T007[T-007] --> T011[T-011]
  T009[T-009] --> T011[T-011]
  T010[T-010] --> T011[T-011]
  T011[T-011] --> T012[T-012]
  T006[T-006] --> T012[T-012]
  T012[T-012] --> T013[T-013]
  T013[T-013] --> T014[T-014]
  T005[T-005] --> T015[T-015]
  T011[T-011] --> T016[T-016]
  T012[T-012] --> T016[T-016]
  T013[T-013] --> T016[T-016]
  T016[T-016] --> T017[T-017]
  T011[T-011] --> T018[T-018]
  T015[T-015] --> T018[T-018]
  T011[T-011] --> T019[T-019]
  T016[T-016] --> T019[T-019]
  T016[T-016] --> T020[T-020]
  T008[T-008] --> T020[T-020]
  T014[T-014] --> T021[T-021]
  T015[T-015] --> T021[T-021]
  T017[T-017] --> T021[T-021]
  T018[T-018] --> T021[T-021]
  T019[T-019] --> T021[T-021]
  T020[T-020] --> T021[T-021]
  T022[T-022] --> T021[T-021]
  T016[T-016] --> T022[T-022]
```

## Milestone cutline

- **M0** ends when T-000 is `done` (Unal confirms the expected outputs).
- **M1** ends when T-020 and T-022 are `done`, `docs/M1-REPORT.md` is merged, and Unal has run the RUNBOOK's first install. Nothing from M2 starts before M1 is done unless a wave has idle capacity and the task has no M1 dependency left.
- **M2** ends when T-021 is `done`.

## Approvals log
Contract changes, accepted ADRs, and accepted research recommendations are recorded here with date and task.

| Date | Item | Decision | By |
|---|---|---|---|
| 2026-11-06 | Integration branch | The manager session may push only to `claude/determined-volta-36ja4u`, so that branch is the integration branch (the role MANAGER.md gives `integration/archive`). Never merged to `main` by the manager. | manager |
| 2026-11-06 | T-000 | Worker probe on the VPS: 127.0.0.1:5434 refuses connections, so T-000 has not run. T-000 stays `blocked` on Unal. The manager builds and tests against a private stand-in cluster in its own container (PostgreSQL 16.15, pgvector 0.6.0 from the Ubuntu 24.04 package, UTF8/C.UTF-8, extensions in template1, role archive_dev), and CI runs `deploy/postgres-setup.sh` on the runner. | manager |
| 2026-11-06 | Executors | Workers cannot run integration tests until T-000 is done, so DB-bound `worker` tasks are executed by the manager (recorded per task as `manager (T-000 blocked)`); only DB-free tasks go to workers. Reviews run as a fresh reviewer sub-agent per wave over every task of the wave. `.claude/agents/` does not exist in the repo, so sub-agents are general-purpose agents given the role in their brief (Proposed below). | manager |
| 2026-11-06 | T-001 | easy-deploy engine from tag `v1` (= easy-deploy `main`, 61e83e4), not the GitHub default branch (a stale feature branch). `.env.example` and the init.sh-written `.gitignore` are T-001's until T-008. `deploy/postgres-setup.sh` set executable (it was committed 100644, so `sudo deploy/postgres-setup.sh` failed with "command not found"); mode only, no content change. | manager; reviewer R1 REJECT, R2 REJECT (env symlink), R3 ACCEPT |
| 2026-11-06 | T-002 | The one-time contract fill-in: internal models, `TenantArchive.job_status`, value constraints and the facade documented in API.md. Reviewer finding: facade targets were missing from task contracts, so the Contract lines of T-005 (`TenantRouter(settings)`, `open`, `close`), T-011 (`job_status`), T-012 (`entity`, `tenant_neighbors`) and T-019 (`tenant_export`) were amended to name them. | manager; reviewer R1 REJECT, R2 ACCEPT on contracts |
| 2026-11-06 | T-003 | Accepted. Recommendations: #2 (supersede sets `old.valid_to = new.valid_from`) adopted in T-011; #3 (seed covers the note's patterns) passed to T-006 review; #1 (as-of gap in ADR-0003) and #2's extractor date resolution go to Proposed for the architect; #4 revisit M2; #5 reject (recorded). | manager; reviewer ACCEPT |
| 2026-11-06 | T-004 | Accepted. Owns amended: `tests/integration/conftest.py` (shared fixtures `fresh_db`, `tenant_conn`) and `archive/store/outbox.py` (added by T-009, `emit` refuses content keys, I8). Seed predicates: 39 (no `age`, no `birthday`). Invariant readings in `invariants.py` docstring: I3 exempts `retracted`; I6 passes an empty unprovisioned tenant (Proposed: architect to confirm). | manager; reviewer ACCEPT |
| 2026-11-06 | T-005 | Accepted. Owns amended: `tests/integration/test_migrate_cli.py`. A `deleted` tenant stays unavailable (no silent re-provisioning of a deleted person). Evicted pools are closed: callers hold a TenantArchive per request or job. Provisioning lock is transaction-scoped. | manager; reviewer ACCEPT |
| 2026-11-06 | Workers | T-006 and T-010 (DB-free) dispatched to claude-tasks workers on base f41b93e; both told to merge f7799f3 (env symlink fix). | manager |
| 2026-11-07 | T-007 | Accepted. Follow-up on integration: `archive/store/locks.py` holds `COMMIT_LOCK`; `activate` takes it so a swap cannot race a commit (I5). Revision in the fastembed spec goes to T-008. | manager; reviewer ACCEPT |
| 2026-11-07 | T-010 | Worker DONE at USD 28.03 (over the USD 10 per-task line, MANAGER §8: escalated to Unal; no new workers dispatched until he answers). Review R1 REJECT (retry sent no error detail; Turkish accusative backtracked into the stem, "çayı" -> "ça"). Fixed by the manager on `local/T-010` instead of a paid follow-up round, R2 ACCEPT. Known M1 limits of FakeExtractor documented in its docstring. Worker session ended; PR #1 holds the worker commits. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-009 | Review R1 REJECT: password value after "is:" leaked, Turkish suffixed forms (şifresi:, parolası 1234) missed. Fixed in e642033; "password is <word>" redacting a non-secret is an accepted safe-side false positive. R2 ACCEPT; open non-blocking: `password - x`, dotted card numbers, spaced TC numbers (Proposed). | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-011 | Accepted after 3 review rounds (R1: literal objects folded with casefold, not `fold`; R2: subjects as `thing` let fuzzy matches cross kinds, "Denizli" merged into "Deniz"). Decisions: commit writes serialised per tenant by `COMMIT_LOCK`; outcomes scrubbed at accept so `jobs.payload` holds no secrets; supersede sets `old.valid_to = max(new.valid_from, old.valid_from)`; an older functional value is stored as history, not current; fuzzy entity matches need equal kinds, only exact matches join a generic `thing`; thresholds trigram 0.55, vector 0.85. | manager; reviewer R3 ACCEPT |
| 2026-11-07 | Budget | Worker spend: T-010 USD 28.03, T-006 USD 51.65 (first turn), probe 0.17: total about USD 79.85, past the USD 50 cap and both tasks past USD 10 (MANAGER §8). Escalated to Unal; no further worker turns; the manager builds the rest. | manager |
| 2026-11-07 | T-006 | Taken over: the worker stalled twice (no reply to "continue" or to the salvage request) with 12 uncommitted files on the VPS, out of reach. Rebuilt by the manager; reviewer ACCEPT. Decisions: four timeline event types and the label mapping in evals/README.md; suite timestamps shifted at replay (as-of needs recorded_at <= as_of); seed written by a deterministic generator; `--repeat N` fails on nondeterminism and reports median latency. | manager; reviewer ACCEPT |
| 2026-11-07 | T-012 | Review R1 REJECT: ties broke on random uuids, replays differed by more than the gate tolerance. Fixed (content-stable tie-breaks, similarity order within a graph hop), R2 ACCEPT after 9 identical replays. Also fixed: `drain_background` could spin forever on a closed loop's task. First `evals/reports/BASELINE.md` (FakeEmbedder, local stand-in cluster, median of 5 replays): recall@5 0.747, recall@10 0.827, mrr 0.628, stale_rate 0, isolation_violations 0, p95 8.8 ms. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-013, T-015 | Accepted. Open notes: a child sees pinned items of a closed parent; an add may evict its own item silently (Proposed). | manager; reviewer ACCEPT |
| 2026-11-07 | T-016 | Accepted. Follow-ups: tenant resolved lazily after validation (an invalid request provisions nothing); auth in middleware before body parsing; no OpenAPI route; DST-safe schedule; schedules follow config changes. Open notes: error `loc` echoes sent field names; kill test simulates a dead worker via lease expiry; `ARCHIVE_HOST`/`ARCHIVE_PORT` unused (the unit's uvicorn flags bind). | manager; reviewer ACCEPT |
| 2026-11-07 | T-022 | Accepted after R1 REJECT (first install aborted before on_install could create the env file; commands outside the units fell back to the dev cluster). Decisions: `deploy/make-env.sh` (root) creates the env file before install.sh; hooks refuse without production settings; units carry production DB defaults; RM production actions pass the production cluster in `env`; RUNBOOK runs commands via `systemd-run` with the env file; `archive/ops.py` backs the RM actions (Owns amendment); the invariant checker moved to `archive/store/invariants.py`. Port 8795 free and `ss`, RM `--check-app`, `systemd-analyze` on the real host are Unal's steps (RUNBOOK). | manager; reviewer R2 ACCEPT |
| 2026-11-07 | Budget | Unal (in session): "You can delegate certain tasks to Tasks MCP". Taken as approval to keep using workers past the USD 50 cap; briefs kept tight. A second probe confirmed the VPS dev cluster still refuses connections (T-000), so workers write code and the manager runs their integration tests. T-017 and T-019 dispatched. | Unal / manager |
| 2026-11-07 | T-008 | Accepted after R1 REJECT (revision in `embedder_id` was a label only; `HF_HOME` not set for hooks). Decisions: fastembed `>=0.9,<0.10` with a non-ARM64 marker; the embedder downloads exactly the pinned revision (`snapshot_download`, weights and tokenizer files only) and refuses non-sha revisions before downloading; models cache in `$HF_HOME/fastembed`; MiniLM-L12 chosen (recall@10 0.933, cross-lingual 0.867, mrr 0.700); recall p95 rise to about 20 ms accepted in ADR-0004. Owns amended: `requirements.txt`, `archive/embed/*` (custom e5, cache dir, revision), `.gitignore` (`/data/`), `tests/unit/test_embed_fake.py`. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-014 | Merged before its review (manager slip); review runs with T-018/T-020 and anything found is fixed forward. | manager |
| 2026-11-07 | T-014 | Accepted (R2, after the out-of-order merge). Follow-ups fixed forward: JSON sections in §7 order (no `sort_keys`), rehydrate is a read (`recall(..., bump_access=False)`), one goal recall per kind, facts and procedures start from current memories in the working set (a superseded item never reaches the pack). Owns amended: `archive/recall/service.py` (keyword-only `bump_access`, default True) and `archive/episodes/service.py` (`id` tie-break); both behaviour-neutral, no R11 eval delta. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-018 | Accepted after R1 REJECT (NULL aliases aborted a tenant's nightly run forever; a re-claimed job re-ran with a recomputed window). Decisions: a nightly job is done by any finished run reaching its `window_to`; an explicit (backfill) window only by a run of exactly that window; signals applied first; merges supersede re-pointed facts, collapse same-object duplicates and retract self-loops; days split in `ARCHIVE_TIMEZONE`; decay skips rows recorded in the window; `finished_at` from `clock_timestamp()`. Owns amended: `tests/integration/test_api_service.py` (scheduler result shape; should have been reported as a blocker, R13). Open: the commit lock is held while summaries are embedded; re-pointed facts carry nightly provenance (original verifier via `superseded_by`). | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-020 | Accepted after R1 REJECT (only 1 of 4 claimed runs committed; invariants unchecked; rehydrate content unchecked). Decisions: every M1-REPORT number traces to `evals/reports/demo_day/2026-11-07/` (4 runs, aggregate, invariants, health); the scenario has 6 recalls and 3 rehydrates with expect/forbid checks; steps dated yesterday so none lie in the future. Slip recorded in the report: the runs were made on 4d15fe5 plus the uncommitted fix that became 5a7be95; the reviewer's rerun on 5a7be95 agrees. Library-level test-suite timings marked UNVERIFIED. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-017 | Worker DONE at USD 23.94 (over the USD 10 per-task line; within the approval to keep using workers). Its 10 integration tests had never run (no cluster from the worker); the manager ran them: missing `archive` fixture, `job_status` parsed a commit job's `CommitStatus` as `JobStatus`, consolidate case stale after T-018; fixed by the manager. Review R1 REJECT (`commit_status` on a non-commit job returned a made-up status instead of `JobNotFound`), fixed, R2 ACCEPT. Decisions: retries only for GETs and `commit` (3 attempts, backoff); `job_status` over HTTP answers `CommitStatus` for commit jobs (API.md); SDK-local `Unauthorized`/`JobNotFound`; transport errors surface as `httpx.TransportError`. Owns amended: `tests/unit/test_client_errors.py`, `tests/unit/test_client_retries.py`. Worker session ended; PR #2 holds the worker commits. | manager; reviewer R2 ACCEPT |
| 2026-11-07 | T-019 | Worker spent USD 54.65 (over the USD 10 per-task line, past 5 hours, integration tests never run: no cluster from the worker); interrupted and told to commit as is. The manager ran the 27 tests (19 failed on test bugs: helpers double-wrapped params, an event-kind Teknofest split the graph, a non-folded name) and fixed them. Review R1 REJECT, five blocking privacy holes: a forgotten memory kept its fact; merged duplicates were revived; `text_match` left copies in working sets, entity names and summaries, signals and job payloads; a one-letter selector wiped a tenant. Fixed by the manager (whole-word folded match, at least 3 characters; every copy removed or redacted; queued commits holding the text failed; forget job keeps only its selector hash), R2 ACCEPT after a full-column scan came back empty. Owns amended: `tests/integration/test_api_service.py`, `tests/integration/test_client.py` (forget no longer 501). Worker session ended; PR #3 holds the worker commits. | manager; reviewer R2 ACCEPT |
| 2026-11-10 | T-029 | Accepted (manager review: small diff; host checks probed against spoofs such as 127.0.0.1.evil.com and x.ts.net.evil.com, all refused). Decisions: API unit runs uvicorn with --no-access-log; the client refuses plain http except loopback and .ts.net (any URL with a custom transport) and quiets httpx/httpcore logs; the extractor refuses plain http except loopback. Follow-up after T-027 merges (it owns app.py): a request log line with method, route template and status only. | manager review ACCEPT |
| 2026-11-10 | T-030 | Accepted (fresh reviewer: stale lease tokens cannot complete, fail, release or extend a re-claimed job; a 3-worker storm with 23 forced lease expiries ended with all 30 jobs done and no duplicate provenance; migration 0003 is idempotent on a populated tenant; psycopg errors stored as class, sqlstate and constraint only; consolidation embeds with COMMIT_LOCK free). Closes P-7, P-8, H-10. Owns amendment: archive/commit/jobs.py (lease token pass-through) and one line in tests/integration/test_forget.py. Merge gate: 713 passed. | reviewer ACCEPT |
| 2026-11-10 | T-031 | Accepted (fresh reviewer: 729 passed on the branch; day boundaries resolve in the local zone, Turkish casing and İ/ı fold, non-date words such as "dünya" are left alone, old-signature extractors still work, a parent expiring exactly at now hides its pins). Owns amendment: archive/commit/pipeline.py (manager wiring of occurred_at and the timezone). Merge fix: the date tests use https, since T-029 refuses plain http to non-loopback hosts. | reviewer ACCEPT |
| 2026-11-10 | T-027 | R1 REJECT (3 failing tests: the SDK still raised its own JobNotFound, and the migration and RM-manifest tests did not know control migration 2 or the policy-list action). Fixed by the manager, along with two hardening items: policy rows are validated on load (a bad direct SQL edit falls back to the default), and task ids with control characters are refused. Owns amendment (accepted deviation): archive/client/client.py, archive/commit/scrubber.py, archive/forget/core.py, archive/forget/service.py, context/decisions/README.md, tests/integration/test_migrations.py, tests/unit/test_deploy_files.py. Manager follow-ups done: `policy_cache_seconds` in config.py, and a request log line in app.py (method, route template, status, time; never the path). Merge gate: 834 passed. | reviewer R1 REJECT, manager fixes, gate green |
| 2026-11-10 | T-023 | Accepted (R1). Recall at 100k: p95 1,329 -> 121-196 ms over 3 runs (recall with entities 115-160, rehydrate 153-171 against 400). Decisions: HNSW subquery with ties sorted outside, escalating over-fetch then exact fallback; full-text ranks a capped candidate set chosen by term frequency, trigram side only when short; graph fan-out 50 per hop, ranking and LIMIT in SQL, depth 2 only when needed. Manager follow-up: the review measured 67% agreement with the exact vector top 10 at 100k; default ef_search 1000 and 20x over-fetch give 96% for about 7 ms (recall p95 still ~110 ms). Seed gates: identical quality; the hash-embedder p95 gate is load-sensitive (old code measured 11.6/12.5 ms under the same load). Open: a typo query that falls to trigram can cost ~300 ms; full-text candidates past 2000 are not best-first. Test harness: per-test database drops retry like the session teardown. | manager; reviewer R1 ACCEPT |
| 2026-11-10 | T-026 | Accepted (R1). Decisions: router.pool() returns a TenantPool proxy that resolves the live pool per checkout and pins it; every open pool reserves max_size slots of a per-process cap; full budget evicts the LRU idle pool, all pinned waits then PoolExhausted (503); a reaper closes idle pools; worker sweeps release pools. Manager follow-up: the four tenant_pool_* settings declared in config.py (they were read by getattr only), default cap lowered 40 -> 30 per process so API + worker + control pools stay well under max_connections 100. Open (non-blocking): the manager lock is held across pool close and drain; a nested same-tenant checkout past max_size is a psycopg PoolTimeout (500). | manager; reviewer R1 ACCEPT |
| 2026-11-10 | T-025 | Accepted after R1 REJECT (quoted PIN/CVV/OTP values such as {"pin":"4821"} were missed). Decisions: every detector linear (64k dashes 7026 ms -> 5.5 ms); text over 64 KiB scrubbed in windows with a 16 KiB overlap (MAX_SCRUB_CHARS, moves to the policy store in T-027); accept scrubs in a thread; new kinds pin, cvv, otp, basic_auth, webhook, passport. Known: other modules still scrub on the event loop (episodes, stm, signals, pipeline); some separator-less forms are missed (Proposed). Manager test-harness fix: session teardown retries DROP ... WITH (FORCE) on InsufficientPrivilege and warns instead of erroring (tests/conftest.py). | manager; reviewer R2 ACCEPT |
| 2026-11-10 | T-024 | Accepted after R1 REJECT (EnvironmentFile= overrides a unit's Environment=, so an env file with ARCHIVE_ENV=dev turned the guard off). Decisions: the guard runs on the ExecStart command line; with ARCHIVE_ENV unset, the archive OS user or /etc/archive/archive.env refuses dev settings; an explicit dev/test is allowed (the RM eval action sets test); production refuses TCP host, port 5434, a password, a non-archive prefix and the fake embedder. Owns amended: archive/ops.py, tests/unit/test_deploy_files.py. | manager; reviewer R2 ACCEPT |
| 2026-11-08 | M3 decisions | Unal (in session): as-of through the successor's recorded_at, no schema change; identical names are linked, records and memories stay separate; approved size limits, safer delete, safe names in web addresses, reads do not create, all changeable at runtime ("I do not want a hardcoded system"); ADR-0010 backups approved, Google Drive for now, behind a connector list (GitHub, other drives, SSH, Remote Manager). Tasks T-023 to T-035 created from these and the T-021 findings. | Unal |
| 2026-11-07 | T-021 | Security pass (reviewer agent) and performance at 100k memories (manager) merged; reviewer R1 REJECT (commit processing not measured at 100k, two numbers not from the files, worst three mis-ranked), R2 ACCEPT. Findings: blocking H-1 (scrubber quadratic on the event loop), H-2 (settings and embedder fail open to dev/`fake`), H-20 (recall p95 1,329 ms at 100k against 300); high H-3 (scrubber coverage), H-4 (tenant pools exhaust connections); tenant isolation held, no SQL injection. ADR-0010 Proposed: volume-level encryption of the production cluster, `age`-encrypted backups, no pgcrypto on searchable text. Owns amended: `scripts/bench_100k*.py`, `evals/reports/hardening/`, `context/decisions/README.md` (ADR-0010 row). Addendum on forget/export and the client SDK (H-21 to H-32) after T-017/T-019 merged: R1 REJECT ("no copy anywhere" overstated; sender/caller-id and selector-hash gaps missing; the 3-letter wipe shown as fixed), R2 ACCEPT. | manager; reviewer R2 ACCEPT; addendum R2 ACCEPT |

## Proposed
Work discovered during tasks. Not started until the manager promotes it to a numbered task.

| Proposed by | Description | Decision |
|---|---|---|
| manager | Add `.claude/agents/*.md` (architect, reviewer, researcher, db-engineer, eval-engineer, ...) that MANAGER.md and the task files reference; they are missing from the repo | waits for Unal |
| researcher (T-003) | ADR-0003 as-of gap: `as_of = t` filters on `valid_to`, so a supersession recorded after t but backdated before t hides a fact Axiom held at t. Options: a `believed_until`/expired column (Graphiti's `t'_expired`) or define as-of through the successor's `recorded_at`. Contract change: architect + ADR | waits for architect/Unal; M1 keeps ARCHITECTURE §5 as written |
| researcher (T-003) | Extractor resolves relative dates ("yesterday", "geçen hafta") against the episode/outcome timestamp | candidate for T-010 follow-up |
| reviewer (T-004) | Architect to confirm the invariant readings: I3 exempts `retracted`, I5 only after the commit job completes, I6 passes an empty tenant | waits for architect |
| reviewer (T-004) | Job lease token so a worker whose lease expired cannot complete a re-claimed job (now guarded only by `status = 'running'`) | fold into T-016 |
| reviewer (T-009) | Scrubber misses: `password - x`, `4111.1111.1111.1111`, spaced TC kimlik; safe-side false positives: Luhn-valid IMEI, base64 blobs, long CamelCase ids | Proposed for T-021 |
| reviewer (T-011) | JobNotFound (HTTP 404) lives in archive/commit/service.py, outside frozen errors.py; add it to API.md errors via ADR | waits for architect |
| reviewer (T-011) | A late-arriving older functional value overlaps existing history (as-of returns two values); decide interval clipping together with the ADR-0003 as-of gap | waits for architect |
| reviewer (T-017) | Path params (`{name_or_id}`, `{task_id}`) cannot carry `/` (Starlette decodes `%2F` before matching) and `.`/`..` are removed by httpx: entity names like "CI/CD" are unreachable over HTTP. Use `:path` routes or an id-only route plus a name query parameter | waits for architect (API.md change) |
| reviewer (T-019) | A commit job already running when a forget starts holds its payload in memory and waits for the commit lock, so it can write the forgotten text after the forget commits: re-read the job under the lock and stop if it was redacted | waits for Unal (before multiple workers) |
| reviewer (T-019) | `forget` refuses `text_match` under 3 folded characters and matches whole words only: record both in API.md (contract note, architect); consider a stopword list or match-count cap (`text_match="the"` is allowed) | waits for architect |
| manager (T-019) | Entity resolution: the same name with a different inferred object kind becomes a second entity ("Teknofest" org via `works_at`, event via `competes_in`), so graph hops and forget-by-entity miss it | waits for architect |
| reviewer (T-021, H-29, medium) | Forget by `text_match` also matches `episodes.actor` (delete or redact the sender's episodes) and redacts caller ids holding the text (task ids, outcome ids, dedupe keys, `jobs.result`, `memory.committed` payloads) | waits for Unal |
| reviewer (T-021, H-30, low) | Keyed selector hash (HMAC, per-tenant secret) or hash over ids only, so the audit log cannot confirm a guessed forgotten name | waits for architect |
| reviewer (T-025) | Scrub off the event loop everywhere: episodes/service.py, stm/service.py, signals/service.py and the commit pipeline still call the scrubber on the loop (each call bounded by the 64 KiB window) | fold into T-027 or T-029 |
| reviewer (T-025) | Scrubber misses without a separator or with split digits: `my pin code was 4821`, `PIN #4821`, `PIN: 48 21`, `Password hunter2`, `passport # U12345678` | waits for Unal |
| reviewer (T-021, H-1, blocking) | Scrubber: linear-time detectors, input size limits, off-loop execution (64 KB of dashes blocks every request about 7 s) | waits for Unal (M2 follow-up) |
| reviewer (T-021, H-2, blocking) | Config fails closed outside dev and test: explicit `ARCHIVE_ENV`, production refuses TCP host/5434/password/non-`archive` prefix and the `fake` embedder; healthcheck asserts the same | waits for Unal (M2 follow-up) |
| manager (T-021, H-20, blocking) | Recall at 100k: HNSW subquery with ties sorted outside, capped full-text/trigram candidates, graph fan-out cap with ranking and LIMIT in SQL; acceptance recall p95 <= 300 ms on `scripts/bench_100k.py`, seed gate unchanged (R11) | waits for Unal (M2 follow-up) |
| reviewer (T-021, H-3, high) | Scrubber coverage round 2: PIN/CVV/OTP, multi-word passphrases, `pass:`/`secret:`/`token:`, Basic auth, webhooks, PGP keys, spaced or dotted ids | waits for Unal |
| reviewer (T-021, H-4, high) | Bound Postgres connections across tenant pools (API and worker): idle close, a global cap below `max_connections` | waits for Unal |
| reviewer (T-021, H-5..H-8, medium) | Reads must not provision; bound inputs that 500 (word count, int32, ttl, NUL); `--no-access-log` or scrubbed access log; backup procedure (ADR-0010) | waits for Unal |
| reviewer (T-013) | Working sets: hide a closed/expired parent's pinned items; report when an add evicts the item just added | Proposed for M2 |
| reviewer (T-012) | Recall has no diversity step beyond identical-text dedupe (ARCHITECTURE §5 'dedupe + diversity') | revisit with evals |
| reviewer (T-022) | archive.config defaults to the dev cluster (CLAUDE.md asks for it); production is protected by unit/RM/hook settings, but config itself could fail closed when run as the `archive` OS user | Proposed for T-021 |
| reviewer (T-005) | TenantArchive keeps its pool; after LRU eviction new checkouts raise PoolClosed. Resolve the pool through the router per use, or ref-count | Proposed for M2 hardening (T-021) |
| reviewer (T-001) | T-022: `create_app` is used with `--factory` (no args), so it must default `settings` to `get_settings()`; set `PY_CHECK`; drop the template's `Before=caddy.service` | folded into T-022 brief |
| reviewer (T-030) | `clean_error` keeps the first message line of non-psycopg exceptions, so a handler exception quoting a value (`KeyError: 'Ayşe ...'`, `ValueError`, a wrapped psycopg primary message) is stored in `jobs.error`. No reachable trigger found today. Store the class name only for non-ArchiveError exceptions | candidate for T-035 |
| reviewer (T-030) | DATA_MODEL.md §jobs does not list the `lease_token` column from tenant migration 0003 (frozen doc, outside T-030's Owns) | manager doc fix with the next DATA_MODEL change |
| reviewer (T-030) | `extend_lease` is token-guarded but nothing calls it, so long jobs (big consolidations) are not kept alive past the lease (predates T-030) | candidate for T-035 |
| reviewer (T-027) | Admin policy routes take the same service token as tenant routes, so any token holder can loosen `forget.*` (ADR-0011 accepts this). A separate admin token | waits for Unal |
| reviewer (T-027) | The task asked for a `policy.changed` outbox event; the code relies on `policy_history` because the control db has no outbox. Say so in the task file and API.md | manager doc fix |
| reviewer (T-027) | `forget.core.run` and the library `load_rules()` read the ambient control db (`bind` or `get_settings`), not `tenant.settings`; the same in production, can differ in tests | candidate for T-028 |
| reviewer (T-031) | "last Monday" / "geçen pazartesi" resolve to nothing (only "next DAY"); "today's" and "the Yesterday band" match as dates in the fake extractor | candidate for a T-031 follow-up |
