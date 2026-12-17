# RESULTS (T-107)

Every number below is copied from a generated report in `evals/reports/` (R9). Cells are mean [95% bootstrap CI over tasks/questions]. "Paired Δ" is Limbo minus the baseline, with a paired bootstrap over the same tasks; a claim of "better" is made only where the CI excludes 0.

## 0. Bottom line

| Regime | What the evidence supports |
|---|---|
| **Tight budget (4k to 8k window)** | Limbo puts more of the needed evidence in the context than every baseline on LoCoMo (4k: +0.039 recall over hybrid search, CI [+0.020, +0.060]; 8k: +0.032) and on LongMemEval at 8k (+0.042); at LongMemEval 4k the edge over hybrid search is not significant (+0.022 [-0.006, +0.048]). On our TaskWorld benchmark the margin is large at 4k to 8k (+0.09 to +0.30 over each baseline; fresh unseen seeds confirm it), but that benchmark is ours. |
| **Task switching** | Clearing Limbo on task change is the single largest effect: without it, LoCoMo recall at 4k falls from 0.609 to 0.115. |
| **Large budget (32k+ window)** | v1 lost (-0.10 vs hybrid search on LongMemEval). The post-hoc v2 (ADR-0011) closes the gap to **parity**, not a win: against baselines allowed to fill their budget, v2 ties hybrid search (LongMemEval 32k: -0.005 [-0.020, +0.011]; LoCoMo 32k: +0.002 [-0.011, +0.015]; 128k: all strong methods about 1.000). |
| **Answer accuracy (first end-to-end test, section 8)** | On AMB, one held-out LoCoMo conversation (152 questions), same answer and judge model: Limbo 0.796 vs AMB's bm25 0.625, paired +0.171 [+0.079, +0.250] at a similar context size (~5k tokens). Weak spot: multi-evidence "single-hop" questions, 14 of 31. Not yet run with the leaderboard's models. |
| **Not shown** | Answer accuracy with the AMB leaderboard models or beyond one conversation; behaviour with LLM-extracted graphs; anything beyond one embedder. |

So the defensible claim is narrow and real: **when the context window is small relative to what the agent has stored, task-scoped preloading with graph activation and clearing retrieves more of what the task needs than standard retrieval.** It is not a general-purpose retrieval improvement at large windows.

## 1. What was run

| Item | Value |
|---|---|
| System | Limbo v1 with the config frozen after dev tuning (`evals/configs/frozen.json`, `expand_decay=0.1`, committed `dc03913` before any test run) |
| Embedder | model2vec `minishlab/potion-multilingual-128M` (256-dim, static, CPU) |
| Token budget | `compute_budget(profile_for_window(W), STM tokens).limbo_tokens`, identical for every condition |
| Windows W | 4,096 / 8,192 / 32,768 / 131,072 |
| Metric | Evidence recall: share of gold nodes/turns that land in the memory slot; full support: all gold present |
| Baselines | `recency` (chat-history window), `bm25`, `vector_rag`, `hybrid_rrf`, `graph_bfs`, `ppr` (HippoRAG-style), plus `no_memory` floor and `oracle` ceiling |

| Benchmark | Split | Size | Report |
|---|---|---|---|
| LongMemEval-S (public) | test, **old split** (questions 95 to 470 after excluding 30 abstention questions; superseded by the stratified split of ADR-0015) | 376 questions | `2026-11-15-ce72ed1-longmemeval-test-model2vec.md` |
| LoCoMo (public) | test (conversations 3 to 10) | 8 conversations, 1,301 scored questions | `2026-11-15-b8bfa25-locomo-test-model2vec.md` |
| TaskWorld (ours, synthetic) | test seeds 100 to 109 | 10 worlds, 300 tasks | `2026-11-15-3d2e19d-test-model2vec.md` |

## 2. Headline: recall at a fixed budget (Limbo v1 vs the best baseline)

### LongMemEval-S, test

