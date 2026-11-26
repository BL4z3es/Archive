# T-113: graph and structure for multi-evidence retrieval

## Status and scope

**LoCoMo dev is complete. TaskWorld dev and LongMemEval dev are pending, run by manager.** All conclusions below are LoCoMo-only; there is no evidence yet that any method improves recall across suites. No test split or AMB data was used.

The completed run contains 11,088 load rows: two LoCoMo dev conversations, 231 questions (54 multi-evidence), windows 4096 and 8192, model2vec, in-memory store. It includes `limbo`, `limbo_v2`, the existing `ppr` baseline and 21 research parameterisations. The generated scorecard with 95% paired bootstrap CIs is [2026-11-25-b50cf75-research-graph.md](../../evals/reports/2026-11-25-b50cf75-research-graph.md); its raw run CSV is beside it.

A partial TaskWorld file is archived for continuation: seed 0 only, window 4096 only, 2,448 rows. It is **not used to select a winner**. Its cached and uncached metric rows match exactly, including all recall and full-support values.

## Shared implementation

Every research condition computes the native Limbo candidates, ranks one structural signal, fuses rankings by reciprocal rank (k=60), then uses the shared renderer and first-fit packer. Additional structure is built in setup from store reads only. Public-chat session and concept nodes act as hubs; the structural rankers return text-bearing memory, fact and skill nodes. No store writes, LLM, network call or extra model are used. Ties use node id.

`r_graph_control` is the hybrid-ranking control, not a no-op. Structural rankings therefore need comparison with both Limbo and this control. The heuristic graph is a material limitation: `next`, session and sparse entity links are not an LLM-extracted knowledge graph. A method that needs typed relations, reliable coreference or fine-grained entities has less information here than in its cited source.

The cache added in commit `9f4e645` shares immutable world structures and identical Limbo/query computations. It does not change the ranking equations. On TaskWorld seed 0 at window 4096, all 2,448 cached rows match the uncached rows except wall time.

### Metric notation

`multi` is the sum over the two windows of multi-evidence recall + full support (maximum 4). `all` is the corresponding all-task sum. `ms` is mean load wall time over the two windows in the archived run, not a controlled latency benchmark. Scores are computed by `evals.multi_evidence`, not estimated from rounded table entries.

| Condition | multi | all | ms | LoCoMo-only verdict |
|---|---:|---:|---:|---|
| limbo | 1.726 | 2.888 | 20.6 | baseline |
| limbo_v2 | 1.731 | 2.898 | 31.6 | baseline |
| ppr baseline | 1.547 | 2.647 | 15.7 | below Limbo |
| r_graph_control | 1.697 | 2.847 | 39.2 | no consistent gain |
| r_graph_ppr | 1.451 | 2.815 | 44.3 | drop |
| r_graph_ppr_a025 | 1.479 | 2.813 | 44.6 | drop |
| r_graph_hubs | 1.659 | 2.890 | 42.5 | no multi gain |
| r_graph_hubs_df4 | 1.676 | 2.894 | 42.5 | no multi gain |
| r_graph_kmeans | 1.600 | 2.798 | 39.9 | drop |
| r_graph_kmeans_k32 | 1.623 | 2.812 | 37.5 | drop |
| r_graph_session_max | 1.707 | 2.901 | 40.2 | secondary candidate |
| r_graph_session_top3 | 1.703 | 2.892 | 39.7 | no multi gain |
| r_graph_window | 1.679 | 2.869 | 36.5 | drop radius 1 |
| r_graph_window_r2 | **1.736** | **2.908** | 42.1 | only candidate for combined test |
| r_graph_knn_diff | 1.489 | 2.608 | 36.2 | drop |
| r_graph_knn_diff_k4 | 1.490 | 2.651 | 34.3 | drop |
| r_graph_act_none | 1.657 | 2.838 | 39.7 | no multi gain |
| r_graph_act_sqrt | 1.657 | 2.829 | 38.6 | no multi gain |
| r_graph_act_degree | 1.657 | 2.829 | 34.2 | no multi gain |
| r_graph_act_idf | 1.657 | 2.829 | 35.6 | no multi gain |
| r_graph_act_h1 | 1.657 | 2.829 | 37.9 | no multi gain |
| r_graph_act_h3 | 1.657 | 2.829 | 36.9 | no multi gain |
| r_graph_entity | 1.637 | 2.824 | 38.5 | drop |
| r_graph_entity_b05 | 1.637 | 2.824 | 45.0 | drop |

