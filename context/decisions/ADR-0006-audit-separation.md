# ADR-0006: Archive is not the audit log; transactional outbox
Status: Parked by ADR-0010 (research PoC phase)
Date: 2026-11-06

## Context
Axiom-AGI §14: the audit log records what every sub-agent did and why, for the user's oversight. Memory is for Axiom to learn. Mixing them means the user's oversight record could be consolidated, decayed, or forgotten by the system being overseen.

## Decision
- Archive stores no audit trail.
- Every state change writes an `outbox_events` row in the same transaction; a dispatcher delivers to an `EventSink` (the audit log service in Axiom-AGI, or a log sink in dev).
- Event payloads carry ids and counts only, never memory content.

## Consequences
- At-least-once delivery; consumers dedupe on event id.
- The audit log can reference memory ids that are later forgotten; it learns that from `memory.forgotten`.

## Alternatives rejected
- Writing audit entries directly to another service inside the commit: dual-write inconsistency.
