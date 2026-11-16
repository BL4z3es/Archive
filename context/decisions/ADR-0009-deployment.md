# ADR-0009: Native Postgres, easy-deploy, Remote Manager, claude-tasks workers; no containers
Status: Parked by ADR-0010 (research PoC phase)
Date: 2026-11-06

## Context
Unal runs everything on one RackNerd VPS reached over Tailscale: Nebula (with its own PostgreSQL in the main cluster), Remote Manager (root daemon, app platform), and claude-tasks (Claude Remote sessions in a systemd + Landlock sandbox, which is where the manager's workers run). Deploys go through his own easy-deploy (push to `main` → SSH forced command → `deploy.sh` → health check → rollback). He does not use containers, and does not want them here.

Archive needs Postgres + pgvector for production, for workers' integration tests, for the laptop, and for CI.

## Decision

### No containers (R19)
No Docker, compose, devcontainers or CI service containers anywhere.

### Postgres: two native clusters of Archive's own on the VPS
Created once by `sudo deploy/postgres-setup.sh` (idempotent; tested 2026-11-06 on Ubuntu 24.04 + PostgreSQL 16.15 + pgvector 0.6.0):

| Cluster | Port | Listens | Auth | Holds |
|---|---|---|---|---|
| `archive` | 5433 | unix socket only | peer, OS user `archive` only | real memory |
| `archivedev` | 5434 | 127.0.0.1, ::1, the Tailscale IPv4 | scram, role `archive_dev`, password `archive_dev` (not a secret) | fictional data only (R18) |

- Separate clusters, not databases in Nebula's main cluster: a Postgres restart, upgrade or misconfiguration for Archive cannot take Nebula's database down, and vice versa.
- Production has no password to leak. claude-tasks sessions run as a different OS user, so even with loopback access they cannot authenticate to it.
- `vector`, `pg_trgm`, `pgcrypto` are installed in each cluster's `template1` (vector is not a trusted extension), so tenant databases inherit them without superuser.
- UTF8 + C.UTF-8 enforced (R15).

### Environments
| Environment | Postgres | Python env | `ARCHIVE_DB_PREFIX` |
|---|---|---|---|
| Production `/srv/archive` | `archive` via `/var/run/postgresql:5433` | `env/` by `installer.py` | `archive` |
| claude-tasks worker | `archivedev` via 127.0.0.1:5434 | `env/` in its clone | `archive_t_<8 hex>` per test session |
| Laptop (Windows ARM64) | `archivedev` via the tailnet name:5434 | `env\` | `archive_t_<8 hex>` / `archive_dev` |
| GitHub Actions | runner-local, made by the same `deploy/postgres-setup.sh` | `env/` | `archive_t_<8 hex>` |

### Deploy: easy-deploy v1
- `deploy/easy-deploy.conf`: `NAME=archive`, `SERVICE_USER=archive`, `PREFIX=/srv/archive`, `BRANCH=main`, `STACK=python`, `PY_CHECK="-c 'import archive.api.app'"`, `SERVICES="archive archive-worker"`, `PORT=8795` (loopback; T-022 confirms it is free with `ss -ltnp`), `HEALTH_URLS="http://127.0.0.1:8795/v1/health"`, `ENV_FILE=/etc/archive/archive.env`, no `SITE` (never public).
- `before_restart`: `"$PY" -m archive.migrate --control --all-tenants` (R17: every migration tolerates the previous commit's code, because a rollback does not undo it).
- `health_check`: `"$PY" -m archive.healthcheck` (control db reachable, active embedder loads, one tenant round-trip on a canary tenant).
- `on_install` (root): create `/etc/archive` (0750 root:archive) and a 0640 `archive.env` if missing; install `deploy/rm-app.toml` into Remote Manager's `apps.d` after `--check-app` validates it, if RM is present.
- `.github/workflows/deploy.yml`: `check` job (installer, dev requirements, `sudo deploy/postgres-setup.sh`, ruff, pytest) then `uses: BL4z3es/easy-deploy/.github/workflows/deploy.yml@v1`.
- Only a push to `main` deploys. Only Unal merges to `main`.

### Operate: Remote Manager app
`deploy/rm-app.toml` (id `archive`, icon `database`, upstream `http://127.0.0.1:8795`, units `archive.service` and `archive-worker.service`, repo = Unal's editable checkout, `health = { path = "/v1/health" }`). Actions run as `archive`: `deploy` (runs `/srv/archive/deploy/deploy.sh`; the `update` action is `steps = ["action:deploy"]` because the running code is the CI-deployed root, not the checkout), `migrate-status`, `consolidate-now` (param `person_id`), `invariants` (read-only check), `eval-seed` (against the dev cluster). Because the repo is on GitHub, RM's Status page can escalate an unhealthy Archive straight to a claude-tasks fix session.

### Build: claude-tasks workers
Workers are Claude Remote sessions on the same VPS. They have no sudo and write only their own clone/HOME/TMPDIR, but loopback is reachable, so integration tests use `archivedev` on 127.0.0.1:5434 with a random prefix and drop what they create. Anything needing root (`postgres-setup.sh`, `install.sh`, installing the RM manifest) is Unal's step.

### Scheduling
Nightly consolidation is scheduled by `archive-worker` itself (a `schedules` row per tenant in Postgres, local time from `ARCHIVE_CONSOLIDATE_AT`, default `03:30 Europe/Istanbul`), not by cron or systemd timers: state stays in Postgres and survives redeploys, and easy-deploy only has to manage two units.

## Consequences
- The dev cluster is a shared resource on the VPS: parallel workers isolate by prefix; `scripts/drop_test_dbs.py` cleans leaks.
- Laptop integration tests need the tailnet up. Unit tests do not need a database.
- The VPS's RAM is shared with Nebula, RM, claude-tasks (MemoryMax 3G) and two clusters plus an embedding model. `postgres-setup.sh` warns under 1 GB available; T-021 measures real usage.
- CI runs the real setup script, so a broken `postgres-setup.sh` fails CI, not the server.

## Alternatives rejected
- Docker/compose for Postgres in dev and CI: against R19, and it would test against something other than what production runs.
- Archive databases inside Nebula's main cluster: couples two products' uptime and upgrades.
- One cluster with a password-protected prod role next to the dev role: a readable password on a machine where sandboxed agents run is a leak waiting to happen; peer auth in a socket-only cluster removes the secret entirely.
- systemd timers for consolidation: more units for easy-deploy to manage, state outside Postgres.
- Public exposure through Caddy: Archive holds a whole life's memory; it is reached by the orchestrator on loopback and by Unal through RM on the tailnet only.