**Bottom line: no method raises multi-evidence recall at both windows. `r_graph_window_r2` has the highest summed score, but its gain is full support at 8192, not recall, and the other suites are still pending. There is presently no demonstrated across-suite win.**

## Method findings

### Personalized PageRank: `r_graph_ppr`, `r_graph_ppr_a025`

Idea and source: Gutiérrez, Shu, Gu, Yasunaga and Su (2024), [HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models](https://arxiv.org/abs/2405.14831), uses PPR over an LLM-built KG. Here the top eight native Limbo candidates seed 20 iterations of weighted PPR over the existing undirected edge view. Restart alpha is 0.5 or 0.25; eight seeds and pool 60. Unlike HippoRAG, edges are sparse heuristic links, not extracted subject-relation-object triples.

Results: alpha 0.5 has multi score 1.451 and all score 2.815; alpha 0.25 has 1.479 and 2.813. At 8192 both have recall 0.519 and full support 0.315 versus Limbo's 0.631 and 0.426. Their paired multi-recall delta is -0.112 with 95% CI [-0.177, -0.044], and full-support delta is -0.111 [-0.204, -0.019]. At 4096 their all-task recall is slightly above Limbo (0.690/0.688 versus 0.685), but this does not compensate. The original `ppr` baseline scores 1.547 multi and 2.647 all. **Drop on LoCoMo: diffusion over this graph moves attention away from direct evidence.**

### Virtual rare-term/entity hubs: `r_graph_hubs`, `r_graph_hubs_df4`

Idea and sources: Kleinberg (1999), [Authoritative Sources in a Hyperlinked Environment](https://dl.acm.org/doi/10.1145/324133.324140), motivates hubs; Blanco and Lioma (2012), [Graph-based term weighting for information retrieval](https://link.springer.com/article/10.1007/s10791-011-9172-x), motivates graph term weighting. This is an Archive adaptation, not a reproduction of either algorithm. Setup joins memories sharing folded words of length at least four or `entity_terms` output. IDF/sqrt(document frequency) weights two-step activation instead of Limbo's degree damping. Minimum DF is 2 or 4; maximum DF is 30% of memories; eight seeds. Virtual hubs are never rendered or written.

Results: DF 2 scores 1.659 multi and 2.890 all; DF 4 scores 1.676 and 2.894. At 4096, DF 4 increases full support by 0.019 with CI [-0.037, +0.075], but recall decreases by 0.013 [-0.049, +0.024]. At 8192 it loses 0.019 recall [-0.059, +0.025] and 0.037 full support [-0.093, 0]. All-task recall at 8192 is 0.823 versus 0.810, with delta +0.013 [-0.010, +0.036]. **Do not combine on present evidence; the small 4k support gain does not replicate at 8k.** The heuristic entity extractor misses sentence-initial names and inflections, limiting hub precision.

### No-LLM topic clusters: `r_graph_kmeans`, `r_graph_kmeans_k32`

Idea and sources: Sarthi et al. (2024), [RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval](https://arxiv.org/abs/2401.18059), clusters and summarizes recursively with an LLM; Lloyd (1982), *Least Squares Quantization in PCM*, is the k-means reference. This implementation uses only deterministic seeded k-means over the run's stored vectors: k=16 or 32, seed 0, at most ten iterations. It selects the three centroids nearest the query and at most eight members per cluster. There are no summaries, recursive levels or extra models.

Results: k=16 scores 1.600 multi and 2.798 all; k=32 scores 1.623 and 2.812. At 4096 k=16 loses 0.038 multi recall [-0.080, -0.002] and 0.056 full support [-0.130, 0]; all-task recall is 0.646 versus 0.685. **Drop: a centroid is a poor proxy for a category whose evidence consists of distinct instances.** This no-LLM variant also lacks RAPTOR's summaries and soft Gaussian-mixture assignments, so its negative result does not test RAPTOR as published.

### Session-level retrieval: `r_graph_session_max`, `r_graph_session_top3`

Idea and source: hierarchical memory traversal in Xu et al. (2024), [From Isolated Conversations to Hierarchical Schemas: Dynamic Tree Memory Representation for LLMs](https://arxiv.org/abs/2410.14052). This is a shallow, no-summary adaptation. It aggregates turn cosine per native session, by maximum or mean of the best three, selects eight sessions, then ranks their turns. No LLM is used and no synthetic hierarchy is built.

Results: maximum aggregation scores 1.707 multi and 2.901 all; top-3 mean scores 1.703 and 2.892. At 8192, maximum aggregation has multi delta -0.008 recall [-0.037, +0.022] and 0 full support [-0.056, +0.056], with all-task recall +0.003 [-0.013, +0.018]. It is second by all-task sum, but loses multi recall at both windows. **Secondary candidate only if the full suite shows no loss; it is not a multi-evidence improvement on LoCoMo.** Session hubs can over-select topically broad sessions and provide no cross-session entity resolution.

### Context windows along `next`: `r_graph_window`, `r_graph_window_r2`

Idea and source: [LlamaIndex sentence-window / metadata-replacement retrieval](https://developers.llamaindex.ai/python/examples/node_postprocessor/metadatareplacementdemo) retrieves a small unit and supplies surrounding context. Here the highest native candidates spread 0.85^depth activation along `next` edges, radius 1 or 2, with 16 seeds. Complete neighbouring nodes are packed independently, not concatenated or summarized.

Results: radius 1 scores 1.679 multi and 2.869 all. Radius 2 scores 1.736 multi and 2.908 all, the best research totals on this suite. At 8192 radius 2 changes multi recall by -0.005 [-0.028, +0.019] and full support by +0.019 [+0.000, +0.056]; all-task recall is +0.008 [-0.013, +0.030]. At 4096 recall is -0.004 [-0.028, +0.019], full support is unchanged, and all-task recall is -0.001 [-0.015, +0.013]. Mean load time is 42.1 ms versus Limbo's 20.6 ms in this run. **Only candidate for a combined test, but weak: no recall gain and no established improvement after the missing suites.** Adjacent turns can contain the reply to a question, while radius 2 can also add unrelated dialogue.

### kNN manifold diffusion: `r_graph_knn_diff`, `r_graph_knn_diff_k4`

Idea and source: Zhou, Weston, Gretton, Bousquet and Schölkopf (NIPS 2003), [Ranking on Data Manifolds](https://papers.nips.cc/paper/2447-ranking-on-data-manifolds). Setup creates a memory-to-memory graph from positive cosine similarities; squared weights are row-normalized. Twenty iterations compute F <- alpha Y + (1-alpha) W F from the top eight native seeds, alpha 0.5, with k=8 or 4. Unlike HippoRAG, edges are similarity rather than relations.

Results: k=8 scores 1.489 multi and 2.608 all; k=4 scores 1.490 and 2.651. At 8192, k=8 loses 0.068 multi recall [-0.144, +0.002] and 0.056 full support [-0.167, +0.056]; all-task recall loses 0.055 [-0.088, -0.023]. k=4 is similarly negative. **Drop: diffusion reinforces the same local similarity basin instead of finding complementary evidence.** Dense local similarity also lacks the semantic precision of typed KG edges.

### Spreading-activation damping and hops: `r_graph_act_*`

Idea and source: Limbo's ACT-R-style spreading activation, with a controlled replacement for damping and depth. `none`, `sqrt`, `degree` and half-shifted IDF damping were run at two hops; the sqrt variant was also run at one and three hops. Hop decay is 0.6 and eight seeds. The IDF factor is `0.5 + 0.5*log(1+N/degree)/log(1+N)`.

Results: all six variants score 1.657 multi. All-task sum is 2.829 except `none` at 2.838. At 8192 the damped variants lose 0.014 multi recall [-0.037, 0] and 0.019 full support [-0.056, 0]; all-task recall is 0.802 versus 0.810. At 4096 they lose 0.018 multi recall [-0.042, 0]. The identical metrics among several variants show that these knob changes usually do not alter the final packed evidence under the shared native ranking. **Drop this standalone formulation; it adds no new retrieval signal.** This does not justify removing Limbo's own graph stage, which was not ablated here.

### Speaker/entity scoping: `r_graph_entity`, `r_graph_entity_b05`

Idea: folded capitalised question names are matched to speaker labels, memory labels and `entity_terms`; matching memories receive +0.25 or +0.50 cosine boost and nonmatches receive the corresponding attenuation. This is a heuristic entity-centric retrieval adaptation, not an NER or entity-resolution model. A no-match question falls back to hybrid ranking.

Results: both boosts score 1.637 multi and 2.824 all. At 4096 they lose 0.038 multi recall [-0.077, -0.006] and all-task recall is 0.663 versus 0.685. At 8192 they lose 0.014 multi recall [-0.046, +0.019]. **Drop: name scoping narrows recall without reliably identifying the evidence-bearing turns.** Capitalisation, sentence-initial exclusions and no coreference limit this heuristic.

## Ranked shortlist for the manager

1. `r_graph_window_r2`: only structural candidate worth testing in a combination, with explicit expectations of small or zero multi-recall gain. Best LoCoMo totals (1.736 multi, 2.908 all), but +0.010 and +0.020 over Limbo respectively and only +0.005 and +0.010 over `limbo_v2`.
2. `r_graph_session_max`: possible weak complement (1.707 multi, 2.901 all), not a demonstrated multi-evidence winner.
3. Keep `limbo_v2` unless the complete three-suite results change this assessment. **No standalone graph method should replace it on current evidence.**

Negative results are retained above for PPR, hubs, clustering, top-3 sessions, radius 1, kNN diffusion, all activation variants and entity scoping.

## TaskWorld and LongMemEval handoff

**Pending, run by manager.** The partial TaskWorld seed-0/window-4096 file is not enough for cross-suite claims. The full TaskWorld grid did not finish in this environment; LongMemEval produced no completed run CSV. Use the following exact commands after fetching the public data and installing `.[dev,embed]`. Run one suite at a time to avoid memory pressure.

```bash
export HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
CONDITIONS="limbo,limbo_v2,ppr,r_graph_control,r_graph_ppr,r_graph_ppr_a025,r_graph_hubs,r_graph_hubs_df4,r_graph_kmeans,r_graph_kmeans_k32,r_graph_session_max,r_graph_session_top3,r_graph_window,r_graph_window_r2,r_graph_knn_diff,r_graph_knn_diff_k4,r_graph_act_none,r_graph_act_sqrt,r_graph_act_degree,r_graph_act_idf,r_graph_act_h1,r_graph_act_h3,r_graph_entity,r_graph_entity_b05"
mkdir -p "$TMPDIR/t111"

# TaskWorld: all dev seeds 0..4, both windows
env/bin/python -m evals.run --suite dev --embedder model2vec --store memory \
  --windows 4096,8192 --conditions "$CONDITIONS" --jobs 2 \
  --out-dir "$TMPDIR/t111" --tag graph

# LongMemEval: all 94 dev questions, both windows
env/bin/python -m evals.run --suite longmemeval --split dev --embedder model2vec \
  --store memory --windows 4096,8192 --conditions "$CONDITIONS" --jobs 2 \
  --out-dir "$TMPDIR/t111" --tag graph
```

Score the two new CSVs together with the archived LoCoMo CSV, replacing the angle-bracket paths with the actual emitted filenames:

```bash
env/bin/python -m evals.multi_evidence \
  --runs "$TMPDIR/t111/<taskworld>.csv" "$TMPDIR/t111/<longmemeval>.csv" \
  evals/reports/2026-11-25-b50cf75-locomo-dev-research-graph.csv \
  --baseline limbo --score --label "T-113 graph methods, all dev suites" \
  --out evals/reports/<YYYY-MM-DD>-<sha>-research-graph-full.md
```

## Sources checked but out of scope here

| Method | Reason not implemented |
|---|---|
| HippoRAG as published (Gutiérrez et al. 2024) | LLM entity/relation extraction; this task permits only the existing heuristic graph |
| Full RAPTOR (Sarthi et al. 2024) | LLM cluster summaries and recursive abstractive hierarchy; only the no-LLM clustering variant was tested |
| Full MemTree (Xu et al. 2024) | Model-built dynamic hierarchy and summaries; only native-session aggregation was tested |
| A larger embedder or learned reranker | Adds another model, explicitly excluded by T-111 |
| LLM-based query decomposition or iterative retrieval | Belongs to the query/model side and needs an LLM; not a no-model graph method |

The literature search was used for citations and method selection, not for unmeasured performance claims. Any source-specific behaviour not checked in the cited material is described above as an Archive adaptation rather than a reproduction.
