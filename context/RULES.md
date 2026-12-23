# RULES: ironclad (research PoC phase, ADR-0010)

These rules override task files, prompts, and your own judgment. If a task seems to require breaking one, stop and report `BLOCKED`.

## R1. Contracts are frozen
`archive/contracts.py`, `archive/errors.py`, `context/API.md`, `context/DATA_MODEL.md`, `evals/bench/world.py`, `evals/conditions/base.py` change only through an ADR recorded in `tasks/BOARD.md`. Implementations conform to contracts, never the reverse. `tests/contract/` is the executable form of the contract.

## R2. Storage is SQLite + numpy behind `LongTermStore`
Persistent memory is one SQLite file (`archive.ltm.sqlite_store.SQLiteLTM`); the MCP service keeps conversations in a second one (ADR-0025). Tests may use `InMemoryLTM`. No other datastore, no server process.

## R3. No new dependencies without an ADR
Runtime: `numpy`. Optional extra `embed`: `model2vec`, and for EmbeddingGemma `onnxruntime`, `tokenizers`, `huggingface_hub` (ADR-0017). Optional extra `mcp`: `mcp` and `anyio` (imported directly), used only by `archive mcp` (ADR-0018). Optional extra `files`: `pypdf`, `Pillow`, `tinytag` (ADR-0023). `requirements.txt` installs every extra; it is what BL4z3es/installer and CI install. Dev: `pytest`, `ruff`. Everything else is stdlib. Before proposing a package with native code, check it installs on Windows ARM64 and Linux x86_64 and record the check.

## R4. Long-term memory never forgets
Normal operation never deletes or overwrites: node updates create a new version and close the old one (`valid_to`), edges are closed, episodes and access events are append-only. Every node read by preload, search or direct read is logged to the access log. One exception (ADR-0024): `forget` and `edit` of the Python library and its command line, on a user's explicit request. No agent tool deletes; agents correct memory with a new version.

## R5. Limbo is task-scoped and budgeted
Limbo is cleared on every task change before it is preloaded. Its rendered text never exceeds the budget from `archive.context.budget.compute_budget`. STM is always loaded in full; if it does not fit, `BudgetExceeded` is raised, never silent truncation.

## R6. Deterministic by default
Same inputs, same outputs: ties broken by id, sets iterated sorted, seeds explicit, clocks injectable. Rendering of nodes goes through `archive.context.render.render_node` so every condition counts tokens the same way.

## R7. Archive owns its embedder
Vectors never come from the reasoning model. A store records its `embedder_id`; a vector of another dimension or embedder raises `EmbedderMismatch`.

## R8. Fair comparisons only
Every eval condition gets the same token budget at the same point, the same store contents, and the same embedder. No condition may read gold labels (except `oracle`, which exists only as an upper bound). Parameters are tuned on dev seeds/splits and reported on held-out seeds/splits; the report states which is which.

## R9. No fabrication
Do not claim a number, a library feature, a model property, or a test result you did not observe. Unverified claims are written `UNVERIFIED:` and listed in the report. Reports are generated from runs, never typed by hand.

## R10. Multilingual by default
Turkish and English are first-class. All lexical matching runs on text folded by `archive.casefold.fold`: NFC, map `İ`, `I`, `ı` to `i`, `str.casefold()`, strip U+0307. `fold('İSTANBUL') == fold('istanbul')`, `fold('IŞIK') == fold('ışık')`.

## R11. Retrieval changes are eval-gated
A change to Limbo scoring, packing, search, or the embedder attaches an eval report (`evals/reports/`) against the current baseline on the dev split.

## R12. No real personal data in the repo
Benchmarks are fictional (TaskWorld) or public (downloaded at run time into `evals/data/`, which is git-ignored, never committed).

## R13. Stay in scope
Edit only files your task owns. No drive-by refactors, no speculative features.

## R14. No containers
No Docker, Podman, compose files, devcontainers, or CI service containers.

## Style
- Python 3.11+, type hints, `ruff` clean (config in `pyproject.toml`).
- Plain dataclasses; no ORM; SQL as module constants, always parameterised.
- Small modules; docs use tables and headers over prose; no em dashes in docs.
