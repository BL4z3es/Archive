# ADR-0003: Bitemporal facts and memories; supersede, never overwrite
Status: Accepted
Date: 2026-11-06

## Context
A personal brain's knowledge changes (moved city, changed job, new preference). Overwriting loses history and makes "what did Axiom believe on date X, and why did it act that way" unanswerable. Returning a stale fact as current is the worst memory failure for the demo.

## Decision
- `valid_from` / `valid_to`: when the fact was true in the world.
- `recorded_at`: when Archive learned it.
- New information for a functional predicate closes the old fact (`valid_to`, `status='superseded'`, `superseded_by`) and inserts the new one, in one transaction.
- Semantic memories mirror their fact's lifecycle.
- Default recall returns only current facts; `as_of` and `include_superseded` expose history.
- Hard deletion only through `forget`.

## Consequences
- Tables grow monotonically; consolidation and indexes on `status` keep recall fast.
- The commit pipeline needs a predicate functionality model (`predicates.functional`).

## Alternatives rejected
- Last-write-wins updates: loses history, breaks explainability.
- Append-only without validity intervals: recall cannot tell current from stale without an LLM at read time.
