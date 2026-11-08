---
id: T-034
title: Encrypted nightly backups with pluggable destinations (ADR-0010)
milestone: M3
wave: 12
agent: ops-engineer
executor: local
depends_on: [T-027]
status: todo
---
# T-034: Encrypted nightly backups with pluggable destinations (ADR-0010)

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0010-encryption-at-rest.md
- docs/RUNBOOK.md

## Owns (may create or edit only these)
- archive/backup/*
- deploy/archive-backup.service
- deploy/archive-backup.timer
- deploy/easy-deploy.conf
- deploy/rm-app.toml
- docs/RUNBOOK.md
- context/decisions/ADR-0010-encryption-at-rest.md
- tests/**/test_backup*.py

## Contract
`python -m archive.backup run|list|restore-plan`; destinations from the policy store.

## Requirements
- Per tenant `pg_dump -Fc`, encrypted with the `age` CLI to recipients from settings (key never on the VPS); a manifest per run.
- Destination connectors behind one protocol: `folder` (e.g. RM's Google Drive sync folder), `rclone` (gdrive, onedrive, dropbox, b2, s3), `ssh` (rsync/scp), `github` (private repo), `rm` (Remote Manager). Default: folder for Google Drive.
- Retention keeps forget tombstones so a restore re-applies forgets; restore-plan prints the steps.
- Unal's root steps (install age, create the folder, key) in the RUNBOOK.

## Acceptance criteria
1. Tests with a fake age and fake destinations; one real run to a local folder; reviewer ACCEPT.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-034: <summary>`. Do not push or open a PR.
