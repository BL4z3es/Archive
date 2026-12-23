# CLAUDE.md: working in Archive

You are working on **Archive**, a research proof of concept of a three-tier memory system for LLM agents (short-term memory, Limbo, long-term graph), built for a paper and a TÜBİTAK 2204-A project (ADR-0010). The end goal is benchmark scores that show the system is worth using. Read this file fully, then `context/RULES.md`. Those two files override anything else you think you know.

## The 2204-A branch is frozen (read before any commit)

The branch `2204a` is the TÜBİTAK 2204-A paper line: Archive v6 as benchmarked, the benchmark harnesses and the retention evaluations. Scope and rules: `docs/2204A.md` on that branch.

- **Never commit, push, merge or rebase onto `2204a`** unless Unal explicitly asks for that branch in the current session. Unal is to protect it on GitHub (pull requests only, no force-push, no deletion); until then this rule is the only guard.
- New features (coding tasks, repo memory, integrations, storage formats) go to `main` or a feature branch, never to `2204a`.
- `main` reproduces v6 but not v7 (ADR-0023): run v7 paper checks on `2204a`.
- Do not change the v6 config (`evals/amb/provider.py` `v6`, `evals/configs/frozen.json`, EmbeddingGemma float32 vectors) or reported numbers in `docs/RESULTS.md` on any branch without an ADR; the paper's numbers depend on them.
- Changes flow `2204a` -> `main`, never `main` -> `2204a` wholesale.

## Read before you touch code

| If you are doing... | Read |
|---|---|
| Anything | `context/RULES.md`, `context/CONTEXT.md` |
| Long-term store, schema | `context/DATA_MODEL.md`, `context/API.md` §1, `tests/contract/test_ltm_contract.py` |
| STM, Limbo, context, tools | `context/ARCHITECTURE.md` §2 to §5, `context/API.md` §3 to §6 |
| Evals | `evals/README.md`, `evals/bench/world.py`, `evals/conditions/base.py` |
| A task | its file in `tasks/`, then everything it lists under `Read first` |

## Repo map

```
Archive/
├── CLAUDE.md / AGENTS.md / README.md
├── pyproject.toml             deps (numpy; extras: embed = model2vec + onnxruntime/tokenizers/huggingface_hub for EmbeddingGemma, dev = pytest, ruff), ruff + pytest config
├── context/                   RULES, CONTEXT, ARCHITECTURE, API, DATA_MODEL, GLOSSARY, decisions/ (ADRs), research/
├── tasks/                     BOARD.md + T-1XX task files; _v1/ = parked production plan
├── archive/                   the package
│   ├── contracts.py, errors.py   frozen types and protocols
│   ├── casefold.py, tokens.py    Turkish-aware folding, token counting
│   ├── embed/                 GemmaEmbedder (default), HashingEmbedder, Model2VecEmbedder, get_embedder
│   ├── ltm/                   InMemoryLTM (reference), SQLiteLTM (persistent)
│   ├── stm/                   ShortTermMemory
│   ├── limbo/                 Limbo preloader
│   ├── context/               budget (from model window), render, assembler, tools
│   ├── core.py                MemorySystem facade
│   ├── vb5.py                 conversation library `Archive` (ADR-0023): vb3_aio.py is its core, vb41 to vb43 add to it; docs/ in Turkish
│   ├── files/                 file memory of vb5: PDF, Word, OCR, speech, photos, music (extra `files`)
│   ├── models.py, modelhome.py   model catalogue and download command
│   ├── llm/                   optional OpenAI-compatible client + tool loop
│   ├── service/               the hosted MCP service: daemon, MCP over HTTP, connect page, sessions, agent tools (ADR-0018 to ADR-0020), conversations.py = vb5 behind six tools (ADR-0025)
│   └── code/                  code memos: Python indexer (ADR-0018)
├── evals/                     bench/ (TaskWorld), conditions/, public/ (LongMemEval, LoCoMo), run.py, reports/
├── scripts/                   fetch_public.py
├── plugin/                    Claude Code plugin, remote-only thin client (ADR-0020); marketplace in .claude-plugin/
├── deploy/                    easy-deploy for the hosted service (VPS); postgres-setup.sh parked (ADR-0010)
└── tests/                     unit/, contract/ (store contract), integration/, evals/
```

## Commands

No containers (R14). Python 3.11+.

```bash
python3 installer.py                           # BL4z3es/installer (download: README Quick start): env/ + requirements.txt + main.py check
python3 -m venv env && env/bin/pip install -r requirements.txt   # same, without the installer
env/bin/python -m ruff check . && env/bin/python -m ruff format --check .
env/bin/python -m pytest                       # all; -m "not slow" skips model downloads
env/bin/python -m evals.run --suite smoke      # writes evals/reports/<date>-<sha>-smoke.md
env/bin/python scripts/fetch_public.py longmemeval locomo
```

Windows (Unal's laptop, ARM64): `py installer.py` (or `py -m venv env` and `env\Scripts\pip install -r requirements.txt`), then `env\Scripts\python -m ...` with the same arguments.

CI (`.github/workflows/check.yml`): `check` installs `requirements.txt` and runs `main.py`, ruff, pytest and the smoke eval; `minimal` installs only `.[dev]` (optional parts must skip, not fail); `windows-arm64` runs the tests on Unal's platform. A new dependency goes into `pyproject.toml` (an ADR first, R3) and is then installed everywhere through `requirements.txt`.

## How work is organised

- Every change belongs to a task in `tasks/`. Found work outside your task? Add it to `tasks/BOARD.md` under **Proposed** (manager only) or report it.
- A task file lists the files it **owns**. Edit only those. Need something outside? Report it as a blocker with the exact diff you need.
- Contracts (R1) change only through an ADR.
- Branches: never commit to `main`. Workers commit on their own branch and stop (no push, no PR). The manager merges into the integration branch. Only Unal merges into `main`.
- Commit messages: `T-XXX: <imperative summary>`.

## Final report format (every agent, every task)

```
DONE | PARTIAL | BLOCKED: <one sentence>
Files changed: ...
Commands run: <command> -> <real result>
Assumptions: ...
Known gaps: ...
```

## Environment notes

- Unal's dev machine is Windows on ARM64. Dependencies with native code need a win-arm64 wheel (numpy has one; record the check for anything new).
- Memory content is multilingual (Turkish + English). All lexical matching runs on `archive.casefold.fold` output (R10).
- Public benchmark data goes to `evals/data/` (git-ignored). Never commit it.
- The library never downloads a model (ADR-0023): `python -m archive.models download gemma` (or `potion`) first; only `archive serve` fetches its default model itself.
- New vB work branches from `main`, never from `2204a`: snapshots cut from `2204a` conflict in every file.
- Run model2vec evals with `HF_HUB_OFFLINE=1` once the model is cached: each `--jobs` worker loads it, and repeated anonymous Hub requests get throttled until runs stall.
