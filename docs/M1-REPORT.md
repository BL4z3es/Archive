# M1 report: Archive works for one person

| Field | Value |
|---|---|
| Date | 2026-11-07 |
| Branch | `claude/determined-volta-36ja4u` (the integration branch; not merged to `main`) |
| Where measured | the manager's build container (Linux x86_64, 4 vCPU, 16 GB), PostgreSQL 16.15 + pgvector 0.6.0 in a private stand-in for `archivedev` with the same settings (UTF8, C.UTF-8, extensions in template1). **Not the VPS**: T-000 has not run there yet |
| Embedder | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384` (fastembed, CPU), chosen in T-008 |
| Extractor | structured learnings only (no LLM key configured); FakeExtractor as fallback |

## 1. Verdict

| M1 criterion (ARCHITECTURE §12) | Status |
|---|---|
| Commit, recall, working sets over HTTP | works: the demo day passes 4 of 4 runs over HTTP (rehydrate too) |
| Measured | yes: eval suite, latency table and invariants below |
| Deployed | **not yet**: the deploy wiring is written and tested (T-022), but the first install needs Unal's root steps (`docs/RUNBOOK.md`), starting with T-000 |

M1 is code-complete; it is done when Unal has run the RUNBOOK's first install and the demo day passes on the VPS.

## 2. Retrieval eval (seed suite, library target)

`env/bin/python -m evals.run --suite seed --target library --repeat 3` (identical quality metrics across replays). Baseline: `evals/reports/BASELINE.md` (MiniLM), `evals/reports/BASELINE-fake.md` (hash embedder, the first baseline).

| Metric | Hash embedder | MiniLM (current) | Target / gate |
|---|---|---|---|
| recall@5 | 0.747 | 0.840 | no target in M1; gate: no drop > 0.02 |
| recall@10 | 0.827 | 0.933 | same |
| mrr | 0.628 | 0.700 | same |
| stale_rate | 0.000 | 0.000 | must not rise > 0.02 |
| isolation_violations | 0 | 0 | must be 0 |
| recall p95 (ms) | 8.8 | 20.1 | budget 300; gate +25% (rise accepted in ADR-0004 amendment) |

Per category (MiniLM): single_hop recall@10 1.000, multi_hop 0.933, temporal 0.933, knowledge_update 0.933 (stale 0), cross_lingual 0.867 (hash embedder: 0.467), task_isolation 0 violations. Abstention is informational only (section 6).

## 3. Demo day (T-020)

`scripts/demo_day.py --runs 4 --out-dir evals/reports/demo_day/2026-11-07` against `uvicorn archive.api.app:create_app --factory --port 8796` with one in-process worker and the MiniLM embedder (`health.json` in that folder), scenario `evals/datasets/demo_day/scenario.json`: a fictional engineer, three tasks opened by triggers (email, calendar, scheduler), two episodes, three verified outcomes, inline notes in two tasks, a mid-day knowledge update (Ankara to İzmir), a recall after each outcome (6 per run, Turkish and English), a rehydrate per task (3 per run), isolation checks between tasks, a signal, and all tasks closed. Steps are timestamped yesterday, so nothing is future-dated.

Every number below is in `evals/reports/demo_day/2026-11-07/` (`run-1.json` to `run-4.json`, `aggregate.json`, `invariants.txt`).

| Check (per run) | Result (4 runs) |
|---|---|
| Expected memory in the recall top 3 (6 recalls) | 24 of 24 |
| Stale city returned after the move (2 recalls, TR and EN) | 0 of 8 |
| Rehydrate pack holds the task's pinned note and its facts, and not the other task's note (2 packs) | 8 of 8 |
| Rehydrate pack after the move holds İzmir and not "lives in Ankara" (1 pack) | 4 of 4 |
| A task's notes visible in the other task (2 checks) | 0 of 8 |
| Commit jobs done (3) | 12 of 12 |
| Invariants I1 to I9 on the 4 demo tenants (`archive.ops invariants`) | 0 violations |

The rehydrate checks found a real bug on their first run (T-014 left memories already recalled into the working set out of the pack); fixed and covered by a test before these runs.

## 4. Latency vs ARCHITECTURE §11

Over HTTP, single tenant per run, 4 runs (small n: spot checks, not the 100k-memory measurement T-021 owes). p50 is the median of the runs' p50s; p95 is the worst run's p95 (`aggregate.json`).

| Operation | n | p50 ms | p95 ms | Budget p95 | |
|---|---|---|---|---|---|
| log episode | 8 | 3.9 | 7.5 | 30 ms | within |
| commit accept | 12 | 3.5 | 9.8 | 50 ms | within |
| recall | 24 | 24.2 | 51.4 | 300 ms | within |
| working set add | 8 | 7.7 | 14.4 | 50 ms | within |
| working set get | 8 | 3.2 | 5.4 | 50 ms | within |
| working set open | 12 | 3.4 | 324.3 | (not budgeted) | the first call per person provisions its database |
| rehydrate | 12 | 22.4 | 136.9 | 400 ms | within |
| commit processed | 12 | 985.6 | 2114.1 | 10 s | within; p50 is dominated by the worker's 1 s idle poll |

Library-level measurements, UNVERIFIED as committed files: they are the timing lines the integration tests print (`tests/integration/test_episodes.py`, `test_recall_hybrid.py`, `test_rehydrate_pack.py`; same machine, hash embedder), read from local runs and not saved: `log_episode` p95 1.2 to 2.2 ms over 200 calls; recall p95 58 to 71 ms over 10,000 memories (the reviewer's rerun: 55.8 ms); rehydrate p95 9 to 12 ms (rerun: 9.2 and 12.4 ms). The 100k-memory measurement is in `docs/HARDENING.md` (T-021).

Provenance of the runs: `health.json` names commit `4d15fe5`; the runs were made on that commit plus the uncommitted rehydrate fix that became `5a7be95` (an R14 slip: the measured tree had no commit id). The reviewer reran the demo on an export of `5a7be95` (2 runs, all checks ok; recall p50/p95 7.2/18.1 ms, rehydrate 6.9/9.6 ms, commit accept 2.5/10.2 ms), consistent with the table above.

## 5. What was built

| Task | What | Review rounds |
|---|---|---|
| T-001 | easy-deploy engine (v1), requirements, config, fixtures, CI check job running `postgres-setup.sh` natively | 3 |
| T-002 | contracts, errors, lazy facade | 2 |
| T-003 | prior-art note | 1 |
| T-004 | schema, migration runner (expand-only guard), SKIP LOCKED jobs, invariants | 1 |
| T-005 | TenantRouter, race-safe provisioning, LRU pools, migrate CLI | 1 |
| T-006 | eval harness, seed suite (111 events, 105 questions, 46% Turkish), gate, determinism check | taken over from a stalled worker; 1 |
| T-007 | embedder registry, FakeEmbedder, fastembed adapter, resumable reembed | 1 |
| T-009 | episode log, secret scrubber (55 positive, 47 negative cases), casefold | 2 |
| T-010 | OpenAI-compatible extractor, FakeExtractor (worker, then manager fixes) | 2 |
| T-011 | Memory Commit Pipeline (resolve, reconcile, supersede, one transaction) | 3 |
| T-012 | hybrid recall (vector + full-text + graph, RRF, ranking, as-of) | 2 |
| T-013 | working sets | 1 |
| T-015 | signal log (M2, built early) | 1 |
| T-016 | HTTP service, worker, scheduler, outbox | 1 (+ follow-ups) |
| T-014 | re-hydration ContextPack (M2, built early) | 1 (+ follow-ups) |
| T-008 | embedder selection: MiniLM-L12 via fastembed, revision pinned | 2 |
| T-022 | deploy wiring, RM app, RUNBOOK | 2 |
| T-020 | this report and the demo day | 2 |

## 6. Failures observed (honest list)

| # | What happened | Effect | Status |
|---|---|---|---|
| 1 | T-000 not done on the VPS: workers got `Connection refused` on 127.0.0.1:5434 | no worker could run integration tests; every number here is from a stand-in cluster in the build container | needs Unal (RUNBOOK step 1) |
| 2 | Worker spend: T-010 USD 28.03, T-006 USD 51.65 for one turn, then T-006 stalled twice with nothing committed | past the USD 50 cap and both past USD 10 per task; T-006 rebuilt by the manager | escalated; no more workers dispatched |
| 3 | Recall ranked differently on every replay (ties broken on random uuids); the gate fired with no code change | found by review, fixed; `evals.run --repeat N` now fails on nondeterminism | fixed |
| 4 | Entity resolution merged a place into a person ("Denizli" into "Deniz", trigram 0.56) | wrong alias kept forever | fixed (fuzzy matches need equal kinds) |
| 5 | Scrubber leaked `password is: x` and missed Turkish `şifresi:` | secrets would have been stored | fixed; known misses listed on BOARD Proposed (`password - x`, dotted card numbers, spaced TC numbers) |
| 6 | First install would have aborted; ops commands outside the units would have used the dev cluster | real memory could have reached `archivedev` (R18) | fixed (make-env.sh, unit defaults, RM env, RUNBOOK `arc`) |
| 7 | fastembed's default cache is a temp dir, private under systemd | the model would download on every restart | fixed (`$HF_HOME/fastembed`) |
| 8 | Cross-lingual recall@10 is 0.867, the weakest category | a Turkish question can miss an English memory | open; grows with the eval set |
| 9 | Abstention: hybrid recall almost always returns something | the system rarely says "I don't know" | open (needs a calibrated score threshold) |
| 10 | Eval timestamps are shifted after the wall clock | half-life decay is invisible to the gate | documented gap (evals/README.md) |
| 11 | ADR-0003 as-of gap (T-003) and late older values overlapping history | an as-of query can, in rare orders of arrival, see two values for a functional predicate | waits for the architect (BOARD Proposed) |
| 12 | fastembed does not pin the model revision | an upstream change would change vectors under the same id | open (Proposed: hash check at load) |
| 13 | Laptop (win-arm64): `py-rust-stemmers` has no wheel | the laptop runs with the hash embedder | needs Unal to try with a Rust toolchain |
| 14 | Latency was not measured at 100k memories or on the VPS | the budgets are unproven at scale | T-021 (M2) |

## 7. Unal's steps to finish M1

1. `docs/RUNBOOK.md` steps 1 to 7 (Postgres clusters, port check, `sudo deploy/make-env.sh`, `sudo deploy/install.sh --ci-key`, four repository secrets, merge to `main`, RM check).
2. Repeat the demo day on the VPS against a dev instance (fictional data on `archivedev`, never production), from a checkout with `cp .env.example .env`:
   `ARCHIVE_WORKERS=1 ARCHIVE_SERVICE_TOKENS=demo env/bin/python -m uvicorn archive.api.app:create_app --factory --port 8796`, then in a second shell `env/bin/python scripts/demo_day.py --base-url http://127.0.0.1:8796 --token demo` (expected: `"ok": true`, exit 0).
3. `py installer.py --non-interactive` on the laptop (expected: success without fastembed), and optionally `py scripts/bench_embedder.py` after installing Rust.
