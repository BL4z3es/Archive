---
id: T-022
title: Deploy wiring: easy-deploy config, systemd units, healthcheck, RM manifest, runbook
milestone: M1
wave: 8
agent: ops-engineer
executor: worker
depends_on: [T-016]
status: todo
---
# T-022: Deploy wiring: easy-deploy config, systemd units, healthcheck, RM manifest, runbook

## Goal
Make a push to `main` deploy Archive to the VPS through easy-deploy, health-checked and rolled back on failure, and make Archive a Remote Manager app.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0009-deployment.md
- context/ARCHITECTURE.md
- deploy/easy-deploy.conf
- https://github.com/BL4z3es/easy-deploy (README, examples/rm.conf, templates/app.service)
- https://github.com/BL4z3es/RM (docs/apps.md, .claude/skills/rm-app/SKILL.md)

## Owns (may create or edit only these)
- deploy/easy-deploy.conf
- deploy/archive.service
- deploy/archive-worker.service
- deploy/rm-app.toml
- archive/healthcheck.py
- .github/workflows/deploy.yml
- tests/unit/test_deploy_files.py
- docs/RUNBOOK.md

## Contract
Settings, hooks and units exactly as ADR-0009 §Deploy and §Operate. `python -m archive.healthcheck` exits 0 when healthy, 1 with a one-line reason otherwise.

## Requirements
- `easy-deploy.conf`: NAME, SERVICE_USER, PREFIX, BRANCH, STACK, PY_CHECK, SERVICES, PORT, `WRITABLE_DIRS="data"`, ENV_FILE, HEALTH_URLS per ADR-0009; hooks `before_restart` (migrations), `health_check` (healthcheck), `on_install` (create /etc/archive and a 0640 root:archive env file from the production block of `.env.example` if missing; if `/etc/remote-manager/apps.d` exists, validate `deploy/rm-app.toml` with RM's `--check-app` and install it root-owned 0644). Comment every line the way easy-deploy's examples do.
- Units: `User=archive`, `WorkingDirectory=/srv/archive`, `EnvironmentFile=-/etc/archive/archive.env`, `Environment=HF_HOME=/srv/archive/data/models`, `After=` and `Wants=postgresql@16-archive.service`, the hardening block from easy-deploy's `templates/app.service`, `ReadWritePaths=-/srv/archive/data`. API: `env/bin/python -m uvicorn archive.api.app:create_app --factory --host 127.0.0.1 --port 8795 --no-proxy-headers`. Worker: `env/bin/python -m archive.worker`.
- Confirm the port is free before settling on it: report the output of `ss -ltn | grep 8795` (expected: nothing).
- `rm-app.toml` per ADR-0009 §Operate and RM's rm-app skill: argv lists only, never a shell; parameters as whole argv elements; every action `run_as = "archive"`; `confirm = true` on `deploy` and `consolidate-now`; `update` is `steps = ["action:deploy"]`. Archive has no UI in M1, so one tab, `Overview` (blocks: status, actions, unit, logs, runs).
- Uncomment the easy-deploy `deploy` job in the workflow: `needs: check`, `if: github.ref == 'refs/heads/main'`, `uses: BL4z3es/easy-deploy/.github/workflows/deploy.yml@v1`, `secrets: inherit`.
- `docs/RUNBOOK.md`: one-time setup in order (T-000 script; first `sudo deploy/install.sh --ci-key` from a checkout on the server; the four repo secrets it prints; first push), and day-2 operations (deploy by hand, logs, rollback, rotating the CI key, adding a service token, dropping a tenant), each with copy-paste commands and expected output.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_deploy_files.py` passes: the conf passes `bash -n` and defines the ADR-0009 values; both units contain the required keys; `rm-app.toml` parses with `tomllib`, every action has an argv list (or `steps`) and `run_as = "archive"`, and no argv element contains `{` except a whole-element parameter.
2. `deploy/deploy.sh --print-config` (from the repo root) shows NAME=archive, SERVICES=archive archive-worker, PORT=8795.
3. `systemd-analyze verify deploy/archive.service deploy/archive-worker.service` reports no errors other than missing /srv/archive paths (paste the output).
4. Unal's steps from RUNBOOK.md are listed in the report with the expected output of each (MANAGER §8).
5. Reviewer agent verdict: ACCEPT.

## Out of scope
- Running anything as root.
- A web UI or RM widgets (Proposed for M2).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-022: <summary>`. Do not push or open a PR.
