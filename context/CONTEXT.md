# CONTEXT: what Archive is

## Where Archive sits in Axiom-AGI

Axiom-AGI is a persistent, always-on personal AGI: one brain per person, cloud-resident, reachable by voice, dashboard, and autonomous triggers. Its core is a non-blocking, model-agnostic **Reasoning Loop Orchestrator** that routes everything and never does long work itself.

Archive implements the **Memory Architecture** of that system (Axiom-AGI context doc §4), plus the memory side of the **Context Re-hydration Layer** (§9), the storage of **Implicit Feedback Signals** (§12), and the **stamped copies** tenancy model (one private database per person).

```mermaid
flowchart LR
  subgraph Axiom-AGI repo
    ORCH[Reasoning Loop Orchestrator]
    ROUTER[Model Router]
    SPAWN[Default Spawner / ad-hoc agents]
    HARN[Harness boss layer]
    TC[Tests & Confirmations]
    NIGHT[Nightly Batch Review / Strategy Manager]
    AUDIT[(Audit Log)]
  end
  subgraph Archive repo
    API[Archive API]
    STM[Short-term: working sets + Recall]
    LTM[Long-term: graph + vectors + episodes]
    CP[Memory Commit Pipeline]
    RH[Re-hydration packer]
    SIG[Feedback signals]
    CON[Nightly consolidation]
    OUT[(Outbox)]
  end
  ORCH -- recall / working sets --> API
  ROUTER -- rehydrate on handoff --> API
  SPAWN -- verified outcomes --> API
  HARN -- verified outcomes --> API
  TC -- verified outcomes --> API
  ORCH -- episodes, signals --> API
  NIGHT -- trigger consolidate, read report --> API
  API --> STM & CP & RH & SIG & CON
  CP --> LTM
  STM --> LTM
  OUT -- events --> AUDIT
```

## Consumers and what they need

| Consumer | Calls | Needs |
|---|---|---|
| Orchestrator | `log_episode`, `recall`, working sets, `signal` | Fast recall (< 300 ms p95), never blocks |
| Model Router | `rehydrate` | Deterministic, token-budgeted text/JSON pack, architecture-agnostic |
| Ad-hoc agents, Harness boss, Tests & Confirmations | `commit` | Idempotent commit, returns what changed |
| Nightly Batch Review / Strategy Manager | `consolidate`, report | One pass per night, stats + trends |
| Dashboard (later) | read-only graph/memory views | Paginated, as-of queries |
| User (via Authorization Gate) | `forget` | Hard delete with cascade, confirmed |
| Team brains (future) | `export_subgraph` / `import_bundle` | Explicit bundle, no shared DB |

## Scope

### In scope
- Episode log: append-only raw evidence (messages, triggers, tool results).
- Long-term memory: entities, bitemporal facts (knowledge graph), memories (episodic, semantic, procedural, summary) with vectors and full-text.
- Memory Commit Pipeline: validate → scrub → extract → resolve → reconcile → write.
- Recall: hybrid retrieval (vector + full-text + graph), fusion, ranking, as-of time travel.
- Short-term memory: per-task working sets, token-budgeted, with Recall into them.
- Re-hydration: build a ContextPack for a model handoff.
- Feedback signals storage and nightly consolidation.
- Tenancy: per-person database provisioning, migrations, routing.
- Forget and subgraph export.
- Outbox events for the audit log.

### Non-goals (do not build here)
- The audit log itself, the orchestrator, the model router, the Harness, Prompt Forge, voice, dashboard rendering.
- Deciding what to do with feedback (that is the Strategy Manager). Archive stores signals and reports trends.
- Per-task evaluator-model scoring (explicitly rejected in Axiom-AGI §12).
- Secrets vault. Archive refuses to store secrets; it does not manage them.
- Authorization decisions. Archive trusts its caller (service token) and records provenance.

## Design constraints inherited from Axiom-AGI

| Constraint | Consequence in Archive |
|---|---|
| Model-agnostic reasoning | Own embedder; text is the source of truth; re-hydration is plain text/JSON |
| No KV-cache transfer | ContextPack is a fresh prompt, rebuilt per handoff |
| Orchestrator never blocks | Async commit/consolidation; latency budgets on read paths |
| One persistent brain per person | No session concept; tasks are the unit of short-term context |
| Stamped copies | Database per person on one server |
| Implicit feedback, nightly batch | Signals logged for free; one consolidation pass per night |
| Failure is possible | Only verified outcomes commit; everything superseded, nothing overwritten |
| Multi-tenant from day one, survive redeploys | Stateless service; all state in Postgres; outbox for delivery |
| Unal's infrastructure, no containers | Native Postgres clusters on the VPS, easy-deploy, Remote Manager, claude-tasks workers (ADR-0009) |
| Encryption at rest for memory | Disk-level in M1, field-level decision in T-021 |

## First real use

The demo: Unal's own brain on throwaway accounts, full multitasking driven by triggers, memory judged in daily use. Archive's job for that demo: never forget a verified fact, never return a stale one as current, recall across parallel tasks without leaking one task's working context into another, and prove all of this with numbers from `evals/`, not vibes.
