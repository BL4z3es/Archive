# ADR-0002: One database per person on one server
Status: Parked by ADR-0010 (research PoC phase)
Date: 2026-11-06

## Context
Axiom-AGI "stamped copies": every person gets a private brain. Isolation must be strong enough that a bug cannot leak one person's memory into another's recall, and deletion of a person must be total.

## Decision
- One Postgres cluster (`archive`, ADR-0009); a control database `<prefix>_control`; one database per person named `<prefix>_p_<first 16 hex of sha256(person_id)>`. `<prefix>` is `ARCHIVE_DB_PREFIX`: `archive` in production, `archive_dev` for manual dev, `archive_t_<8 hex>` per test session so parallel workers on the shared dev cluster never collide.
- `TenantRouter` is the only component that maps `person_id` to a database. Auto-provision on first use (configurable).
- Migrations are versioned separately for control and tenant schemas; the runner upgrades tenants one by one and records versions.
- Connection pools per tenant, lazily created, LRU-evicted.

## Consequences
- Isolation is enforced by Postgres, not by `WHERE person_id = ...` discipline.
- Deleting a person is `DROP DATABASE`.
- Migrations take O(tenants) time. Acceptable for the planned scale (tens to low thousands). Revisit beyond that.
- Connection count grows with active tenants; LRU pool eviction and small pools (min 0, max 4) keep it bounded.

## Alternatives rejected
- Shared tables with `person_id` + row-level security: one missing policy leaks a life. Deletion is a long cascading delete.
- Schema per person: similar isolation, but extensions and search_path handling are more error-prone, and `DROP DATABASE` is cleaner.
- Server per person: cost.
