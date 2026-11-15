# RESULTS (T-107)

Every number below is copied from a generated report in `evals/reports/` (R9). Cells are mean [95% bootstrap CI over tasks/questions]. "Paired Δ" is Limbo minus the baseline, with a paired bootstrap over the same tasks; a claim of "better" is made only where the CI excludes 0.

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
| LongMemEval-S (public) | test (questions 95 to 470 after excluding 30 abstention questions) | 376 questions | `2026-11-15-ce72ed1-longmemeval-test-model2vec.md` |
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
| 32k | 1.000 [1.000, 1.000] | recency 0.894 / ppr 0.887 | +0.106 vs recency, +0.113 vs ppr | +0.311 vs recency |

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

## 4. Where Limbo v1 fails, and why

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