| Window | Limbo | Best baseline | Paired Δ recall vs hybrid_rrf | Verdict |
|---|---|---|---|---|
| 4k | 0.619 [0.574, 0.660] | hybrid_rrf 0.597 [0.552, 0.641] | +0.022 [-0.006, +0.048] | no significant difference |
| 8k | 0.804 [0.767, 0.839] | hybrid_rrf 0.762 [0.724, 0.796] | +0.042 [+0.011, +0.075] | **Limbo better** |
| 32k | 0.867 [0.835, 0.897] | hybrid_rrf 0.968 [0.951, 0.982] | -0.100 [-0.131, -0.071] | **Limbo worse** |
| 128k | 0.867 [0.835, 0.897] | hybrid_rrf 0.968 [0.952, 0.982] | -0.101 [-0.132, -0.072] | **Limbo worse** |

At 4k Limbo is significantly better than `vector_rag` (+0.026 [+0.003, +0.048]), `ppr`, `bm25`, `graph_bfs` and `recency`, but not than `hybrid_rrf`.

### LoCoMo, test

| Window | Limbo | Best baseline | Paired Δ recall vs hybrid_rrf | Verdict |
|---|---|---|---|---|
| 4k | 0.609 [0.583, 0.635] | hybrid_rrf 0.570 [0.542, 0.596] | +0.039 [+0.020, +0.060] | **Limbo better** (and better than every baseline) |
| 8k | 0.748 [0.726, 0.770] | hybrid_rrf 0.716 [0.694, 0.740] | +0.032 [+0.013, +0.051] | **Limbo better** |
| 32k | 0.850 [0.832, 0.866] | hybrid_rrf 0.865 [0.849, 0.882] | -0.015 [-0.035, +0.005] | no significant difference |
| 128k | 0.850 [0.832, 0.866] | recency 1.000 [1.000, 1.000] | - | **Limbo worse**: the whole conversation fits, so keeping all history wins |

### TaskWorld, test (designed by us: a mechanism probe, not the headline)

| Window | Limbo | Best baseline | Paired Δ recall vs graph_bfs | Δ full support vs graph_bfs |
|---|---|---|---|---|
| 4k | 0.918 [0.908, 0.928] | graph_bfs 0.823 [0.818, 0.828] | +0.094 [+0.087, +0.103] | +0.189 [+0.170, +0.210] |
| 8k | 0.998 [0.996, 0.999] | graph_bfs 0.826 [0.821, 0.832] | +0.171 [+0.166, +0.176] | +0.403 [+0.393, +0.412] |
| 32k | 1.000 [1.000, 1.000] | recency 0.894 / ppr 0.887 (pool 200) | +0.106 vs recency, +0.113 vs ppr | +0.311 vs recency |

At 32k+ these baselines are capped at 200 candidates; with the cap lifted (`2026-11-15-c08dba8-test-model2vec-uncapped.md`) ppr reaches 0.967 at 32k and 1.000 at 128k, graph_bfs 0.998 at 128k. The large-window TaskWorld gaps above are mostly the cap (section 6.3).

## 3. What each part of Limbo contributes (ablations, test)

Recall at 4k / 8k; each ablation switches off one component on top of the frozen config.

| Condition | LongMemEval | LoCoMo | TaskWorld |
|---|---|---|---|
| limbo (full) | 0.619 / 0.804 | 0.609 / 0.748 | 0.918 / 0.998 |
| no graph (spreading activation off) | 0.588 / 0.615 | 0.518 / 0.524 | 0.851 / 0.868 |
| no clear (Limbo kept across tasks) | n/a (1 task per world) | **0.115 / 0.249** | 0.622 / 0.780 |
| no refocus (steps do not repack) | n/a (no steps) | n/a (no steps) | 0.870 / 0.970 |
| no text seeds | 0.612 / 0.759 | 0.560 / 0.708 | 0.897 / 0.977 |
| no embedding expansion | 0.623 / 0.806 | 0.625 / 0.753 | 0.925 / 0.998 |

Findings:

1. **Clearing on task change is the largest effect.** Without it, recall on LoCoMo falls from 0.609 to 0.115 at 4k: stale material from earlier questions crowds out the current one.
2. **The graph matters most at 8k.** Without spreading activation Limbo stops filling its budget (it uses about 2,200 of 4,700 tokens on LoCoMo at 8k) and recall falls by 0.19 to 0.22.
3. **Embedding expansion adds nothing measurable.** With the frozen `expand_decay=0.1` the no-expansion ablation is equal or slightly higher everywhere. It should be removed or redesigned, not claimed.
4. **Refocus helps on step-structured tasks** (TaskWorld 4k full support 0.777 vs 0.644 without it).

