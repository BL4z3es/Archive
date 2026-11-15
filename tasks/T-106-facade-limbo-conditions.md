---
id: T-106
title: MemorySystem facade, Limbo eval conditions and ablations, CLI demo, optional LLM client
executor: manager
depends_on: [T-102, T-103, T-104]
status: todo
---
# T-106: Facade, Limbo conditions, demo

- `archive/core.py`: `MemorySystem` per `context/API.md` §6 (lifecycle in ARCHITECTURE §5).
- `evals/conditions/limbo.py`: `limbo` and the five ablations (`evals/README.md` §2), registered into the T-104 registry. Uses the budget the runner passes (R8).
- `archive/__main__.py`: `python -m archive demo` walks a small bilingual scenario (two tasks, a switch, a refocus, a tool search) and prints each ContextPack.
- `archive/llm/`: optional OpenAI-compatible chat client (stdlib `urllib`) and a tool loop over `LTMTools`, enabled only by `ARCHIVE_LLM_BASE_URL` / `ARCHIVE_LLM_API_KEY` / `ARCHIVE_LLM_MODEL`; tests use a scripted fake.
- Tests: `tests/integration/test_core.py`, `tests/evals/test_limbo_conditions.py`.
