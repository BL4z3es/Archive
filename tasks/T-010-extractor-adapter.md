---
id: T-010
title: Extractor adapter (OpenAI-compatible) and FakeExtractor
milestone: M1
wave: 1
agent: pipeline-engineer
executor: worker
depends_on: [T-002]
status: todo
---
# T-010: Extractor adapter (OpenAI-compatible) and FakeExtractor

## Goal
Turn an outcome summary + episodes into structured entities, facts, and procedures, model-agnostically.

## Read first
- CLAUDE.md
- context/RULES.md
- context/decisions/ADR-0008-interface.md
- context/API.md
- context/ARCHITECTURE.md

## Owns (may create or edit only these)
- archive/extract/*
- tests/unit/test_extract_*.py

## Contract
`extract.openai_compat.OpenAICompatExtractor(base_url, model, api_key, timeout)` and `extract.fake.FakeExtractor(rules)` both implement `Extractor`. `ExtractionResult` as defined in contracts.py. `extract.load(settings) -> Extractor`.

## Requirements
- Prompt template in `extract/prompt.py` as a constant; JSON-only response; validated with pydantic; one retry with the validation error appended; then raise `ValidationFailed`.
- Prompt must handle Turkish and mixed input and keep entity names in their original language and spelling.
- Predicates normalized to snake_case English; the prompt is given the current predicate list.
- Unit tests use `httpx.MockTransport`; no network in tests.
- FakeExtractor: deterministic rule-based extraction (e.g. `X lives in Y` patterns) good enough for eval timelines.

## Acceptance criteria
1. `env/bin/python -m pytest tests/unit/test_extract_*.py` passes, covering: valid response, invalid then valid on retry, invalid twice → error, timeout → error, Turkish input passthrough.
2. No provider SDK imported anywhere.
3. Reviewer agent verdict: ACCEPT.

## Out of scope
- Calling the extractor from the pipeline (T-011).

## Report
Use the final report format in `CLAUDE.md`. Commit as `T-010: <summary>`. Do not push or open a PR.
