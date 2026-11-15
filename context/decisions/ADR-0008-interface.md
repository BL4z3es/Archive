# ADR-0008: Library first, thin HTTP service; OpenAI-compatible extractor adapter
Status: Parked by ADR-0010 (research PoC phase)
Date: 2026-11-06

## Context
The orchestrator lives in another repo and may run in another process or machine. Tests and evals want direct calls without HTTP. The extraction model must be swappable (model-agnostic).

## Decision
- `archive` is a Python library with the full API (API.md §1). `archive.api` is a FastAPI app that maps 1:1 to it (API.md §2). `archive.client` is an HTTP SDK with the same method names.
- Auth: static service token(s) from env in M1. Per-caller tokens and scopes in M2 if needed.
- Extractor: one implementation that speaks the OpenAI-compatible `/chat/completions` JSON-schema/JSON-mode interface over `httpx`, configured by `ARCHIVE_EXTRACTOR_BASE_URL`, `ARCHIVE_EXTRACTOR_MODEL`, `ARCHIVE_EXTRACTOR_API_KEY`. Works with OpenAI, OpenRouter, vLLM, llama.cpp server, and others exposing that interface. A `FakeExtractor` for tests.
- MCP exposure is deferred; it can wrap the library later without changing contracts.

## Consequences
- One semantics, three entry points; contract tests run the same cases against library and HTTP.
- Provider-specific features (native tool calling, structured outputs differences) are not used; the extractor validates JSON itself and retries once on schema failure.

## Alternatives rejected
- gRPC: more tooling, no benefit at this scale.
- Provider SDKs: one dependency per provider.