## 4. Where Limbo v1 fails, and why (v2 in section 6 addresses the first two)

| Failure | Evidence | Cause |
|---|---|---|
| Large windows (32k+) on LongMemEval: -0.10 recall vs hybrid search | Section 2; at 128k Limbo uses only 26k of its budget | The candidate pool is fixed: 8 kNN seeds per query plus their 2-hop graph neighbourhood. Moderately similar evidence that is neither a top seed nor near one never becomes a candidate. The budget grows with the window; the pool does not. |
| Whole history fits (LoCoMo 128k) | recency 1.000 vs Limbo 0.850 | Same cause; and when everything fits, selection has nothing to add. |
| Tight budget, TaskWorld semantic skills | `semantic` recall 0.558 at 4k vs graph_bfs 1.000 | The skill sits one hop from the project; under a tight budget higher-scoring neighbours win the space. |

## 5. Threats to validity

- TaskWorld is ours. Its structure (facts two edges away, skills shared across projects) is the kind Limbo was built for.
- Scores are retrieval-level. A gold turn in context is necessary, not sufficient, for a correct answer; no LLM answer accuracy was measured.
- Public graphs are heuristic (turn adjacency, session membership, capitalised-token co-mention). An LLM-extracted graph could change the ranking of graph methods.
- Token counts are estimated (3.5 characters per token), the same way for every condition.
- One embedder. A stronger embedder would raise `vector_rag` and `hybrid_rrf` as well as Limbo.
- LoCoMo license is UNVERIFIED (see `evals/data/SOURCES.md`).

## 6. v2 (post-hoc, ADR-0011)

v2 adds budget-scaled seeding (`seed_tokens=250`) and budget backfill (`backfill_k=200`) on top of the frozen v1 config. It was designed **after** the v1 test results above and tuned on dev only (`evals/configs/frozen.json`, `limbo_v2_selection`, committed `b4d60a9` before any v2 test run).

### 6.1 Clean test: fresh TaskWorld seeds 200 to 209 (never generated before v2 was frozen)

| Window | v1 | v2 | best baseline | Paired Δ v2 vs v1 |
|---|---|---|---|---|
| 4k | 0.927 [0.917, 0.937] | 0.927 [0.917, 0.937] | graph_bfs 0.822 | +0.000 |
| 8k | 0.998 [0.996, 1.000] | 0.990 [0.987, 0.994] | graph_bfs 0.825 | -0.008 [-0.011, -0.005] |
| 32k | 1.000 | 1.000 | recency 0.897 / ppr 0.896 | +0.000 |

On this clean split v2 costs a little at 8k and changes nothing elsewhere; both versions beat every baseline (v2 vs graph_bfs at 4k: +0.105 [+0.097, +0.114] recall, +0.214 [+0.193, +0.236] full support). Report: `2026-11-15-1fd8fd1-test-model2vec-fresh-v2.md` (the sha in a report name is the commit at the end of the run; the code is that of `b4d60a9`).

### 6.2 Public test splits (post-hoc: these splits motivated v2)

| Benchmark, window | v1 | v2 | hybrid_rrf (pool 200) | hybrid_rrf (uncapped) | v2 vs uncapped hybrid |
|---|---|---|---|---|---|
| LongMemEval 4k | 0.619 | 0.619 | 0.597 | (same ranking prefix) | +0.022 [-0.006, +0.048] |
| LongMemEval 8k | 0.804 | 0.792 | 0.762 | (same ranking prefix) | +0.030 [+0.006, +0.054] |
| LongMemEval 32k | 0.867 | 0.968 | 0.968 | 0.972 | -0.005 [-0.020, +0.011] |
| LongMemEval 128k | 0.867 | 1.000 | 0.968 | 1.000 | +0.000 |
| LoCoMo 4k | 0.609 | 0.609 | 0.570 | (same ranking prefix) | +0.039 [+0.020, +0.060] |
| LoCoMo 8k | 0.748 | 0.737 | 0.716 | (same ranking prefix) | +0.021 [+0.002, +0.039] |
| LoCoMo 32k | 0.850 | 0.909 | 0.865 | 0.907 | +0.002 [-0.011, +0.015] |
| LoCoMo 128k | 0.850 | 1.000 | 0.865 | 1.000 | -0.000 |

