---
id: T-000
title: Provision native Postgres clusters on the VPS (Unal runs it)
milestone: M0
wave: 0
agent: unal
executor: human
depends_on: []
status: todo
---
# T-000: Provision native Postgres clusters on the VPS (Unal runs it)

## Goal
Create Archive's two native clusters and the `archive` OS user on the RackNerd VPS, so workers (claude-tasks, loopback) and the laptop (tailnet) have a dev database and production has its own socket-only cluster.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0009-deployment.md
- deploy/postgres-setup.sh

## Owns (may create or edit only these)
- (nothing in the repo: server state only)

## Contract
`deploy/postgres-setup.sh` as committed (tested 2026-11-06 on Ubuntu 24.04, PostgreSQL 16.15, pgvector 0.6.0).

## Requirements
- From any checkout of Archive on the VPS: `sudo deploy/postgres-setup.sh --print` first, then `sudo deploy/postgres-setup.sh`.
- It installs `postgresql-<major>-pgvector` only if missing, never modifies the `main` cluster (Nebula), and refuses a non-UTF8 cluster.
- If Tailscale is installed, the dev cluster also listens on the Tailscale IPv4 (set `DEV_TAILNET=false` to keep it loopback-only).

## Acceptance criteria
1. `pg_lsclusters` lists `archive` (5433) and `archivedev` (5434) as online, and `main` unchanged.
2. `sudo -u archive psql -h /var/run/postgresql -p 5433 -d archive_control -c "SELECT extversion FROM pg_extension WHERE extname = 'vector'"` prints 0.6.0 or newer.
3. `PGPASSWORD=archive_dev psql -h 127.0.0.1 -p 5434 -U archive_dev -d postgres -c 'SELECT 1'` prints 1.
4. From the laptop over Tailscale (optional): the same dev query with `-h racknerd-vps.taila90cd3.ts.net` prints 1.

## Out of scope
- Installing the Archive service (T-022).

## Report
Tell the manager each acceptance command and its real output.
