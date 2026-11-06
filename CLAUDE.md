# CLAUDE.md: working in Archive

You are working on **Archive**, the memory engine of Axiom-AGI. Read this file fully, then `context/RULES.md`. Those two files override anything else you think you know.

## Read before you touch code

| If you are doing... | Read |
|---|---|
| Anything | `context/RULES.md`, `context/CONTEXT.md` |
| Schema, migrations, tenancy | `context/DATA_MODEL.md`, ADR-0002, ADR-0003, ADR-0009 (migration rules) |
| Commit pipeline, extraction, consolidation | `context/ARCHITECTURE.md` §Write path, ADR-0005 |
| Retrieval, working sets, re-hydration | `context/ARCHITECTURE.md` §Read path, ADR-0007 |
| API / client | `context/API.md`, ADR-0008 |
| Deploy, units, RM manifest, Postgres setup | ADR-0009, `context/ARCHITECTURE.md` §Deployment, `deploy/` |
| Evals | `evals/README.md`, ADR-0007 |
| A task | its file in `tasks/`, then every file it lists under `Read first` |

## Repo map

```
Archive/
├── CLAUDE.md / AGENTS.md      agent onboarding (AGENTS.md points here)
├── installer.py               easy-deploy's env builder (managed by easy-deploy, never edit) (T-001)
├── requirements.txt           runtime deps; requirements-dev.txt: pytest, ruff (T-001)
├── pyproject.toml             tool config only: ruff, pytest (T-001)
├── context/
│   ├── RULES.md               ironclad rules
│   ├── CONTEXT.md             role inside Axiom-AGI, scope, non-goals
│   ├── ARCHITECTURE.md        components + diagrams + deployment
│   ├── DATA_MODEL.md          per-tenant + control schema (contract)
│   ├── API.md                 library + HTTP contract
│   ├── GLOSSARY.md            terms
│   ├── decisions/             ADRs (ADR-XXXX-*.md)
│   └── research/              research notes produced by tasks
├── tasks/                     BOARD.md + one file per task (T-XXX-*.md)
├── prompts/MANAGER.md         super prompt for the manager agent
├── .claude/agents/            sub-agent definitions
├── archive/                   the package (run from the repo root: python -m archive.<x>)
│   ├── contracts.py           pydantic models + Protocols (T-002, frozen after)
│   ├── errors.py              exception hierarchy (T-002)
│   ├── core.py                Archive / TenantArchive facade, lazy delegation (T-002)
│   ├── config.py              settings from env (T-001)
│   ├── tokens.py              TokenCounter default (T-013)
│   ├── worker.py              job worker + nightly scheduler entry point (T-016)
│   ├── tenancy/               person_id -> database routing, provisioning
│   ├── store/                 connection pools, migration runner, job queue
│   ├── embed/                 Embedder protocol, registry, default impl
│   ├── extract/               LLM extractor adapter (OpenAI-compatible HTTP)
│   ├── episodes/              append-only raw episode log
│   ├── commit/                Memory Commit Pipeline + secret scrubber
│   ├── graph/                 entities, facts, casefold, resolution, traversal
│   ├── recall/                hybrid retrieval + fusion + ranking
│   ├── stm/                   working sets (short-term memory) + Recall
│   ├── rehydrate/             ContextPack builder for model handoffs
│   ├── signals/               implicit feedback signals
│   ├── consolidate/           nightly consolidation job
│   ├── forget/                hard delete path
│   ├── api/                   FastAPI service + outbox emitter
│   └── client/                Python SDK for the orchestrator repo
├── deploy/
│   ├── postgres-setup.sh      one-time, root: native clusters + OS user (written, tested)
│   ├── easy-deploy.conf       easy-deploy settings + hooks (T-022)
│   ├── deploy.sh, install.sh  easy-deploy engine, managed, never edit (T-001 via init.sh)
│   ├── archive.service        API unit; archive-worker.service: job worker (T-022)
│   └── rm-app.toml            Remote Manager app manifest (T-022)
├── migrations/                numbered SQL files (control/ and tenant/)
├── evals/                     datasets/, reports/, run.py
├── docs/                      runbook, milestone and hardening reports
├── tests/                     unit/ (no db), integration/ (dev cluster), contract/ (library vs HTTP)
└── scripts/                   drop_test_dbs.py, dev helpers
```

