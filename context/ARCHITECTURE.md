# ARCHITECTURE

## 1. Component map

```mermaid
flowchart TB
  subgraph Service["archive.api (FastAPI, stateless)"]
    EP[/episodes/]
    OC[/outcomes/]
    RC[/recall/]
    WS[/working-sets/]
    RH[/rehydrate/]
    SG[/signals/]
    CS[/consolidate/]
    FG[/forget/]
  end

  subgraph Core["archive (library)"]
    TR[tenancy.TenantRouter]
    EL[episodes.EpisodeLog]
    CPL[commit.CommitPipeline]
    SCR[commit.SecretScrubber]
    EXT[extract.Extractor]
    ER[graph.EntityResolver]
    REC[graph.Reconciler]
    EMB[embed.Embedder]
    RET[recall.Retriever]
    FUS[recall.Fusion + Ranker]
    STM[stm.WorkingSets]
    PK[rehydrate.Packer]
    SIGS[signals.SignalLog]
    CON[consolidate.Consolidator]
    JOB[store.JobQueue]
  end

  subgraph PG["PostgreSQL server"]
    CTRL[(archive_control)]
    T1[(archive_p_<person A>)]
    T2[(archive_p_<person B>)]
  end

  EP --> EL
  OC --> JOB --> CPL
  CPL --> SCR --> EXT --> ER --> REC
  REC --> EMB
  RC --> RET --> FUS
  RET --> EMB
  WS --> STM --> RET
  RH --> PK --> STM
  SG --> SIGS
  CS --> JOB --> CON
  TR --> CTRL
  Core -. connection per tenant .-> T1 & T2
```

Every core object is constructed **per tenant**: `TenantArchive = archive.for_person(person_id)`. The router resolves the database, the pool is per tenant, and nothing in the core holds a reference to another tenant.

## 2. Tenancy ("stamped copies")

```mermaid
sequenceDiagram
  participant C as Caller
  participant R as TenantRouter
  participant CT as archive_control
  participant T as archive_p_<id>
  C->>R: for_person(person_id)
  R->>CT: SELECT db_name, schema_version, status
  alt not provisioned
    R->>CT: INSERT tenant (status=provisioning)
    R->>T: CREATE DATABASE + extensions
    R->>T: run tenant migrations
    R->>CT: status=active, schema_version=N
  end
  R-->>C: TenantArchive(pool for T)
```

- One Postgres server, one control database, one database per person (`archive_p_<short hash of person_id>`).
- Migrations live in `migrations/control/` and `migrations/tenant/`; the runner applies tenant migrations to every active tenant, one at a time, recording versions in both the tenant's `schema_migrations` and `archive_control.tenants.schema_version`.
- Pools are created lazily and evicted LRU (cap configurable) so hundreds of tenants do not hold hundreds of idle pools.
- Deleting a person = `DROP DATABASE` after export (or not), recorded in control.

## 3. Memory model

| Store | Table(s) | What | Mutability |
|---|---|---|---|
| Episode log | `episodes` | Raw evidence | Append-only |
| Knowledge graph | `entities`, `facts` | Structure: who/what relates to what, and when | Bitemporal, supersede |
| Memories | `memories` + `emb_<embedder>` | Retrievable text units | Bitemporal, supersede |
| Provenance | `provenance` | Who verified what | Append-only |
| Short-term | `working_sets`, `working_set_items` | Per-task context | Mutable, TTL |
| Signals | `feedback_signals` | Implicit feedback | Append-only, `processed_at` set |
| Jobs | `jobs` | Async work queue (`SKIP LOCKED`) | Mutable |
| Outbox | `outbox_events` | Events to deliver | Append, `delivered_at` set |

### Memory kinds

| Kind | Created by | Example |
|---|---|---|
| `semantic` | Commit pipeline, one per fact | "Unal's preferred dev OS is Windows on ARM64." |
| `episodic` | Commit pipeline, from outcome summary | "2026-11-06: Unal asked for the Archive repo design; delivered." |
| `procedural` | Commit pipeline, learnings of kind `procedure` | "To deploy Nebula, push to main then run the VPS hook." |
| `summary` | Consolidation | "Week of 2026-11-02: focus on Archive design; TEKNOFEST prep paused." |

## 4. Write path: Memory Commit Pipeline

```mermaid
flowchart LR
  IN[VerifiedOutcome] --> V{validate +\nidempotency key seen?}
  V -- seen --> DUP[return previous CommitResult]
  V -- new --> Q[enqueue job\nreturn 202 + job_id]
  Q --> S[SecretScrubber]
  S --> X[Extractor:\ncandidate facts + entities]
  X --> E[EntityResolver:\nalias exact → trigram → vector → LLM tie-break]
  E --> R[Reconciler:\nduplicate / supersede / add / conflict]
  R --> W[single transaction:\nprovenance, entities, facts,\nmemories, embeddings, outbox]
  W --> RES[CommitResult]
```

