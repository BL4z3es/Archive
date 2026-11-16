# Prior art: where the three-tier design sits (T-108)

**Question.** Which parts of Archive (STM + Limbo + long-term graph, task-scoped preloading sized by the context window) are already in the literature, and what is left as a defensible contribution?

Sources were checked on 2026-11-15 against arXiv/ACL listings; summaries of results come from abstracts and are marked where only secondary sources were seen.

## Systems

| Work | What it does | Overlap with Archive | Difference |
|---|---|---|---|
| [MemGPT](https://arxiv.org/abs/2310.08560) (Packer et al., 2023) | OS-style "virtual context management": a memory hierarchy where the LLM moves data between its context and external storage with function calls | Tiered memory, context window treated as a scarce resource, tool access to long-term storage | MemGPT's paging is **decided by the LLM** through calls; Archive's Limbo is **filled automatically per task** (no LLM call, deterministic) and cleared on task change; tool search is only the fallback |
| [CoALA](https://arxiv.org/abs/2309.02427) (Sumers et al., TMLR 2024) | Framework for language agents: working memory plus long-term episodic, semantic, procedural memory; retrieval moves long-term content into working memory | Archive is an instance: STM + Limbo = working memory, skills = procedural, chats = episodic, nodes = semantic | CoALA is a taxonomy, not a mechanism; it does not specify task-scoped preloading or budgeting |
| [Generative Agents](https://arxiv.org/abs/2304.03442) (Park et al., 2023) | Full natural-language record of experience, reflection, retrieval to plan behaviour | Keep-everything memory stream; retrieval into context | UNVERIFIED (not confirmed in the snippets seen): retrieval scores recency + importance + relevance per query. Archive scores per **task**, with graph activation, and has no reflection step |
| [HippoRAG](https://arxiv.org/abs/2405.14831) (Gutiérrez et al., NeurIPS 2024) | LLM + knowledge graph + Personalized PageRank seeded from query concepts; single-step multi-hop retrieval | Graph propagation from seeds to reach multi-hop evidence | HippoRAG builds the KG with an LLM and retrieves per query; Archive propagates by spreading activation with degree damping plus embedding expansion, per task and step. **PPR is included as a baseline** (`ppr`) so this difference is measured, not asserted |
| [Zep / Graphiti](https://arxiv.org/abs/2501.13956) (Rasmussen et al., 2025) | Temporal knowledge graph: episode, entity and community subgraphs, bi-temporal validity, non-lossy updates | Keep-everything graph, episodes, versioned facts | Zep is a retrieval service; it has no task-scoped working set that is cleared and preloaded. Its reported results are self-reported (secondary sources only seen) |
| [Mem0](https://arxiv.org/abs/2504.19413) (Chhikara et al., 2025) | Extract, consolidate and retrieve salient facts from conversations; graph variant Mem0g; evaluated on LoCoMo | Long-term conversational memory, graph variant, LoCoMo | Per-query retrieval with LLM extraction; no task lifecycle |
| [A-MEM](https://arxiv.org/abs/2502.12110) (Xu et al., 2025) | Zettelkasten-style notes, dynamically indexed and linked by the agent | Linked memory notes | Links are created by the LLM; Archive's links are given or heuristic, and the contribution is in loading, not linking |
| ACT-R spreading activation ([Anderson 1983](https://www.jimdavies.org/summaries/anderson1983.html) summary; [ACT-R memory overview](https://pmc.ncbi.nlm.nih.gov/articles/PMC3259266)) | Retrieval by activation spreading from working-memory sources; activation divided among a source's associates (fan effect); retrieval threshold | Limbo's spreading activation, `sqrt(degree)` damping (a fan-effect analogue) and `min_score` threshold | Archive borrows the mechanism; ACT-R's equations (base level + associative strength) are not reproduced. Secondary sources only |

## Benchmarks

| Benchmark | What it tests | Use in Archive |
|---|---|---|
| [LongMemEval](https://arxiv.org/abs/2410.10813) (Wu et al., ICLR 2025) | 500 questions over long user-assistant histories (S variant about 115k tokens per question); information extraction, multi-session reasoning, temporal reasoning, knowledge updates, abstention; reports round-level (turn) granularity works better than session level | Headline public benchmark; turn-level nodes follow its finding; retrieval-level evidence recall |
| [LoCoMo](https://aclanthology.org/2024.acl-long.747) (Maharana et al., ACL 2024) | Very long multi-session conversations with QA, event summarisation; reported sizes differ between versions (ACL abstract: about 600 turns / 16k tokens, up to 32 sessions) | Second public benchmark; many questions over one conversation, so task-to-task leakage is measurable |

## What the PoC can defensibly claim (if the numbers support it)

1. **Mechanism:** a deterministic, LLM-free task-scoped preloader (embedding seeds + spreading activation with fan damping + embedding expansion) packed to a budget derived from the model's window.
2. **Measured:** at equal token budget, evidence recall / full support / leakage versus chat-window, BM25, vector RAG, hybrid RRF, graph BFS and PPR, on LongMemEval and LoCoMo (public) and TaskWorld (controlled), with paired bootstrap CIs, and an ablation for each component.
3. **Budget scaling:** how each method converts extra window size into recall (window sweep 4k to 128k).
4. **Bilingual:** Turkish/English cross-lingual retrieval with a small static multilingual embedder.

## What it cannot claim

- "First tiered memory for LLMs" (MemGPT, CoALA predate it).
- "Better answers": no end-to-end QA accuracy is measured unless an LLM endpoint is added; retrieval recall is a proxy.
- "Human-like memory": ACT-R is an inspiration, not a validated model here.
- Any win on TaskWorld alone: it is designed by the authors.
- Comparisons to MemGPT, Zep, Mem0 or HippoRAG **as systems**: only their retrieval ideas are re-implemented as baselines (PPR), not the systems themselves.
