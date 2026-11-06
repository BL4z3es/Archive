# RULES: ironclad

These rules override task files, prompts, and your own judgment. If a task seems to require breaking one, stop and report `BLOCKED`.

## R1. Contracts are frozen
`context/API.md`, `context/DATA_MODEL.md`, `archive/contracts.py`, `archive/errors.py` change only through a new ADR in `context/decisions/` approved by the `architect` agent and recorded in `tasks/BOARD.md`. Implementations conform to contracts, never the reverse.

## R2. Postgres is the only datastore
No Redis, Neo4j, Chroma, Qdrant, SQLite, files-as-database, or in-process caches that hold state across requests. Graph, vectors, full-text, queues (outbox), and working sets all live in Postgres. Allowed extensions: `vector`, `pg_trgm`, `pgcrypto`. Anything else needs an ADR.

## R3. No new dependencies without an ADR
The allowlist is in ADR-0001. Adding a package (runtime or dev) needs an ADR amendment. Before proposing a native-code package, verify it installs on Windows ARM64 and Linux x86_64 and record the result.

## R4. Tenant isolation is absolute
- A person's memory lives only in that person's database.
- Code never builds a DSN from a person id; it asks `TenantRouter`.
- No query, job, or cache ever touches two tenant databases at once. Cross-person transfer (team knowledge transfer) goes through an explicit export → import of a `GraphBundle`, never a join.
- Tests must include at least one isolation test per module that stores data.

## R5. Never overwrite, supersede
Facts and memories are bitemporal (ADR-0003). Normal operation never `UPDATE`s content or `DELETE`s rows: it closes `valid_to`, sets `superseded_by`, and inserts the new version. The only hard delete is the `forget` path, triggered explicitly by the user.

## R6. Provenance on every write
Every row in `memories` and `facts` references a `provenance` row: who verified it, which task, which agent, which episodes, which extraction model. No provenance, no commit.

## R7. Only verified outcomes become memories
The Memory Commit Pipeline accepts `VerifiedOutcome`s from Tests & Confirmations, single ad-hoc agents, the Harness boss layer, or the user directly. Raw events go to the episode log, which is evidence, not memory (ADR-0005).

## R8. Archive is not the audit log
Archive emits events through the transactional outbox. It never stores "what agent X did and why" for oversight. Memory is for Axiom to learn; the audit log is for the user to check Axiom (ADR-0006).

## R9. No secrets in memory
Every commit runs the secret scrubber before extraction. Credentials, API keys, tokens, passwords, card and account numbers, and government IDs are redacted to `[REDACTED:<kind>]`. A failing scrubber test blocks merge.

## R10. Archive owns its embedding model
Embeddings never come from the active reasoning model. Every vector row records its `embedder_id`. Never compare vectors from different embedders. Switching embedders = new table + backfill + atomic swap (ADR-0004).

## R11. Retrieval changes are eval-gated
Any change to retrieval, ranking, fusion, entity resolution, chunking, or the embedder must attach an eval delta report (`evals/reports/`) comparing against the current baseline. A regression on any core metric beyond the tolerance in `evals/README.md` blocks merge unless an ADR accepts it.

## R12. Real database in integration tests
Integration tests run against real, native Postgres: the dev cluster (`archivedev`, port 5434) on the VPS or over Tailscale, or the apt-installed Postgres on the CI runner. Do not mock the database layer. Each test session uses its own random database prefix and drops what it created. Unit tests may use fakes for `Embedder` and `Extractor` only.

## R13. Stay in scope
Edit only files your task owns. No drive-by refactors, no reformatting of untouched files, no speculative features, no TODO-driven scaffolding for future tasks.

## R14. No fabrication
Do not claim a benchmark number, a library feature, a model property, or a test result you did not observe. Unverified claims are written as `UNVERIFIED:` and listed in the task report.

## R15. Multilingual by default
Turkish and English are first-class. Full-text search uses the `simple` configuration (plus `pg_trgm`), not `english`.

Every cluster and database is `UTF8` with `C.UTF-8` collation and ctype. Under `SQL_ASCII`, `to_tsvector('simple', 'İstanbul')` yields `'i'` and `'stanbul'` and `işik` splits at `ş` (observed on PostgreSQL 16, 2026-11-06); `deploy/postgres-setup.sh` refuses any other encoding.

Even in UTF8, Postgres lowercasing does not unify Turkish i forms: `lower('IŞIK')` is `işik` while `ışık` stays `ışık`, so the same word typed two ways would not match. So every searchable column has a `*_folded` twin written by the application with `archive.graph.casefold.fold`, and `tsvector`s and trigram indexes are built from the folded column only. Queries are folded the same way before they reach SQL.

`fold(s)`: Unicode NFC → map `İ`, `I`, `ı` to `i` → `str.casefold()` → strip U+0307 (combining dot above). Dotted and dotless i deliberately collapse to one letter: lossy, symmetric, and correct for matching in mixed Turkish/English text. Tests: `fold('İSTANBUL') == fold('istanbul')`, `fold('IŞIK') == fold('ışık')`, `fold('Iğdır') == fold('ığdır')`.

## R16. The orchestrator never blocks on Archive
Every public operation has a latency budget (API.md). Anything slower (extraction, consolidation, re-embedding) is async: accepted fast, processed by a worker, status queryable.

## R17. Every migration is backward-compatible with the previous commit
easy-deploy rolls back by redeploying the previous commit's code, but a migration that already ran stays applied. So a migration may only add (tables, nullable columns, columns with defaults, indexes) or do things the previous commit's code tolerates. Renames and drops take two deploys: first stop using it, then drop it. Migrations run in easy-deploy's `before_restart` hook for the control database and every tenant (ADR-0009).

## R18. The dev cluster holds fictional data only
`archivedev` has a well-known password (`archive_dev`) and is reachable from every process on the VPS and from the tailnet. It may hold only fictional data: eval datasets, test fixtures. Real memory exists only in the production cluster, which has no TCP listener and accepts only the OS user `archive`.

## R19. No containers
No Docker, Podman, compose files, devcontainers, or CI `services:` containers, anywhere: dev, CI, or production. Postgres runs natively (`deploy/postgres-setup.sh`, on the VPS and on the CI runner). Deploys go through easy-deploy; operations through Remote Manager (ADR-0009).

## Style
- Python 3.12, type hints everywhere, `ruff` clean, async-first (`psycopg` async).
- Pydantic v2 models at the boundaries; plain dataclasses inside.
- SQL lives in `.sql` files or module-level constants, parameterised always. No ORM.
- Small modules. A function that needs a comment to explain what it does should be split.
- Docs: tables and headers over prose. No em dashes in docs.