### Steps

| # | Step | Rule |
|---|---|---|
| 1 | Validate | Pydantic schema; `verified_by` must be an allowed verifier; `outcome_id` is the idempotency key |
| 2 | Enqueue | API returns `202` with `job_id` in < 50 ms. Pipeline runs in a worker (R16). |
| 3 | Scrub | Regex + entropy detectors replace secrets with `[REDACTED:<kind>]` before anything is stored or sent to an LLM (R9) |
| 4 | Extract | If the outcome already carries structured `learnings`, use them; otherwise call `Extractor` (OpenAI-compatible HTTP, model configurable) with a fixed JSON schema. Output: entities, facts, procedures. |
| 5 | Resolve entities | Exact alias match (case-folded, Turkish-aware) → `pg_trgm` similarity ≥ threshold → embedding similarity of entity summary → optional LLM tie-break. New entity if nothing passes. |
| 6 | Reconcile | For each candidate fact vs active facts with same subject + predicate: **duplicate** (same object) → bump confidence, add provenance link; **functional + different object** → supersede; **multi-valued** → add; **contradiction on non-functional** → add both, mark `conflict_group`, surface in consolidation report |
| 7 | Write | One transaction per outcome. Outbox event `memory.committed` with ids only (no content). |

Predicate functionality comes from a `predicates` table seeded with common predicates and extended by the extractor (default: non-functional until consolidation decides).

## 5. Read path: Recall

```mermaid
flowchart LR
  Q[RecallQuery] --> P[parse: text, kinds,\nas_of, entities, k, budget]
  P --> A[vector ANN\nHNSW top N]
  P --> B[full-text\nsimple + trigram top N]
  P --> C[entity link →\ngraph 1–2 hops → fact memories]
  A & B & C --> F[RRF fusion k=60]
  F --> RK[rank: importance, recency,\nconfidence, feedback]
  RK --> D[dedupe + diversity]
  D --> BUD[token-budget pack]
  BUD --> OUT[RecallResult]
  OUT -. task_id given .-> WS[add to working set]
  OUT -. async .-> ACC[bump access stats]
```

### Ranking (initial, tunable, eval-gated per R11)

```
score(m) = RRF(m)
         × (1 + w_imp · importance(m))
         × decay(age(m), half_life[kind(m)])
         × confidence(m)
         × feedback_multiplier(m)
```

| Parameter | Initial | Notes |
|---|---|---|
| RRF k | 60 | Standard default; tune in evals |
| N per retriever | 50 | |
| `w_imp` | 0.5 | |
| half-life | semantic ∞, procedural 180 d, episodic 30 d, summary 90 d | Semantic facts do not decay; their validity interval handles staleness |
| `feedback_multiplier` | 1.0 ± bounded by signals | Set by consolidation, never per request |

### As-of semantics

- Default: `valid_to IS NULL AND status = 'active'` (what is true now).
- `as_of = t`: `valid_from ≤ t < coalesce(valid_to, ∞)` and `recorded_at ≤ t` (what Axiom knew to be true at t).

## 6. Short-term memory: working sets

- One working set per `task_id`. Opened by the orchestrator when a task starts, closed when it ends; TTL as a safety net.
- Items: pinned (never evicted), recalled memories (with score), inline notes (scratch facts not yet verified).
- Token budget enforced on add: lowest-score unpinned items evicted first.
- Isolation: parallel tasks never see each other's working sets unless the orchestrator explicitly links them (`parent_task_id`).
- Inline notes are **not** memories. They become memories only if the task's outcome is verified and committed.

## 7. Re-hydration: ContextPack

Built on every model handoff (cheap → frontier, family A → family B). Source of truth is text; output is a fresh prompt section.

| Section | Source | Order |
|---|---|---|
| `task` | working set header: goal, state, constraints | 1 |
| `pinned` | pinned working-set items | 2 |
| `recent` | last N episodes linked to the task | 3 |
| `facts` | recalled semantic memories, current only | 4 |
| `procedures` | recalled procedural memories | 5 |
| `open` | unresolved conflicts touching the task's entities | 6 |

Deterministic: same inputs → byte-identical output (sorted, stable formatting), so prompt caching on the reasoning side can work. Token counting uses a pluggable `TokenCounter` (default: conservative char-based estimate; model-specific counters can be injected by the router).

## 8. Signals and consolidation

