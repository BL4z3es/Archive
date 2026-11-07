# RUNBOOK: Archive on the VPS

Everything here runs on the RackNerd VPS over Tailscale. Root steps are Unal's (no agent has root, ADR-0009). Commands are copy-paste; each lists the output that means it worked.

Paths: deploy root `/srv/archive` (CI-managed, never edit), editable checkout `~/srv/Archive` (UNVERIFIED path: any checkout of the repo works for the one-time steps), env file `/etc/archive/archive.env`.

## One-time setup (in order)

### 1. Postgres clusters (T-000)

From any checkout on the VPS:

```bash
sudo deploy/postgres-setup.sh --print
```

Expected: one line, `PG_MAJOR=16 PROD_PORT=5433 DEV_PORT=5434 SERVICE_USER=archive DEV_TAILNET_IP=100.x.y.z`.

```bash
sudo deploy/postgres-setup.sh
```

Expected: ends with `==> Done.` and a `pg_lsclusters` table listing `16 archive 5433 online` and `16 archivedev 5434 online`, with `main` unchanged.

```bash
sudo -u archive psql -h /var/run/postgresql -p 5433 -d archive_control -tAc "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
```

Expected: `0.6.0` (or newer).

```bash
PGPASSWORD=archive_dev psql -h 127.0.0.1 -p 5434 -U archive_dev -d postgres -tAc 'SHOW server_encoding'
```

Expected: `UTF8`. This is also what claude-tasks workers need to run integration tests.

### 2. Port 8795 is free

```bash
ss -ltn | grep 8795
```

Expected: no output (nothing listens on 8795 yet).

### 3. First install

From a checkout of `main` on the VPS (after Unal merged the integration branch):

```bash
sudo deploy/install.sh --ci-key
```

Expected, in order: `/srv/archive` built as user `archive`; `env/` created by installer.py; `Wrote /etc/archive/archive.env (service token inside; read it with sudo)`; `Installed the Remote Manager app (apps.d/archive.toml)` (or a warning if RM's `--check-app` refused it); migrations applied (`control archive_control: applied [1]`); units `archive` and `archive-worker` started; health check passing; and finally the four repository secrets.

### 4. Repository secrets

Set the four values `install.sh --ci-key` printed on GitHub (Settings, Secrets and variables, Actions) for `BL4z3es/Archive`:

| Secret | Value |
|---|---|
| `VPS_HOST` | the server's address |
| `VPS_USER` | `archive` |
| `VPS_KNOWN_HOSTS` | the server's host keys, as printed |
| `VPS_SSH_KEY` | the CI key's private half; then delete it from the server as install.sh says |

### 5. First push

Merge to `main` (only Unal does this). The `Check and deploy` workflow runs `check` (native Postgres on the runner, ruff, pytest), then easy-deploy's `deploy` job.

Expected: both jobs green; on the VPS:

```bash
curl -s http://127.0.0.1:8795/v1/health
```

Expected: `{"status":"ok","db":"ok","embedder_id":"fake-hash@1:64","commit":"<sha>"}` (embedder id changes when T-008 sets the model).

### 6. Remote Manager

Open RM in the browser on the tailnet: the sidebar shows **Archive** with one tab, Overview (status, actions, units, logs, runs). If RM refused the manifest, fix what `--check-app` printed and run step 3 again (it is idempotent):

```bash
cd /srv/rm && sudo env/bin/python -B -m app.main --check-app /srv/archive/deploy/rm-app.toml -c /etc/remote-manager/config.toml
```

Expected: the app's tabs and actions, no errors. Before that, set `repo` in `deploy/rm-app.toml` to the real path of the editable checkout.

## Day-2 operations

| Task | Command | Expected |
|---|---|---|
| Deploy by hand | `sudo -u archive /srv/archive/deploy/deploy.sh` (or RM: Archive, Deploy) | `deployed <sha>`; on failure it rolls back and exits 1 |
| What would deploy use | `/srv/archive/deploy/deploy.sh --print-config` | `NAME=archive`, `SERVICES=archive\ archive-worker`, `PORT=8795` |
| API logs | `journalctl -u archive -n 100 --no-pager` | uvicorn lines; no memory content is logged |
| Worker logs | `journalctl -u archive-worker -n 100 --no-pager` | sweep lines; `archive.events` JSON lines (ids only) |
| Health | `curl -s http://127.0.0.1:8795/v1/health` and `sudo -u archive /srv/archive/env/bin/python -m archive.healthcheck` | `"status":"ok"` and `healthy` |
| Migration status | `sudo -u archive /srv/archive/env/bin/python -m archive.migrate --status` (RM: Migration status) | `0 active or suspended tenant(s) with pending migrations` |
| Invariants | `sudo -u archive /srv/archive/env/bin/python -m archive.ops invariants` (RM: Check invariants) | `0 tenant(s) with violations` |
| Seed eval (dev cluster) | `sudo -u archive /srv/archive/env/bin/python -m archive.ops eval-seed` (RM: Eval) | a metrics line; report in `/srv/archive/data/eval-seed.md` |
| Roll back | automatic: a deploy whose health check fails redeploys the previous commit. By hand: `git revert <sha>` on a branch, merge to `main` | previous code healthy; migrations stay applied, they are expand-only (R17) |
| Rotate the CI key | `sudo /srv/archive/deploy/install.sh --ci-key`, then update `VPS_SSH_KEY` on GitHub | new key works on the next push; the old key is gone from `authorized_keys` |
| Add a service token | edit `/etc/archive/archive.env` as root: `ARCHIVE_SERVICE_TOKENS=<old>,<new>` (comma-separated), then `sudo systemctl restart archive` | requests with the new `Authorization: Bearer` token answer 2xx; remove the old one the same way |
| Drop a tenant (person deleted) | export first if needed (T-019), then `sudo -u archive /srv/archive/env/bin/python -m archive.ops drop-tenant <person_id> --yes` | `dropped archive_p_<hash>`; tenant status `deleted`; a deleted person is never silently re-provisioned |
| Clean leaked test databases (dev) | `PGPASSWORD=archive_dev /srv/archive/env/bin/python /srv/archive/scripts/drop_test_dbs.py --prefix archive_t_ --older-than 24h` (from a shell with the dev settings) | `N of M matching databases dropped` |

## What only Unal can do

| Step | Why |
|---|---|
| `sudo deploy/postgres-setup.sh` (T-000) | root; creates clusters and the `archive` OS user |
| `sudo deploy/install.sh --ci-key` and the four secrets | root; SSH key with a forced command |
| RM `--check-app` and the manifest install | root; RM runs actions as other users |
| Merging to `main` | a push to `main` deploys to production |
| win-arm64 checks (psycopg wheel, embedder runtime) | only the laptop can run them |
