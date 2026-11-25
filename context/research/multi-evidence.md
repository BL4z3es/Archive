# Multi-evidence recall without extra models (T-111 synthesis)

Status: literature map written before worker results; the measured sections (§3 onward) are filled from T-112 to T-114 on dev data only (R8).

## 1. The problem, measured

| Evidence | Number | Source |
|---|---|---|
| AMB LoCoMo conv-41 (held out), multi-evidence questions answered | 14 of 31 | T-109 run |
| Of the 17 failures, gold evidence missing from the context | 17 of 17 | `id=` lines in the AMB context vs LoCoMo `evidence` |
| LoCoMo dev (conv-26, conv-30), multi-evidence gold turns in model2vec's top 60 | 50% (median rank 60 of ~400) | dev ranking script, T-111 |
| Same, `nemotron-3.5-embed-8b` / + `nemotron-3.5-rerank-8b` on top 100 (extra models, out of scope here, the ceiling to compare with) | 79% / 86% | same script |
| Limbo v1 on LoCoMo dev, multi-evidence tasks, recall / full support, 8k window | 0.631 / 0.426 (all tasks 0.810 / 0.762) | `evals.multi_evidence`, T-111 baseline |

The failure is retrieval, not reading: when every gold turn was in the context the answer model got it right. The gap is mostly **category vs instance** ("What activities does Melanie partake in?" vs "I just signed up for a pottery class") and **evidence spread over many sessions**, each piece only weakly similar to the question.

## 2. What the literature says (no-extra-model methods first)

Sources are the papers' own abstracts unless marked; full-text claims not checked are UNVERIFIED.

### 2.1 Query side
| Method | Evidence | Expectation here |
|---|---|---|
| Vector PRF (Rocchio on embeddings) | Li et al. 2023, *Pseudo Relevance Feedback with Deep Language Models and Dense Retrievers: Successes and Pitfalls* (TOIS): vector PRF helps dense retrievers when the query keeps most of the weight and the feedback set is shallow | moderate; drifts toward the dominant facet, which is the opposite of what multi-evidence needs |
| Lexical PRF (RM3) | Lavrenko & Croft 2001 (relevance models); Roy et al. 2016 find RM3 beats word2vec-kNN expansion on TREC | small; conversational turns are short, few shared terms |
| Word-embedding query expansion | Kuzi et al. 2016, *Query Expansion Using Word Embeddings* (CIKM): significant gains, best combined with the relevance model; Roy et al. 2016: kNN expansion alone below RM3 | the direct attack on category -> instance, using model2vec's own token table; static vectors rank *related* words (pottery ~ ceramics) better than *hyponyms* (activity -> pottery), so the gain is uncertain |
| Generalized LM with term translation | Ganguly et al. 2015 (SIGIR): word-embedding transformation probabilities beat LM and LDA baselines | same mechanism as expansion, applied at scoring time |
| Multi-vector / late interaction | ColBERT-PRF, Wang et al. 2021/2023: PRF on token embeddings, up to +26% MAP | static token vectors are much weaker than ColBERT's; MaxSim keeps rare instance words from being averaged away, which is model2vec's mean-pooling weakness |
| Query decomposition | most published versions use an LLM (SETR, Lee et al. 2025; GeoRAG sub-queries, Zhang et al. 2026) | heuristic splitting only helps conjunctive questions ("both", "and"); not the "activities" case |

### 2.2 Graph and structure
| Method | Evidence | Expectation |
|---|---|---|
| Context expansion around a hit | MemMachine (Wang et al. 2026) expands "nucleus matches with surrounding context"; reports retrieval-depth tuning as its largest single gain (+4.2% on LongMemEval-S), ahead of ingestion changes; CueMem (Wang et al. 2026) expands from anchor turns over a temporal/semantic turn graph | high on LoCoMo: answers often sit in the reply after the matched turn |
| Personalized PageRank | HippoRAG (Gutiérrez et al. 2024) on an LLM-built KG; MemORAI (2026) uses query-weighted PageRank | Archive's `ppr` baseline is already below Limbo on dev (multi recall 0.556 vs 0.631 at 8k); only a fusion can help, and the heuristic graph limits it |
| Hierarchical (session -> turn) | HiGMem (Cao et al. 2026), TiMem (Li et al. 2026), RAPTOR (Sarthi et al. 2024) all use LLM summaries as the upper level | a no-LLM variant (session centroid or cluster centroid) is untested in the literature we found |
| Similarity-graph diffusion | manifold ranking, Zhou et al. 2004 | spreads from the found facet to near neighbours; may help "more of the same", not new facets |

