# BOARD (research PoC phase, ADR-0010)

Single source of truth for task status. Only the manager edits this file. Statuses: `todo`, `in_progress`, `review`, `changes_requested`, `done`, `taken_over`, `blocked`. The v1 production plan (T-000 to T-022) is parked in `tasks/_v1/`.

| Task | Title | Executor | Depends on | Status |
|---|---|---|---|---|
| [T-101](T-101-foundation.md) | Foundation: contracts, reference store, budget, rendering, docs, tooling | manager | - | done |
| [T-102](T-102-sqlite-ltm-model2vec.md) | SQLite long-term store and model2vec embedder | worker -> manager (taken over: worker session never started) | T-101 | done |
| [T-103](T-103-stm-limbo-context.md) | STM, Limbo preloader, context assembler, LTM tools | worker -> manager (taken over: two worker infra failures) | T-101 | done |
| [T-104](T-104-taskworld-baselines-runner.md) | TaskWorld benchmark, baselines, metrics, runner, reports | worker -> manager (taken over: two worker sessions never produced work) | T-101 | done |
| [T-105](T-105-public-benchmarks.md) | LongMemEval and LoCoMo adapters | worker -> manager (taken over: worker stalled 2.5 h without committing) | T-101 | done |
| [T-106](T-106-facade-limbo-conditions.md) | Facade, Limbo eval conditions + ablations, demo, optional LLM client | manager | T-102, T-103, T-104 | done |
| [T-107](T-107-results.md) | Tune on dev, run held-out test, results report | manager | T-105, T-106 | done |
| [T-108](T-108-prior-art.md) | Prior-art note | manager | - | done |
| [T-109](T-109-amb-adapter.md) | AMB (Agent Memory Benchmark) adapter and test run | manager | T-106, T-107 | done |
| [T-110](T-110-recall-latency.md) | Faster recall: indexes and read caches on the preload hot path | manager | T-107 | done |
| [T-111](T-111-multi-evidence-research.md) | Multi-evidence recall without extra models: foundation, synthesis, combination | manager | T-109, T-110 | in_progress |
| [T-112](T-112-research-query.md) | Research: query side (expansion, feedback, decomposition, fusion) | worker | T-111 | in_progress |
| [T-113](T-113-research-graph.md) | Research: graph and structure (PPR, hubs, sessions, windows) | worker | T-111 | in_progress |
| [T-114](T-114-research-packing.md) | Research: selection and packing (rendering cost, diversity, coverage) | worker | T-111 | in_progress |
| [T-115](T-115-amb-held-out-claude.md) | AMB on all held-out LoCoMo and LongMemEval, Claude answers via the Claude Agent SDK | manager | T-109 | in_progress |
| [T-116](T-116-limbo-v3-relations.md) | Limbo v3: relation lines only if room (ADR-0013) | manager | T-114 | in_progress |
| [T-117](T-117-improve-answers.md) | Raise AMB answer accuracy: dev-only diagnosis and fixes | manager | T-116 | in_progress |
| [T-124](T-124-embeddinggemma-default.md) | Embedder comparison; Archive v6 = EmbeddingGemma default, optional two-stage rerank (ADR-0017); held-out AMB runs of v6 (`docs/RESULTS.md` §10) | manager | T-120 | done (code); held-out queue running |
| [T-125](T-125-graph-temporal.md) | Graph and temporal improvements for v7: graph ablation, rule-based date resolution, date and topic nodes (dev only) | manager | T-124 | in_progress |
| [T-126](T-126-plugin-core.md) | Plugin core (ADR-0018): daemon, agent write tools, MCP connector, Python client, code memos | manager | T-106 | review |
| [T-127](T-127-claude-code-plugin.md) | Claude Code plugin: MCP connector, hooks that inject Limbo and log turns, skill, marketplace | manager | T-126 | review |
| [T-128](T-128-agent-adapters.md) | Hermes and OpenClaw adapters over the daemon API | manager | T-126 | review |
| [T-129](T-129-remote-mcp.md) | Remote MCP: the daemon serves MCP over Streamable HTTP, no client install | manager | T-126 | review |
| [T-130](T-130-mcp-service-only.md) | MCP service only (ADR-0019): remove plugins, clients and hooks | manager | T-129 | review |
| [T-138](T-138-dashboard.md) | Archive in Remote Manager: state, size, contents, clients (ADR-0028) | manager | T-136 | review |
| [T-137](T-137-account-plugin.md) | Plugin installable on the claude.ai account; works in chat, phone and cloud (ADR-0027) | manager | T-136 | review |
| [T-131](T-131-remote-plugin.md) | Remote-only Claude Code plugin: connect page, hooks, skills, import (ADR-0020) | manager | T-130 | review |
| [T-132](T-132-oauth.md) | OAuth 2.1 on the MCP endpoint for Claude Desktop and claude.ai (ADR-0021) | manager | T-131 | review |
| [T-133](T-133-chunked-replies.md) | MCP replies with real chunked framing (Norton on the PC broke Content-Length replies) | manager | T-131 | review |
| [T-134](T-134-merge-vb5.md) | vB5 joins main: conversation library, files, schema 2, license (ADR-0023, ADR-0024) | manager | T-126 | review |
| [T-135](T-135-conversations-in-the-service.md) | vB5's conversations and files in the MCP service; plugin 0.3.0 (ADR-0025) | manager | T-134 | review |
| [T-136](T-136-client-tokens.md) | A token, a name and rights for each client; nodes show who wrote them (ADR-0026) | manager | T-135 | review |

