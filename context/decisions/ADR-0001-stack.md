# ADR-0001: Python + PostgreSQL/pgvector as the whole stack
Status: Accepted
Date: 2026-11-06

## Context
Archive needs a knowledge graph, a vector index, full-text search, a job queue, and transactional writes that span all of them (a commit must not leave a fact without its embedding or provenance). The project has 5 to 10 hours a week of human attention; every extra system is ops work nobody will do.

## Decision
- Python 3.12, async (`psycopg` 3 async).
- PostgreSQL 16 with `vector` (pgvector), `pg_trgm`, `pgcrypto`. Graph = relational tables + recursive CTEs. Queue = `jobs` table with `SKIP LOCKED`. Outbox = table.
- PostgreSQL runs natively, never in a container (R19). Server: Ubuntu packages `postgresql-16` + `postgresql-16-pgvector` (pgvector 0.6.0 in Ubuntu 24.04, HNSW supported), set up by `deploy/postgres-setup.sh`. CI: the same packages via apt on the runner.
- Python environment: easy-deploy's `installer.py` builds `env/` from `requirements.txt`, identically on the laptop, the CI runner, workers and the server. Dev tools come from `requirements-dev.txt`. `pyproject.toml` holds tool config only (ruff, pytest). No `uv`, no Poetry: one installer across all of Unal's projects.

### Dependency allowlist
| Package | Purpose | Notes |
|---|---|---|
| `psycopg[pool]` (+ `binary` extra where wheels exist) | Postgres driver | T-001 verifies win-arm64 install path; the laptop only needs it as a client |
| `pgvector` | psycopg vector adapter | pure Python |
| `pydantic` v2, `pydantic-settings` | contracts, config | |
| `python-dotenv` | installed by `installer.py` anyway | |
| `httpx` | Extractor HTTP client | |
| `fastapi`, `uvicorn` | HTTP service | |
| `fastembed` | embedding runtime (ONNX) | Chosen in T-008 (ADR-0004 amendment 2026-11-07); `platform_machine != "ARM64"` marker: `py-rust-stemmers` has no win-arm64 wheel |
| dev (`requirements-dev.txt`): `pytest`, `pytest-asyncio`, `ruff` | tests, lint | |

Anything else needs an amendment to this ADR (R3).

## Consequences
- One backup, one restore, one connection story. Transactions cover graph + vectors + outbox.
- Graph traversal deeper than 2 to 3 hops is slower than a native graph DB. Accepted: recall uses 1 to 2 hops.
- pgvector HNSW quality and speed is good enough at the scale of one person's memory (target 100k to 1M rows per tenant).

## Alternatives rejected
- Neo4j/Memgraph + Qdrant/Chroma: three systems, no cross-store transactions, per-person isolation becomes three problems.
- SQLite + sqlite-vec per person: attractive for isolation, but no concurrent writers, and Axiom is cloud-resident multi-tenant.
- Postgres in Docker for dev/CI: Unal's rule is no containers (R19); and native clusters on the VPS are what workers and production use anyway, so tests run on the real thing.
- An ORM (SQLAlchemy): hides the SQL that matters most here (ranking, bitemporal predicates).