## Commands

There are no containers in this project: no Docker, no compose, no CI service containers (R19).

```bash
cp .env.example .env                              # dev cluster settings (archive_dev is not a secret)
python3 installer.py --non-interactive            # builds env/ from requirements.txt
env/bin/pip install -r requirements-dev.txt       # pytest, ruff
env/bin/python -m ruff check . && env/bin/python -m ruff format --check .
env/bin/python -m pytest tests/unit               # fast, no db
env/bin/python -m pytest tests/integration        # needs the dev cluster (see below)
env/bin/python -m evals.run --suite seed          # writes evals/reports/<date>-<sha>-seed.md
env/bin/python scripts/drop_test_dbs.py --older-than 24h   # janitor for leaked test databases
```

Windows (Unal's laptop): `py installer.py --non-interactive`, then `env\Scripts\python -m ...` with the same arguments.

Until T-001 lands, none of these exist yet.

### Where the database is

| You are | Connect to | Set in `.env` |
|---|---|---|
| A claude-tasks worker on the VPS | dev cluster on loopback | `ARCHIVE_PG_HOST=127.0.0.1`, `ARCHIVE_PG_PORT=5434` (the defaults) |
| Unal's laptop | dev cluster over Tailscale | `ARCHIVE_PG_HOST=racknerd-vps.taila90cd3.ts.net` |
| GitHub Actions | runner-local dev cluster from `sudo deploy/postgres-setup.sh` | the CI workflow sets env |
| Production | prod cluster, unix socket, peer auth | `/etc/archive/archive.env`, never in the repo |

Integration tests create databases with a random prefix (`archive_t_<8 hex>_...`) and drop them at session end, so parallel workers never collide. Never point tests at the production cluster; the dev role cannot reach it anyway.

## How work is organised

- Every change belongs to a task in `tasks/`. No task, no change. If you find work that needs doing, add it to `tasks/BOARD.md` under **Proposed** and stop; the manager decides.
- A task file lists the files it **owns**. Edit only those. Need to change something outside? Report it as a blocker.
- Contracts (`context/API.md`, `context/DATA_MODEL.md`, `archive/contracts.py`, `archive/errors.py`) are frozen after T-002. Changing them needs a new ADR approved by the `architect` agent.
- Branches: never commit to `main`. A push to `main` deploys to production (easy-deploy). Workers commit on their own branch and stop. The manager merges into `integration/archive`. Only Unal merges into `main`.
- Commit messages: `T-XXX: <imperative summary>` (e.g. `T-011: supersede functional facts on commit`).

## Final report format (every agent, every task)

```
DONE | PARTIAL | BLOCKED: <one sentence>
Files changed: ...
Commands run: <command> -> <real result>
Assumptions: ...
Known gaps: ...
```

## Environment notes

- Unal's dev machine is Windows on ARM64 (Snapdragon X Elite). It never runs Postgres; it uses the dev cluster over Tailscale. Any Python dependency with native code must be checked for a win-arm64 wheel before adoption (record the check in the task report).
- Workers are claude-tasks Claude Remote sessions on the VPS: no sudo, writes only in their own clone/HOME/TMPDIR, network open, loopback services reachable. Anything that needs root (Postgres setup, `install.sh`, the RM manifest install) is Unal's step, never a worker's.
- The VPS also runs Nebula, Remote Manager and claude-tasks. Archive's clusters are separate from Nebula's main cluster; never touch the main cluster or another app's files.
- Memory content is multilingual (Turkish + English). Databases are UTF8/C.UTF-8 (a `SQL_ASCII` cluster splits `İstanbul` into `i` + `stanbul`), and Postgres does not unify `I`/`ı`, so all full-text and trigram matching runs on text folded by `archive.graph.casefold.fold` (R15).