```mermaid
flowchart LR
  subgraph Day
    S1[correction] & S2[override] & S3[re-ask] & S4[ignored scheduled task] --> SL[(feedback_signals)]
  end
  subgraph Night["Nightly (one job per tenant)"]
    SL --> C1[apply signals:\ncorrection → lower confidence / supersede\nre-ask → raise importance]
    C1 --> C2[merge duplicate entities]
    C2 --> C3[summarise day's episodes → summary memories]
    C3 --> C4[decay importance]
    C4 --> C5[report: stats, conflicts,\nstagnation indicators]
  end
  C5 --> RPT[(consolidation_runs)]
  RPT -. event .-> SM[Strategy Manager in Axiom-AGI]
```

- Scheduled by `archive-worker` from a per-tenant `schedules` row (ADR-0009), not cron.
- At most one LLM-backed pass per tenant per night (summaries and merge tie-breaks batched). No per-task evaluator model.
- The report is data for the Strategy Manager; Archive does not change its own strategy.

## 9. Async work

- `jobs` table, workers claim with `SELECT ... FOR UPDATE SKIP LOCKED`. Job kinds: `commit`, `consolidate`, `reembed`, `forget`.
- Jobs are idempotent and resumable; a redeploy mid-job re-claims after lease expiry (Axiom-AGI §17: survive redeploys).
- Per-tenant concurrency cap so one person's backlog cannot starve others.

## 10. Events (outbox)

| Event | Payload (ids only) |
|---|---|
| `episode.logged` | episode_id |
| `memory.committed` | outcome_id, created/superseded ids |
| `memory.superseded` | old_id, new_id |
| `memory.forgotten` | selector hash, counts |
| `consolidation.finished` | run_id, stats |

Payloads never include memory content: the audit log references, it does not copy.

## 11. Latency budgets (p95, single tenant, 100k memories)

| Operation | Budget |
|---|---|
| `log_episode` | 30 ms |
| `commit` (accept) | 50 ms |
| `recall` | 300 ms |
| working set add/get | 50 ms |
| `rehydrate` | 400 ms |
| `commit` (processed, async) | 10 s |

These are targets to measure in T-021, not promises.

## 12. Milestones

| Milestone | Meaning | Tasks |
|---|---|---|
| **M0: Database exists** | Native clusters on the VPS, reachable by workers | T-000 (Unal runs it) |
| **M1: Archive works for one person** | Commit, recall, working sets over HTTP, deployed, measured | T-001 to T-013, T-016, T-020, T-022 |
| **M2: Archive is Axiom-ready** | Re-hydration, signals, consolidation, client SDK, forget, hardening | T-014, T-015, T-017, T-018, T-019, T-021 |
| **M3: Team brains** | GraphBundle import, cross-brain query protocol | Not yet tasked |

## 13. Deployment (ADR-0009, no containers)

```mermaid
flowchart TB
  subgraph GH["GitHub"]
    MAIN[main branch] --> CI["deploy.yml: check job\n(postgres-setup.sh on runner, ruff, pytest)"]
    CI --> ED["easy-deploy reusable workflow @v1\n(one SSH session, forced command)"]
  end
  subgraph VPS["RackNerd VPS (tailnet only)"]
    DS["/srv/archive/deploy/deploy.sh\nreset → installer.py → migrate → restart → health → rollback"]
    API["archive.service\nuvicorn 127.0.0.1:8795"]
    WRK["archive-worker.service\njobs + nightly schedule"]
    PROD[("cluster archive :5433\nsocket only, peer auth")]
    DEV[("cluster archivedev :5434\nloopback + tailnet, fictional data")]
    RM["Remote Manager\napps.d/archive.toml"]
    CT["claude-tasks\nClaude Remote workers"]
    NEB[("Nebula main cluster :5432\nuntouched")]
  end
  LAP["Laptop (Windows ARM64)"]
  ED --> DS --> API & WRK
  API & WRK --> PROD
  RM -- health, logs, actions --> API
  RM -- escalate --> CT
  CT -- integration tests --> DEV
  LAP -- tailnet: tests --> DEV
  LAP -- tailnet: browser --> RM
```

| Concern | Answer |
|---|---|
| Who can reach production data | Only processes running as OS user `archive` (the two units, RM actions with `run_as = "archive"`) |
| How a deploy fails safely | easy-deploy health check (`/v1/health` + `archive.healthcheck`) fails → previous commit redeployed; migrations are expand-only (R17) |
| How Unal sees it | RM sidebar entry: status, units, logs, buttons; Status page escalates to claude-tasks |
| How workers test | `archivedev` on loopback, random `ARCHIVE_DB_PREFIX` per session |
