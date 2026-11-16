# ADR-0010: Reframe Archive as a research proof of concept (three-tier memory)

Status: Accepted
Date: 2026-11-15

## Context

Archive was designed as the production memory backend of Axiom-AGI: one Postgres database per person, verified-commit pipeline, HTTP service, easy-deploy, Remote Manager. None of it was built (all 23 tasks `todo`).

Unal has redefined the goal: for now Archive is **a proof-of-concept for a research paper and a TÜBİTAK 2204-A project**, not Axiom's backbone. The research claim is a three-tier memory architecture:

| Tier | Role |
|---|---|
| Short-term memory (STM) | The current task: instruction, plan, ordered to-dos, reasoning chain. What should be done and when. |
| Limbo | Swap memory. Cleared on task change, preloaded with the skills, terms and memories relevant to the new task, taken from the long-term graph by embedding neighbourhood + graph relations. Its size is set by the active model's context window. |
| Long-term memory (LTM) | Everything, forever: a node/edge graph with word-labelled relations, one embedding per node, raw chats, node versions, and an access log of every read. Searched by tools when needed. |

The model's context window receives STM + Limbo. The goal: benchmark scores that show the system is worth using.

## Decision

1. **Scope**: build the three tiers, a context assembler, LTM search tools, and an evaluation suite that compares Limbo against strong baselines at equal token budgets. Nothing from the production design is built in this phase.
2. **Storage**: SQLite (stdlib) + numpy, behind the `LongTermStore` protocol, with an in-memory reference store. One file per memory. Supersedes ADR-0001's "Postgres is the whole stack", ADR-0002 (tenancy) and ADR-0009 (deployment) for this phase. Reason: a judge, reviewer or classmate must reproduce every number with `pip install` and one command, on Windows ARM64 or Linux, with no server and no root step (T-000 would block everything).
3. **Embedder**: `hashing@v1` (dependency-free, lexical) for tests and as a control; `model2vec` `minishlab/potion-multilingual-128M` (static, CPU, 256-dim, multilingual) for real runs. Observed 2026-11-15: TR/EN paraphrase cosine 0.726, unrelated 0.06 to 0.11. Satisfies ADR-0004 (Archive owns its embedder, versioned by `embedder_id`).
4. **Budget**: Limbo's token budget is derived from a `ModelProfile` (context window minus output, system, tool, STM and dialogue reserves), `archive/context/budget.py`.
5. **Evidence standard**: headline claims come from public benchmarks (LongMemEval, LoCoMo) at retrieval level (evidence recall at a fixed token budget, no LLM needed), backed by a controlled synthetic task-switching benchmark (TaskWorld) that isolates what only Limbo does: task-scoped preloading and clearing. Every comparison is at equal token budget, over several seeds, with bootstrap confidence intervals. Parameters are tuned on dev seeds/splits and reported on held-out ones.
6. **Kept from the old design**: versioning instead of overwriting (ADR-0003, simplified), Turkish-aware folding (R15), owned embedder (ADR-0004), eval-gated retrieval changes (ADR-0007), no containers (R19), library-first interface (ADR-0008, HTTP parked).
7. **Parked, not deleted**: `deploy/postgres-setup.sh`, the v1 task files (`tasks/_v1/`), ADR-0001/2/5/6/9. They return if Archive goes back to being Axiom's backbone.

## Consequences

- Dependencies: runtime `numpy`; optional `model2vec`; dev `pytest`, `ruff`. Anything else needs an ADR (R3).
- No multi-tenant isolation, no HTTP service, no verified-commit pipeline, no secret scrubber in this phase. Do not store real personal data in a memory file.
- Brute-force kNN is fine up to roughly 10^5 nodes; a vector index is future work.
- End-to-end answer accuracy needs an LLM endpoint; it is an optional eval (`ARCHIVE_LLM_*` env), not part of the default suite.

## Alternatives rejected

| Option | Why not now |
|---|---|
| Keep Postgres + pgvector | Server and root setup before any result; harder for judges to reproduce; storage is not the research contribution |
| sentence-transformers / torch embedder | Heavy install, uncertain win-arm64 path; model2vec is enough for the claim and runs anywhere |
| Synthetic benchmark only | Self-designed benchmarks can be tilted by whoever designs them; public benchmarks are needed for a credible claim |
| LLM-graded QA as the headline metric | Needs paid API access for every run; retrieval-level evidence recall is reproducible and standard in LongMemEval |
