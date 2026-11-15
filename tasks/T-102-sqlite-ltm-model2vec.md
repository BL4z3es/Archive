---
id: T-102
title: SQLite long-term store and model2vec embedder
executor: worker
depends_on: [T-101]
status: todo
---
# T-102: SQLite long-term store and model2vec embedder

## Goal
The persistent long-term memory: `SQLiteLTM`, a `LongTermStore` that keeps everything (nodes with versions, word-labelled edges, one embedding per node, episodes, access log) in one SQLite file, and the real multilingual embedder used for benchmark runs.

## Read first
`CLAUDE.md`, `context/RULES.md`, `context/DATA_MODEL.md` (the exact SQLite layout), `context/API.md` §1 and §2, `archive/contracts.py`, `archive/ltm/memory_store.py` (the reference behaviour; match it), `tests/contract/test_ltm_contract.py` (your acceptance test).

## Owns (create or edit only these)
- `archive/ltm/sqlite_store.py`
- `archive/embed/model2vec.py`
- `tests/unit/test_sqlite_store.py` (extra SQLite-specific tests)
- `tests/unit/test_model2vec.py`

Do not edit `archive/contracts.py`, `archive/errors.py`, `archive/ltm/memory_store.py`, `archive/ltm/__init__.py`, `archive/embed/__init__.py`, `tests/contract/`, `pyproject.toml`, or any doc. If the contract looks wrong, report it under Known gaps; do not change it.

## Requirements

### SQLiteLTM
- `SQLiteLTM(path, embedder_id, clock=utcnow)`; `":memory:"` works. Implements every `LongTermStore` method with the semantics of `InMemoryLTM`.
- Schema, pragmas, time encoding (integer microseconds UTC), FTS5 tables and scoring exactly as in `context/DATA_MODEL.md`. Create on first open; `meta.embedder_id` set on first open; reopening with a different `embedder_id` raises `EmbedderMismatch`; `meta.dim` set by the first vector, later vectors of another dim raise `EmbedderMismatch`; a file with `schema_version` > 1 raises `ConfigError`.
- `knn`: numpy brute force over a cached matrix of current vectors (ids sorted), rebuilt lazily after vector writes; respects `kinds` and `exclude`; ties by id.
- `text_search` / `episode_search`: fold the query with `archive.casefold.tokens`, build an FTS5 query of double-quoted tokens joined by ` OR ` (escape `"` inside tokens), score `-bm25(...)`, only positive scores, ties by id. Empty query or `k <= 0` returns `[]`.
- `update_node`: one transaction (close old row, insert new version, replace FTS row, replace vector if given). Writes use transactions; a failed write leaves no partial state.
- Kinds come back as `NodeKind`, reasons as `AccessReason`, datetimes as aware UTC.
- Performance target (measure and report, do not over-engineer): 10,000 nodes with 256-dim vectors insert in < 10 s and `knn(k=10)` < 50 ms on the worker machine.

### Model2VecEmbedder
- `Model2VecEmbedder(model="minishlab/potion-multilingual-128M")`, lazy import of `model2vec` (raise `archive.errors.ConfigError` with the install hint if missing). `embedder_id = f"model2vec@{model}:{dim}"`, `dim` from the loaded model. `embed(texts)` returns float32 `(n, dim)`, rows L2-normalised (zero rows stay zero), `embed([])` returns `(0, dim)`.
- Load the model once per instance; batch encode.
- Tests in `tests/unit/test_model2vec.py` are marked `@pytest.mark.slow` and skip cleanly if `model2vec` is not installed or the model cannot be downloaded. Include one cross-lingual check: cosine("Ankara Türkiye'nin başkentidir", "The capital of Turkey is Ankara") > cosine(first, "Kedi süt içer").

## Acceptance criteria
1. `python -m pytest tests/contract -q`: every test passes for both `memory` and `sqlite` params (no sqlite skips).
2. `python -m pytest tests/unit -q` passes; with `pip install -e '.[embed]'` the slow model2vec tests pass too (run them and report the result).
3. `python -m ruff check . && python -m ruff format --check .` clean.
4. Extra SQLite tests cover: reopen persistence of every table, rollback on a failing write (e.g. `add_edge` to a missing node leaves no row), WAL mode on, schema_version guard, dim mismatch.
5. Report the measured insert and knn timings for 10,000 nodes.

## Setup
```bash
python3 -m venv env && env/bin/pip install -e '.[dev,embed]'
```

## Out of scope
Vector indexes, migrations beyond schema v1, any other module.
