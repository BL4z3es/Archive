# ADR-0005: Only verified outcomes become memories; episodes are evidence
Status: Parked by ADR-0010 (research PoC phase)
Date: 2026-11-06

## Context
Axiom-AGI §4 and §13: the Memory Commit Pipeline receives verified outcomes from Tests & Confirmations, single ad-hoc agents, and the Harness boss layer. Agents with root access to someone's life will produce wrong intermediate beliefs; storing them as memory poisons every future task.

## Decision
- Two inputs, two stores: `log_episode` (anything, raw, append-only, never retrieved as "knowledge") and `commit(VerifiedOutcome)` (the only path into `facts`/`memories`).
- Allowed verifiers: `tests_confirmations`, `adhoc_agent`, `harness_boss`, `user`, plus internal `nightly` for consolidation.
- Working-set inline notes are scratch; they never auto-promote.
- Commit is async and idempotent on `outcome_id`.

## Consequences
- Memory quality is bounded by verification quality upstream; Archive records `verified_by` so trust can be weighted later.
- Episodes can still be searched as evidence (and summarised nightly into `summary` memories, which carry `verified_by='nightly'`).

## Alternatives rejected
- Extract memories from every message (Mem0-style): high recall, poor precision, no trust boundary.
