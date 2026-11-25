# T-112: query-side methods for multi-evidence recall (no extra models)

Executor: manager (worker session taken over after two turns that produced no code). Dev data only (R8): TaskWorld dev (seeds 0-4), LongMemEval dev (first 20%), LoCoMo dev (conv-26, conv-30). model2vec, memory store, windows 4096 and 8192. Scorecard: [evals/reports/2026-11-24-128321c-research-query.md](../../evals/reports/2026-11-24-128321c-research-query.md). Code: `evals/conditions/research/query.py`.

## Result in one paragraph
No query-side method beats Limbo when its ranking is merged with Limbo's by rank fusion: the fusion itself costs about 0.8 of selection score (`r_query_control` 8.016 vs `limbo` 8.847), mostly on TaskWorld, whose gold depends on Limbo's graph scores. Fed into Limbo's own query instead, adding words to the task text raises the score to 9.66 to 9.84, almost all of it on LongMemEval (multi-evidence recall +0.20, CIs clear of zero). The controls show **why**: re-appending the query's own content words (`repeat_native`, 9.837) works as well as appending embedding neighbours (`vocab_native`, 9.657), and random words hurt (8.618). The gain is **query term re-weighting**, not vocabulary expansion: LongMemEval questions end with a `Question date: 2023/05/30 (Tue) 23:40` line that pulls a mean-pooled static embedding toward dates; repeating the rare words counters it. Expansion by static word vectors fails at the actual multi-evidence gap: nearest words to "activities" are *doing, events, performing, activist*, never instances such as *pottery*.

## Selection score (sum over the three dev suites, windows 4096 + 8192)

| Condition | All tasks | Multi-evidence | Design |
|---|---|---|---|
| **r_query_repeat_native** | **9.837** | 7.767 | post-hoc control |
| r_query_vocab_native | 9.657 | **7.862** | post-hoc |
| r_query_vocab_native_t3 | 9.604 | 7.544 | post-hoc |
| limbo (frozen v1) | 8.847 | 6.975 | baseline |
| limbo_v2 | 8.975 | 6.918 | baseline |
| r_query_bm25 | 8.706 | 6.585 | fusion |
| r_query_vocab (t1 / t3 / t5) | 8.627 / 8.683 / 8.556 | 6.716 / 6.698 / 6.590 | fusion |
| r_query_random_native | 8.618 | 6.646 | post-hoc control |
| r_query_maxsim | 8.332 | 6.255 | fusion |
| r_query_thesaurus | 8.302 | 6.314 | fusion |
| r_query_two_round | 8.064 | 6.235 | fusion |
| r_query_control | 8.016 | 6.197 | fusion control |
| r_query_decompose | 7.969 | 6.234 | fusion |
| r_query_rm3 | 7.841 | 6.060 | fusion |
| r_query_vec_prf (beta 0.25 / 0.5 / 1.0) | 7.731 / 7.602 / 7.400 | 5.971 / 5.911 / 5.814 | fusion |

## Native variants, multi-evidence recall (delta vs limbo, 95% paired bootstrap CI)

| Suite, window | limbo | vocab_native | repeat_native | random_native |
|---|---|---|---|---|
| LongMemEval 4k | 0.383 | 0.594 (+0.211 [+0.096, +0.327]) | 0.585 (+0.202 [+0.096, +0.319]) | 0.429 (+0.046, n.s.) |
| LongMemEval 8k | 0.592 | 0.799 (+0.207 [+0.094, +0.326]) | 0.797 (+0.205 [+0.106, +0.320]) | 0.568 (-0.024, n.s.) |
| LoCoMo 4k | 0.447 | 0.484 (+0.037, n.s.) | 0.492 (+0.044, n.s.) | 0.367 (-0.080 [-0.133, -0.034]) |
| LoCoMo 8k | 0.631 | 0.657 (+0.026, n.s.) | 0.640 (+0.009, n.s.) | 0.537 (-0.094 [-0.168, -0.027]) |
| TaskWorld 4k | 0.925 | 0.943 (+0.018 [+0.009, +0.028]) | 0.922 (-0.003, n.s.) | 0.914 (-0.011, n.s.) |
| TaskWorld 8k | 0.998 | 0.995 (-0.002, n.s.) | 0.998 (0.000) | 0.994 (-0.003, n.s.) |

