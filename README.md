# Archive

The memory engine of **Axiom-AGI**. Archive is the single place where an Axiom brain stores what it knows and gets it back: short-term working context per task, long-term memory (knowledge graph + vectors), the commit pipeline that turns verified outcomes into memories, and the re-hydration packer that hands context to whichever reasoning model is active.

Archive is a standalone repo on purpose. The rest of Axiom-AGI (orchestrator, model router, Harness, voice, dashboard) lives elsewhere and talks to Archive through one contract: [`context/API.md`](context/API.md).

## Status

Design stage. No runtime code yet. Work is planned as tasks in [`tasks/BOARD.md`](tasks/BOARD.md) and executed by a manager agent using [`prompts/MANAGER.md`](prompts/MANAGER.md).

## Stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12, `env/` built by easy-deploy's `installer.py` | Same environment on laptop, CI, server ([ADR-0001](context/decisions/ADR-0001-stack.md)) |
| Datastore | Native PostgreSQL 16 + pgvector + pg_trgm, clusters of Archive's own | Graph, vectors, full-text, transactions in one engine; no containers ([ADR-0001](context/decisions/ADR-0001-stack.md), [ADR-0009](context/decisions/ADR-0009-deployment.md)) |
| Tenancy | One database per person, one cluster | "Stamped copies" ([ADR-0002](context/decisions/ADR-0002-tenancy.md)) |
| Embeddings | Archive-owned model, versioned | Independent of the reasoning model ([ADR-0004](context/decisions/ADR-0004-embeddings.md)) |
| Interface | Python library first, thin HTTP service second, loopback only | [ADR-0008](context/decisions/ADR-0008-interface.md) |
| Deploy | [easy-deploy](https://github.com/BL4z3es/easy-deploy) (push to `main`, health-checked, rolled back) | [ADR-0009](context/decisions/ADR-0009-deployment.md) |
| Operate | [Remote Manager](https://github.com/BL4z3es/RM) app manifest `deploy/rm-app.toml` | Status, logs, buttons, escalation to claude-tasks |
| Build | [claude-tasks](https://github.com/BL4z3es/claude-tasks) Claude Remote sessions on the VPS | Workers reach the dev cluster on loopback |

## Environments (no Docker anywhere)

| Where | Postgres | Used by |
|---|---|---|
| VPS, production | cluster `archive`, port 5433, unix socket only, peer auth as OS user `archive` | `archive` + `archive-worker` units in `/srv/archive` |
| VPS, dev/test | cluster `archivedev`, port 5434, loopback + tailnet, role `archive_dev` | claude-tasks workers, the laptop over Tailscale |
| GitHub Actions | the same `deploy/postgres-setup.sh`, run on the runner (so the script is tested on every push) | the `check` job before easy-deploy's deploy job |

One-time server setup: `sudo deploy/postgres-setup.sh` (creates both clusters and the `archive` user; idempotent). The full runbook is `docs/RUNBOOK.md` (written by T-022).

## Read order (humans and agents)

1. [`CLAUDE.md`](CLAUDE.md): how to work in this repo
2. [`context/RULES.md`](context/RULES.md): ironclad rules
3. [`context/CONTEXT.md`](context/CONTEXT.md): what Archive is and is not
4. [`context/ARCHITECTURE.md`](context/ARCHITECTURE.md): components, write path, read path, deployment
5. [`context/DATA_MODEL.md`](context/DATA_MODEL.md) and [`context/API.md`](context/API.md): the contracts
6. [`context/decisions/`](context/decisions/): why things are the way they are
7. [`tasks/BOARD.md`](tasks/BOARD.md): what to build next

## Local dev (once T-001 lands)

```bash
cp .env.example .env                           # points at the dev cluster
python3 installer.py --non-interactive         # builds env/ from requirements.txt
env/bin/pip install -r requirements-dev.txt    # pytest, ruff
env/bin/python -m pytest                       # integration tests use the dev cluster
env/bin/python -m evals.run --suite seed       # retrieval eval, writes evals/reports/
```

On Windows: `py installer.py --non-interactive`, then `env\Scripts\python -m pytest`.
