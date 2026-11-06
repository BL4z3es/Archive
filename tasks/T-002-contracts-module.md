---
id: T-002
title: Encode contracts: contracts.py, errors.py, core.py facade
milestone: M1
wave: 0
agent: architect
executor: manager
depends_on: [T-001]
status: todo
---
# T-002: Encode contracts: contracts.py, errors.py, core.py facade

## Goal
Turn API.md into importable code so every later task builds against the same types. This is the shared foundation workers start from.

## Read first
- CLAUDE.md
- context/RULES.md
- context/API.md
- context/DATA_MODEL.md
- context/ARCHITECTURE.md

## Owns (may create or edit only these)
- archive/contracts.py
- archive/errors.py
- archive/core.py
- archive/__init__.py
- tests/unit/test_contracts.py

## Contract
Every model, Protocol, and exception in API.md, with identical names and fields. `core.py` defines `Archive` (with `connect`, `for_person`) and `TenantArchive` (attributes `person_id`, `pool`, `settings`, `embedder`, `extractor`). Every method lazily imports and calls `archive.<module>.service.<method>(self, ...)`; if that module or function does not exist yet it raises `NotImplementedError("T-XXX")` naming the implementing task. `Archive.connect`/`for_person` lazily use `archive.tenancy.router.TenantRouter`. Result: later tasks never need to edit core.py.

## Requirements
- Pydantic v2 models, `model_config = ConfigDict(extra='forbid')` on all inputs.
- Validators: `WorkingSetAdd` exactly one of memory_id/inline_text; `ForgetRequest` at least one selector; `RecallQuery.k` 1..100.
- `archive/__init__.py` re-exports `Archive`, `TenantArchive`, and all models.
- Add the internal models API.md references but does not spell out (`EpisodeRef`, `SignalRef`, `JobRef`, `WorkingSetItem`, `ExtractionResult`, `OutboxEvent`, `EntityView`, `GraphView`, `GraphBundle`, `ConsolidateRequest`, `ConsolidationReport`) and document their fields in API.md in the same commit. This is the only time contracts change without an ADR.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_contracts.py` passes: round-trip every model through JSON; validators reject bad input.
2. `env/bin/python -c "import archive; print(archive.TenantArchive)"` works.
3. API.md and contracts.py agree (reviewer agent checks field by field).
4. Reviewer agent verdict: ACCEPT.

## Out of scope
- Any implementation behind the facade.

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-002: <summary>`. Do not push or open a PR.