**A flaw in my own first comparison, corrected here:** the ranked baselines were capped at 200 candidates, so at 32k+ they could not fill their budget (LoCoMo 32k: 15.8k of about 20k tokens). Against that cap v2 looked better at large windows; with the cap lifted (`pool=5000`, reports `*-uncapped.md`) the advantage disappears. The default cap stays 200 for every other table; at 4k and 8k the cap is never reached, so those comparisons are unaffected.

### 6.3 TaskWorld with uncapped baselines

| Split, window | Limbo v2 | best uncapped baseline | Paired Δ recall |
|---|---|---|---|
| test seeds 100 to 109, 32k | 1.000 | ppr 0.967 [0.958, 0.975] | (system column: see report) |
| fresh seeds 200 to 209, 32k | 1.000 | ppr 0.971 [0.963, 0.978] | +0.029 [+0.022, +0.037] |
| fresh seeds 200 to 209, 128k | 1.000 | ppr 1.000 | +0.000 |

Reports: `2026-11-15-c08dba8-test-model2vec-uncapped.md`, `2026-11-15-ddd3ed9-test-model2vec-fresh-uncapped.md`.

## 7. Reproduce every number

```bash
python3 -m venv env && env/bin/pip install -e ".[dev,embed]"
env/bin/python scripts/fetch_public.py longmemeval locomo     # ~280 MB into evals/data/
env/bin/python -c "from archive.embed import get_embedder; get_embedder('model2vec')"  # cache the model once
export HF_HUB_OFFLINE=1   # then load it from the cache: every --jobs worker loads it, and the Hub throttles anonymous clients
env/bin/python -m evals.run --suite longmemeval --split test --embedder model2vec --jobs 4
env/bin/python -m evals.run --suite locomo --split test --embedder model2vec --jobs 4
env/bin/python -m evals.run --suite test --embedder model2vec --jobs 4
```

Runtimes on a 4-core VM: LongMemEval test 4.7 min, LoCoMo test 4.2 min, TaskWorld test 17 min. Seeds, splits and the frozen config are fixed, so the same commit gives the same numbers (latency columns aside). The CSV next to each report holds every load row for re-analysis.

AMB (section 8): setup, run and report commands in `evals/amb/README.md`. Latency (section 9): `python -m evals.latency` over before/after eval CSVs.

## 8. End-to-end: AMB test run (T-109, ADR-0012)