## Approvals log

| Date | Item | Decision | By |
|---|---|---|---|
| 2026-11-15 | ADR-0010: research PoC reframe, SQLite + numpy, model2vec, public-benchmark evidence | Accepted | manager, on Unal's instruction |
| 2026-11-15 | Limbo budget derived from the model's context window (`archive/context/budget.py`) | Accepted | Unal |
| 2026-11-15 | Frozen v1 config (`evals/configs/frozen.json`, `dc03913`) before any test run | Accepted | manager |
| 2026-11-15 | ADR-0011: Limbo v2 budget backfill, post-hoc, evaluated on a fresh TaskWorld split | Accepted | manager |
| 2026-11-23 | ADR-0012: AMB as an external harness (own environment, never an Archive dependency) | Accepted | manager, on Unal's instruction |
| 2026-11-30 | ADR-0013: Limbo v3, relation lines only if room, option to force links | Accepted | Unal |
| 2026-12-04 | Archive v4 locked for the held-out AMB runs at 4k/8k/16k/32k; ADR-0015 LongMemEval split | Accepted | Unal |
| 2026-12-08 | ADR-0017: Archive v6, EmbeddingGemma default embedder, two-stage rerank as an opt-in flag | Accepted | Unal |
| 2026-12-08 | Archive v6 (standalone Gemma) locked for the held-out AMB runs at 4k/8k/16k/32k | Accepted | Unal |
| 2026-12-12 | Held-out queue order: LoCoMo and LongMemEval 32k ahead of the Qdrant and BM25 baselines | Accepted | Unal |
| 2026-12-12 | Next work: graph and temporal improvements (T-125), tuned on dev only, frozen as v7 before any held-out run | Accepted | Unal |
| 2026-12-14 | Branch `2204a` cut from `main` at `a8decbe`: the TÜBİTAK 2204-A line (benchmarks and retention only; new features go to `main`); rule in CLAUDE.md; GitHub branch protection to be set by Unal | Accepted | Unal |
| 2026-12-14 | ADR-0018: plugin core (daemon, agent write tools, official `mcp` package as extra `mcp`, code memos, Claude Code plugin); steps 1 and 2 now, Hermes/OpenClaw later; never touch branch `2204a` | Accepted | Unal |
| 2026-12-23 | ADR-0023: vB5 (not vB4.3) joins `main`, PolyForm Noncommercial license, push to `main`; ADR-0024: permanent delete in the library only | Accepted | Unal |
| 2026-12-23 | ADR-0025: vB5's features in the MCP service, a second memory file, no delete tool | Accepted | Unal |
| 2026-11-23 | T-110 speed change gated by `evals.latency` on all three dev sets: 17 of 54,272 load rows differ by float rounding (one TaskWorld load point), no recall or full-support change; see T-110 | Accepted | manager |

## Proposed

| Proposed by | Description | Decision |
|---|---|---|
| manager | End-to-end QA accuracy with an LLM judge on LongMemEval once an API endpoint is available | Superseded by T-109 (AMB); first run on LoCoMo conv-41 |
| manager | AMB run with the leaderboard models (Gemini 3.1 Pro answers, 2.5 Flash-Lite judges) via OpenRouter, all held-out LoCoMo conversations (3-10) and LongMemEval test | Needs OpenRouter credit (account returned 402 on 2026-11-23); est. ~$10 per 150 LoCoMo questions; held-out runs with Claude models taken as T-115 on Unal's instruction (2026-11-25) |
| manager | Index episodes for `InMemoryLTM.episode_search` like `text_search` (still re-tokenises per call; off the preload path) | Proposed |
| manager | LLM-extracted graphs for the public benchmarks (current graphs are heuristic) | Needs an endpoint; would test whether graph methods gain more |
| manager | Smaller `seed_tokens` (< 250) and dropping embedding expansion (adds nothing measurable) | Next tuning round, dev only, then a new fresh TaskWorld split |
| manager | Run the v7 candidate's answer-side changes (date-ordered slot, resolved dates) on a small dev API sample before freezing | T-125 |
| manager | Gate vB5's ranking recipe (Okapi BM25, speaker prior) for the graph's Limbo config (T-134 known gaps) | Proposed |
| manager | Deploy health check: wait for `ready`, fail on `error` | Proposed |
| manager | Tests: the vB3 unit tests leave a stub `memory_bench` in `sys.modules`; six AMB tests then fail instead of skipping when unit tests run first (not in CI's order) | Proposed |
| manager | Close the obsolete v1 PRs BL4z3es/Archive#1, #2, #3 (Postgres design) | Unal's call |
| manager | Eval: do code nodes (T-126 indexer) crowd Limbo on non-code tasks? TaskWorld dev with an indexed repo added to the graph | Done 2026-12-14: -1.1 full support at 4k, none at 8k/32k (`evals/reports/2026-12-14-b371e8c-code-crowding.md`) |