LongMemEval dev has 32 multi-evidence tasks; LoCoMo dev 54. LoCoMo, the benchmark where the AMB failures were, moves little and not significantly.

## Methods

Fusion structure (all `r_query_*` except the native ones): Limbo's native candidate order (frozen v1, native graph over native seeds) fused by RRF (k=60) with the method's ranking (pool 60), remaining native candidates appended, packed with Limbo's renderer. Expansions never seed Limbo's graph in this structure.

| Method | Idea, source | Verdict |
|---|---|---|
| control | fusion with plain kNN, isolates the fusion cost | fusion costs ~0.8; RRF discards Limbo's score magnitudes, which TaskWorld needs |
| vec_prf | Rocchio on embeddings (Rocchio 1971; Li et al. 2023, TOIS) | drop: worst of all; feedback pulls toward the facet already found, the opposite of multi-evidence |
| rm3 | lexical relevance model (Lavrenko & Croft 2001) | drop: short turns give noisy feedback terms |
| vocab (t1/t3/t5) | nearest store words to each content word under the run's embedder (Kuzi et al. 2016; Roy et al. 2016) | drop as expansion: neighbours are synonyms and inflections, not instances; any gain is re-weighting (below) |
| thesaurus | positive PMI of co-occurring words in the store (Qiu & Frei 1993) | drop: co-occurrence in chit-chat is topical noise |
| maxsim | idf-weighted MaxSim over static word vectors (ColBERT idea, Khattab & Zaharia 2020) | best fusion method on LoCoMo (+0.067 multi recall at 4k vs control, CI clear of zero); combine-candidate if moved into Limbo's scoring |
| decompose | split on conjunctions / names, one kNN per facet | drop: LoCoMo multi-evidence questions are mostly not conjunctive ("What activities does X do?") |
| bm25 | BM25 (Robertson & Zaragoza 2009) fused with kNN | combine-candidate: +0.065 at LongMemEval 4k vs control; same re-weighting effect via idf |
| two_round | round-2 query from idf-top words of round-1 hits (heuristic IRCoT) | drop |
| vocab_native, repeat_native | words appended to the task text before Limbo runs | **keep, as query re-weighting**: implement properly (below) |
| random_native | control: random store words | confirms the mechanism |

## Recommendation to T-111
1. Replace the "repeat content words" hack with a principled version inside Limbo: weight query words by corpus idf before pooling (SIF, Arora et al. 2017, *A Simple but Tough-to-Beat Baseline for Sentence Embeddings*) for the query vector, and drop near-stop words from the full-text query. Model-free, one pass, no new dependency. Needs a Limbo change, so its own task and an R11 gate.
2. Report honestly that query-side expansion with static vectors does not bridge category -> instance gaps; that gap needs a contextual embedder (T-111 embedder sweep) or write-time enrichment.
3. MaxSim is the one fusion method with a LoCoMo signal; test it as an additional score term inside Limbo, not by RRF.

## Limitations
- The stop-word rule (document frequency <= 5%) lets function words through (*where*, *does*, *from*); not tuned after seeing results.
- Native variants were designed after the fusion results; dev numbers are optimistic until confirmed on held-out data.
- Static vectors only; the embedder was fixed (model2vec) for all conditions.

## Out of scope (need an LLM or extra model)
LLM query rewriting and decomposition (query2doc, Wang et al. 2023; SETR, Lee et al. 2025), generative relevance feedback (Mackie et al. 2023), LLM-filtered PRF, HyDE-style hypothetical answers.