[AMB](https://agentmemorybenchmark.ai) runs ingest, retrieve, answer, judge. Archive ran as provider `archive` (`evals/amb/`) on LoCoMo `conv-41` (held out: Archive's LoCoMo dev split is conversations 1-2), window 8192, frozen v1 config, model2vec, SQLite, Limbo's slot passed verbatim. Report: `evals/reports/2026-11-23-68376bb-amb-locomo-conv41.md`.

| Run | Answer / judge model | Accuracy [95% CI] | Median context tokens |
|---|---|---|---|
| Archive (Limbo) | nemotron-3-ultra / same | **0.796** [0.730, 0.855] | 5,380 |
| AMB bm25 | nemotron-3-ultra / same | 0.625 [0.546, 0.704] | 5,008 |
| hybrid-search (leaderboard file) | gemini-3.1-pro / gemini-2.5-flash-lite | 0.803 [0.737, 0.862] | 22,346 |
| hindsight (leaderboard file) | gemini-3.1-pro / gemini-2.5-flash-lite | 0.947 [0.908, 0.980] | 38,092 |

| Finding | Evidence |
|---|---|
| Limbo beats AMB's bm25 at a similar context size | paired +0.171 [+0.079, +0.250], same 152 questions, same models |
| The leaderboard rows are **not** comparable | different answer and judge models; OpenRouter, the only Gemini route available, had no credit (HTTP 402) |
| Limbo's weak spot is multi-evidence questions | AMB "single-hop" (LoCoMo category 1, mean 2.5 evidence turns): 14/31 = 0.452 vs 0.871 for hybrid search at 4x the context; every other category 115/121 |
| The judge accepts some abstentions | answers declining to answer: Archive 20 (8 judged correct), bm25 38 (11) |

Limits: one conversation (n = 152), one model judging its own answers, not a leaderboard submission.

## 9. Recall latency (T-110)

The preload hot path was profiled and rebuilt (search indexes and read caches; `tasks/T-110-recall-latency.md`). Limbo preload on an idle 4-core VM, model2vec, LongMemEval dev: per-question haystacks 3.1x to 5.8x faster; one merged 22,748-node store 4.4x to 9.3x faster (SQLite v1: 436 to 62 ms). Loaded ids and rendered text were hash-identical in those runs. The full dev gate (`evals/reports/2026-11-23-68376bb-latency-dev-model2vec.md`) found 17 of 54,272 load rows differing by float32 rounding at one TaskWorld load point, with no recall or full-support change; T-110 records the cause and proof.

## 10. Archive v6 on held-out AMB (T-124)

Archive v6 (EmbeddingGemma, ADR-0017; locked 2026-12-08) as AMB provider `archive`. Held-out data only: LoCoMo conversations 3-10 (1,307 questions), LongMemEval test split (399 questions, ADR-0015). Answer model Kimi K3.1 Pro, judge Mistral Large 4 (NVIDIA NIM, low reasoning effort); the baselines run with the same models on the same questions. Outputs: `/home/user/amb-runs/outputs` (not committed: they contain benchmark text).

| Run | Window | LoCoMo (1,307) | LongMemEval (399) | Median context tokens (LoCoMo / LME) |
|---|---|---|---|---|
| **Archive v6** | 16k | **0.913** (1,193) | **0.950** (379) | 10,328 / 8,803 |
| Archive v6 | 32k | 0.914 (1,195) | 0.945 (377) | 19,856 / 16,866 |
| Archive v3 | 8k | 0.843 (1,102) | - | 4,999 |
| Qdrant hybrid (AMB, dense + sparse) | 8k | 0.707 | - | 4,366 |
| AMB bm25 | 8k | 0.657 (858) | 0.629 | 4,989 / 5,071 |
| Archive v6 | 8k | 0.897 (1,173) | 0.895 (357) | 4,501 / 3,851 |
| Archive v6 | 4k | 0.873 (1,141) | 0.840 (335) | 1,606 / 1,396 |

Doubling the window from 16k to 32k changes nothing (LoCoMo 20 fixed / 18 broken, LongMemEval 5 / 7): accuracy plateaus at about 9-10k tokens of context. Baselines ran at 8k; the equal-window comparison is v6 at 8k (running).

By category, held-out, same models:

| LoCoMo category | Qdrant 8k | bm25 8k | Archive v6 16k |
|---|---|---|---|
| open-domain (727) | 0.883 | 0.849 | 0.964 |
| temporal (258) | 0.252 | 0.213 | 0.853 |
| "single-hop" = multi-evidence (239) | 0.707 | 0.590 | 0.912 |
| "multi-hop" = inference (83) | 0.578 | 0.542 | 0.651 |

| LongMemEval type | bm25 8k | Archive v6 16k |
|---|---|---|
| multi-session (106) | 0.481 | 0.915 |
| temporal-reasoning (106) | 0.406 | 0.915 |
| knowledge-update (62) | 0.790 | 0.968 |
| single-session user / assistant / preference | 0.946 / 0.889 / 0.625 | 1.000 / 1.000 / 1.000 |

The temporal gap to the baselines is partly a property of what each system shows the model: Archive's blocks carry the date each turn was said; AMB's chunk baselines pass raw text without session dates. Report it as such.

Paired on the same LoCoMo questions: v6 16k vs bm25 8k, 361 only-v6 correct vs 26 only-bm25; v6 16k vs Qdrant 8k, 291 vs 22; v6 vs v3, 115 fixed vs 24 broken.

**Reference only (different models).** Hindsight's published AMB answer files (Gemini 3.1 Pro answers, Gemini 2.5 Flash-Lite judges), restricted to the same questions: LoCoMo 0.918 at 37.5k mean context tokens, LongMemEval 0.942 at 43.6k. Archive v6 reaches comparable accuracy at about a quarter of the context. The models differ, so this is not a ranking; a same-model run needs Gemini access (Proposed, OpenRouter).

| Category (same questions) | Archive v6 16k | Hindsight |
|---|---|---|
| LoCoMo open-domain (727) | 0.964 | 0.957 |
| LoCoMo "single-hop" (239) | 0.912 | 0.866 |
| LoCoMo temporal (258) | 0.853 | 0.922 |
| LoCoMo "multi-hop" (83) | 0.651 | 0.711 |
| LongMemEval multi-session (106) | 0.915 | 0.896 |
| LongMemEval temporal-reasoning (106) | 0.915 | 0.972 |
| LongMemEval knowledge-update (62) | 0.968 | 0.968 |
| LongMemEval single-session (user 56, assistant 45, preference 24) | 1.000 / 1.000 / 1.000 | 0.982 / 1.000 / 0.750 |

Category names are AMB's. AMB maps LoCoMo's integer categories so that "single-hop" (cat 1) holds the multi-evidence questions and "multi-hop" (cat 3) holds commonsense inference ("Would John be considered a patriotic person?"); read the rows by content, not by name. Temporal reasoning is the clear gap; T-125 works on it on dev only.

Dev check before the held-out runs: LongMemEval dev at 16k, v6 0.921 vs v5 0.911 (same models).

## 11. Judge change, Archive v7 and the answer-model study (ADR-0018, in progress)

NVIDIA retired the judge, Mistral Large 4, on 2026-12-15 (HTTP 410). From then on the judge is Nemotron 3 Ultra
(low effort); every stored answer is being re-graded with it and both judges are reported (ADR-0018). The
answer model is unchanged (Kimi K3.1 Pro). Numbers in sections 8 to 10 are Mistral's and stay as reported.

**Judge agreement.** Archive v6 at 8k on held-out LoCoMo, all 1,307 answers: Mistral 0.897, Nemotron 0.890,
agreement 0.972. Nemotron is stricter only on long or partial answers (multi-evidence 0.833 -> 0.795,
inference 0.663 -> 0.627); single fact and temporal are unchanged. Comparisons hold under either judge;
absolute numbers move by about one point.

**Every stored held-out run under both judges** (re-grade complete 2026-12-16; same answers, same questions):

| Run | Window | LoCoMo Mistral / Nemotron (agreement) | LongMemEval Mistral / Nemotron (agreement) |
|---|---|---|---|
| Archive v6 | 4k | 0.873 / 0.849 (0.962) | 0.840 / 0.815 (0.970) |
| Archive v6 | 8k | 0.897 / 0.890 (0.972) | 0.895 / 0.882 (0.982) |
| Archive v6 | 16k | 0.913 / 0.897 (0.974) | 0.950 / 0.922 (0.972) |
| Archive v6 | 32k | 0.914 / 0.903 (0.975) | 0.945 / 0.920 (0.975) |
| Archive v3 | 8k | 0.843 / 0.822 (0.968) | - |
| Qdrant hybrid | 8k | 0.707 / 0.681 (0.960) | - |
| BM25 | 8k | 0.656 / 0.635 (0.965) | 0.629 / 0.614 (0.980) |

Nemotron is 0.7 to 2.8 points stricter on every run; the ranking and every gap between systems hold under
either judge. Runs after 2026-12-15 (Archive v7) have Nemotron verdicts only.

**Archive v7** (frozen in ADR-0018: value-per-token packing, relative dates resolved, slot in time order),
held-out LongMemEval at 8k, 399 questions: **0.915** (365) vs v6 0.895 (357), 20 fixed / 12 broken, median
context 3,989 vs 3,851 tokens. Multi-session 0.745 -> 0.802, temporal 0.877 -> 0.925, preference 1.000 ->
0.833. v7 is graded by Nemotron and v6 by Mistral here, so the comparison is conservative (Nemotron is the
stricter judge); the four lost preference answers are near-identical to v6's and were marked wrong for adding
details, which Mistral accepted. At 4k, held-out LongMemEval: **0.860** (343) vs v6 0.840 (335), 26 fixed / 18
broken, median context 1,440 vs 1,396 tokens; multi-session 0.613 -> 0.717, knowledge update 0.935 -> 0.968,
temporal 0.830 -> 0.840, preference 0.958 -> 0.708 (the same judge pattern as at 8k).

With v6's LongMemEval 8k answers re-graded by Nemotron (0.882; agreement with Mistral 0.983), the
same-judge comparison at 8k is **v7 0.915 vs v6 0.882**, 21 fixed / 8 broken (sign test p = 0.024):
multi-session 0.745 -> 0.802, temporal 0.877 -> 0.925, knowledge update 0.968 -> 0.984, preference 0.833 ->
0.833. The apparent preference drop above was the judge change, not v7. At 4k, same judge: **v7 0.860 vs
v6 0.815** (v6 re-graded 0.815 vs Mistral 0.840), 30 fixed / 12 broken (p = 0.008): multi-session 0.585 ->
0.717, knowledge update 0.919 -> 0.968, temporal 0.811 -> 0.840, preference 0.792 -> 0.708. At 16k, same judge: v7 0.937 vs
v6 0.922 (v6 re-graded; Mistral had 0.950), 15 fixed / 9 broken (p = 0.31, not significant): temporal 0.896
-> 0.953, knowledge update 0.952 -> 0.984, multi-session 0.887 -> 0.868; median context 9,131 vs 8,803 tokens.
v7's gain shrinks as the window grows (+4.5 at 4k, +3.3 at 8k, +1.5 at 16k), as expected from value-per-token
packing, which matters most when the budget is tight. At 32k, same judge: v7 0.917 vs v6 0.920, 10 fixed / 11
broken (p = 1.0): no difference once the window holds nearly the whole relevant history. LongMemEval summary
(v7 minus v6, Nemotron): +4.5 at 4k (p = 0.008), +3.3 at 8k (p = 0.024), +1.5 at 16k (n.s.), -0.3 at 32k (n.s.).

On held-out LoCoMo at 8k, with both versions graded by Nemotron, v7 does **not** improve on v6: 0.887 (1,159)
vs 0.890 (1,163), 30 fixed / 34 broken (sign test p = 0.71), median context 4,532 vs 4,501 tokens. By category:
single fact 0.955 vs 0.957, temporal 0.872 vs 0.872, multi-evidence 0.799 vs 0.795, inference 0.590 vs 0.627.
The date resolution and time ordering that were meant to close the temporal gap leave LoCoMo temporal
unchanged. v7's gains are on LongMemEval (multi-session); report v7 as a LongMemEval improvement, not a
general one. At LoCoMo 4k, same judge: v7 0.850 (1,111) vs v6 0.849 (1,109), 29 fixed / 27 broken (p = 0.89):
multi-evidence 0.649 -> 0.674, temporal 0.837 -> 0.849, single fact 0.948 -> 0.941, inference 0.590 -> 0.566.
Value-per-token packing, which lifts LongMemEval at 4k, does not move LoCoMo even at the tightest budget:
LoCoMo turns are short and similar in length, so ranking by value per token picks almost the same set as
ranking by value. LoCoMo 16k and 32k are running.

**Answer-model study** (`context/research/answer-model-study.md`). The same stored Archive v6 contexts,
answered by Kimi K3.1 Pro (about 2.8T parameters) and by Qwen 4 35B-A3B (about 3B active), both graded by
Nemotron, on a 10% stratified sample at all four windows (688 paired answers): Kimi 0.882, Qwen 0.895
(p = 0.20). Qwen is ahead at 4k (LoCoMo 0.878 vs 0.840, LongMemEval 0.829 vs 0.756) and level from 8k up.
Effort was not matched (Kimi at low reasoning effort, Qwen at its default with reasoning on), so this shows
that a small reasoning model reads Archive's context as well as a very large model at low effort, not that
size does not matter. With the small model answering, Archive kept its lead over the baselines on the same
questions (LoCoMo 8k: Archive 0.917, Qdrant 0.733, BM25 0.667; 2026-12-15 check).

