---
id: T-001
title: Bootstrap tooling: easy-deploy init, installer.py, requirements, pytest/ruff, CI without containers
milestone: M1
wave: 0
agent: manager
executor: manager
depends_on: [T-000]
status: todo
---
# T-001: Bootstrap tooling: easy-deploy init, installer.py, requirements, pytest/ruff, CI without containers

## Goal
Make the environment build and the tests run the same way in a claude-tasks worker clone, on the laptop, and in GitHub Actions, with native Postgres only.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0001-stack.md
- context/decisions/ADR-0009-deployment.md
- https://github.com/BL4z3es/easy-deploy (README)

## Owns (may create or edit only these)
- installer.py
- deploy/deploy.sh
- deploy/install.sh
- deploy/easy-deploy.conf (skeleton; T-022 finalizes)
- deploy/archive.service (skeleton; T-022 finalizes)
- .github/workflows/deploy.yml
- requirements.txt
- requirements-dev.txt
- pyproject.toml
- archive/config.py
- tests/conftest.py
- tests/unit/test_smoke.py
- tests/integration/test_db_smoke.py
- scripts/drop_test_dbs.py

## Contract
`archive.config.Settings` (pydantic-settings) reads every variable in `.env.example`; `get_settings()` is cached; `Settings.dsn(dbname)` builds a libpq conninfo that works for both a TCP host and a unix-socket directory host. Test fixture `db_prefix` (session scope) yields `archive_t_<8 hex>` and drops every database starting with it at teardown.

## Requirements
- Engine files come from easy-deploy, unedited: `git clone https://github.com/BL4z3es/easy-deploy $TMPDIR/easy-deploy && $TMPDIR/easy-deploy/init.sh --name archive --stack python --port 8795 --user archive --prefix /srv/archive --branch main -y`. No `--site`: Archive is never public. Commit `installer.py`, `deploy/deploy.sh`, `deploy/install.sh` as written.
- Dependencies exactly from the ADR-0001 allowlist, minus the embedding runtime (added by T-008). `requirements.txt` for runtime, `requirements-dev.txt` for pytest/pytest-asyncio/ruff. Lower bounds, not exact pins.
- `pyproject.toml` holds tool config only: ruff (line length 100; E,F,I,UP,B,ASYNC) and pytest (`asyncio_mode = "auto"`, `pythonpath = ["."]`, marker `integration`).
- Integration tests skip with a clear message when the dev cluster is unreachable, except when `ARCHIVE_REQUIRE_DB=1` (CI sets it), where they fail.
- `.github/workflows/deploy.yml`: one `check` job on every push and pull request: checkout, `sudo DEV_TAILNET=false deploy/postgres-setup.sh`, `python3 installer.py --non-interactive --check none`, `env/bin/pip install -r requirements-dev.txt`, ruff check + format check, pytest with `ARCHIVE_PG_HOST=127.0.0.1 ARCHIVE_PG_PORT=5434 ARCHIVE_PG_USER=archive_dev ARCHIVE_PG_PASSWORD=archive_dev ARCHIVE_REQUIRE_DB=1`. The easy-deploy `deploy` job is present but commented out with `# enabled by T-022`. No `services:` block, no containers (R19).
- `scripts/drop_test_dbs.py --prefix archive_t_ --older-than 24h`: drops only databases whose names start with the given prefix (refuses a prefix not starting with `archive_t_`).
- psycopg on win-arm64: record in the report whether `psycopg[binary]` installs there. Workers cannot test it; it goes on Unal's list (MANAGER §8).

## Acceptance criteria
1. In a fresh clone: `python3 installer.py --non-interactive --check none && env/bin/pip install -r requirements-dev.txt` succeeds.
2. `env/bin/python -m ruff check . && env/bin/python -m ruff format --check .` passes.
3. `env/bin/python -m pytest` passes against the dev cluster: a unit smoke test, and an integration test that creates `<prefix>_smoke`, asserts `server_encoding = 'UTF8'` and that `vector`, `pg_trgm`, `pgcrypto` are present (inherited from template1), then drops it.
4. After the test session, `SELECT datname FROM pg_database WHERE datname LIKE 'archive_t_%'` returns no database from that session.
5. The `check` job is green on `integration/archive`.
6. `git ls-files | grep -i -E 'docker|compose|containerfile'` prints nothing, and the workflow has no `services:` key.
7. Reviewer agent verdict: ACCEPT.

## Out of scope
- Any Archive logic.
- Finalizing the deploy config (T-022).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-001: <summary>`. Do not push or open a PR.
