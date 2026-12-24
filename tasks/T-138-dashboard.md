---
id: T-138
title: Archive in Remote Manager, size, state and contents
executor: manager
depends_on: [T-136]
status: review
---
# T-138: dashboard for Remote Manager (ADR-0028)

## Goal
Remote Manager shows Archive as an app: its state, its size, what is in it, and which clients wrote.

## Owns
`archive/service/dashboard.py`, `deploy/rm-app.toml`, `tests/integration/test_dashboard.py`; the two routes in `daemon.py`; the documents named in the ADR.

## Done when
- `ruff` and `pytest` pass.
- The document is valid for the schema of RM.
- A request without the header of RM, or through the proxy, gets 401.

## Known gaps
- The size of a file in the conversations is not shown per file.