### 2.3 Selection and packing
| Method | Evidence | Expectation |
|---|---|---|
| Diversity (MMR, DPP) | DF-RAG (Khan et al. 2026, MMR with per-query lambda) +4 to 10% F1; **Brouillette et al. 2026, *Finding the Right Balance*: diversification hurts on clean pools and helps on multi-evidence tasks only when the candidate pool is redundant**; they give a query-adaptive rule from existing embeddings | conversational memory is redundant (many near-identical chit-chat turns), so MMR may help on LoCoMo and hurt TaskWorld; use the adaptive rule |
| Coverage / set selection | GeoRAG (Zhang et al. 2026): facility-location (monotone submodular) objective beats MMR, DPP and a reranker; Lin & Bilmes 2011 for budgeted submodular selection | the objective is model-free; its sub-queries are LLM-made, so here the facets must come from query terms or clusters |
| Token efficiency | SimpleMem, LazyMem, LeanMem report the same accuracy with far fewer tokens, all via LLM compression | the model-free part: stop spending tokens on rendering overhead (relation lines) so more turns fit |

### 2.4 What the top LoCoMo systems do (all need a model at write time)
Hindsight (Latimer et al. 2025), EMem (Zhou et al. 2025), Chronos (Sen et al. 2026), EverMemOS (Hu et al. 2026) and T-Mem (Guo et al. 2026) all rewrite memories at ingest with an LLM: atomic facts, events with normalized entities, entity summaries, or "triggers". T-Mem names the gap exactly: similarity-based retrieval reaches **descriptive** cases (query and memory share words or entities) but fails on **associative** ones (tied only by a latent relation), and it fixes this with LLM-written write-time triggers. Expect no-model methods to narrow this gap, not close it; the honest paper claim is how much of the 50% -> 79% embedder gap model-free methods recover.

## 3. Measured results (dev only)
Filled from T-112 (query), T-113 (graph), T-114 (packing).

## 4. Combination and recommendation
Filled after the worker results are merged.

## References
- Brouillette et al. 2026. Finding the Right Balance: Relevance and Diversity in LLM Retrieval. arXiv.
- Cao et al. 2026. HiGMem: A Hierarchical and LLM-Guided Memory System for Long-Term Conversational Agents. arXiv.
- Carbonell & Goldstein 1998. The use of MMR, diversity-based reranking for reordering documents and producing summaries. SIGIR.
- Ganguly et al. 2015. Word Embedding based Generalized Language Model for Information Retrieval. SIGIR.
- Guo et al. 2026. T-Mem: Memory That Anticipates, Not Archives. EMNLP.
- Gutiérrez et al. 2024. HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models. NeurIPS.
- Khan et al. 2026. DF-RAG: Query-Aware Diversity for Retrieval-Augmented Generation. Findings of EACL.
- Kuzi et al. 2016. Query Expansion Using Word Embeddings. CIKM.
- Latimer et al. 2025. Hindsight is 20/20: Building Agent Memory that Retains, Recalls, and Reflects. arXiv.
- Lavrenko & Croft 2001. Relevance-Based Language Models. SIGIR.
- Lee et al. 2025. Shifting from Ranking to Set Selection for Retrieval Augmented Generation. ACL.
- Li et al. 2023. Pseudo Relevance Feedback with Deep Language Models and Dense Retrievers: Successes and Pitfalls. TOIS.
- Lin & Bilmes 2011. A Class of Submodular Functions for Document Summarization. ACL.
- Maharana et al. 2024. Evaluating Very Long-Term Conversational Memory of LLM Agents (LoCoMo). ACL.
- Roy et al. 2016. Using Word Embeddings for Automatic Query Expansion. arXiv.
- Sarthi et al. 2024. RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval. ICLR.
- Wang, C. et al. 2026. CueMem: Cue-Guided Context Reconstruction for Long-Term Conversational Memory. arXiv.
- Wang, S. et al. 2026. MemMachine: A Ground-Truth-Preserving Memory System for Personalized AI Agents. arXiv.
- Wang, X. et al. 2021. Pseudo-Relevance Feedback for Multiple Representation Dense Retrieval (ColBERT-PRF). ICTIR.
- Zhang et al. 2026. Covering the Unseen: Information Demand Coverage Optimization for Retrieval-Augmented Generation (GeoRAG). arXiv.
- Zhou et al. 2004. Ranking on Data Manifolds. NeurIPS.
- Zhou, S. et al. 2025. A Simple Yet Strong Baseline for Long-Term Conversational Memory of LLM Agents (EMem). arXiv.
