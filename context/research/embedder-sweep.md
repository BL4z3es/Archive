# Embedder sweep: first-stage recall of multi-evidence evidence (T-111)

**What was measured.** For the 43 multi-evidence questions (LoCoMo category 1) of the two LoCoMo **dev** conversations (conv-26, conv-30; R8), the rank of each of the 106 gold evidence turns when all ~400 turns of the conversation are ranked by cosine to the question. "Top 60" is roughly what an 8k Limbo budget holds. This is a first-stage retrieval measure, not Limbo recall and not answer accuracy.

**How.** `scripts/embedder_sweep.py`, run in its own environment (`pip install fastembed` 0.9.1, ONNX runtime), never as an Archive dependency (R3). Each model gets its model card's query/passage prefixes (bge, arctic, mxbai: "Represent this sentence for searching relevant passages: "; e5: "query: "/"passage: "; nomic: "search_query: "/"search_document: "; EmbeddingGemma: "task: search result | query: "/"title: none | text: "; Qwen3: an instruction line; jina-v3: its retrieval task ids). Turn text = "speaker: text". Run 2026-11-24.

**Timings** are from a shared 4-core cloud VM while other jobs ran: compare them with each other, not with a laptop.

| Model | Lang | Median rank | Top 30 | Top 60 | Top 120 | Query ms | Ingest ms/turn |
|---|---|---|---|---|---|---|---|
| google/embeddinggemma-300m | multi | 10 | 69% | **81%** | 90% | 27.1 | 68.8 |
| Qwen/Qwen3-Embedding-0.6B | multi | 22 | 63% | **78%** | 86% | 129.8 | 280.9 |
| snowflake/snowflake-arctic-embed-l | en | 12 | 65% | **76%** | 88% | 63.0 | 189.5 |
| jinaai/jina-embeddings-v2-base-en | en | 13 | 62% | **76%** | 89% | 22.3 | 77.2 |
| snowflake/snowflake-arctic-embed-m | en | 16 | 59% | **75%** | 85% | 20.5 | 60.6 |
| BAAI/bge-large-en-v1.5 | en | 19 | 59% | **75%** | 84% | 268.9 | 386.3 |
| nomic-ai/nomic-embed-text-v1.5 | en | 20 | 59% | **74%** | 85% | 24.8 | 83.9 |
| intfloat/multilingual-e5-large | multi | 15 | 62% | **73%** | 87% | 57.7 | 211.6 |
| thenlper/gte-large | en | 20 | 58% | **73%** | 89% | 51.7 | 198.0 |
| mixedbread-ai/mxbai-embed-large-v1 | en | 16 | 56% | **72%** | 86% | 67.8 | 196.8 |
| snowflake/snowflake-arctic-embed-xs | en | 19 | 57% | **70%** | 80% | 17.5 | 21.6 |
| BAAI/bge-base-en-v1.5 | en | 29 | 50% | **70%** | 82% | 82.0 | 129.6 |
| snowflake/snowflake-arctic-embed-s | en | 17 | 57% | **69%** | 86% | 22.7 | 39.0 |
| intfloat/multilingual-e5-base | multi | 19 | 58% | **68%** | 85% | 18.5 | 61.1 |
| sentence-transformers/paraphrase-multilingual-mpnet-base-v2 | multi | 33 | 46% | **67%** | 76% | 18.5 | 59.2 |
| BAAI/bge-small-en-v1.5 | en | 23 | 55% | **65%** | 79% | 32.0 | 50.0 |
| thenlper/gte-base | en | 28 | 52% | **65%** | 78% | 16.6 | 60.4 |
| jinaai/jina-embeddings-v2-small-en | en | 30 | 51% | **65%** | 75% | 2.7 | 13.1 |
| intfloat/multilingual-e5-small | multi | 31 | 50% | **63%** | 76% | 5.3 | 18.9 |
| sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 | multi | 39 | 42% | **63%** | 75% | 5.1 | 22.2 |
| jinaai/jina-embeddings-v3 | multi | 34 | 47% | **62%** | 80% | 353.3 | 281.1 |
| BAAI/bge-m3 | multi | 38 | 46% | **62%** | 78% | 57.6 | 203.9 |
| ibm-granite/granite-embedding-small-english-r2 | en | 34 | 48% | **59%** | 75% | 8.0 | 21.9 |
| sentence-transformers/all-MiniLM-L6-v2 | en | 39 | 41% | **57%** | 77% | 14.9 | 23.3 |
| minishlab/potion-base-8M | en | 59 | 36% | **51%** | 75% | 0.0 | 0.2 |
| minishlab/potion-multilingual-128M | multi | 60 | 41% | **50%** | 70% | 0.1 | 0.4 |
| minishlab/potion-retrieval-32M | en | 112 | 23% | **35%** | 53% | 0.0 | 0.3 |
| *nvidia/nemotron-3.5-embed-8b (remote API, earlier run)* | *multi* | *11* | *68%* | ***79%*** | *91%* | *network* | *network* |
| *same, + nemotron-3.5-rerank-8b on the top 100 (remote)* | | *4* | *77%* | ***86%*** | *94%* | | |

## Reading

| Finding | Detail |
|---|---|
| The current embedder is near the bottom | potion-multilingual-128M (Archive's default) puts 50% of gold in the top 60; every transformer tested does better |
| Static models cannot close the gap | the best static model (potion-base-8M) is level with the current one; potion-retrieval-32M is much worse (35%) |
| **EmbeddingGemma-300m is the best model tested, local or remote** | 81% in the top 60, median rank 10; multilingual (100+ languages per its model card, Turkish included: UNVERIFIED for this data); beats the remote 8B embedder (79%) on this measure |
| Best multilingual alternatives | Qwen3-Embedding-0.6B 78% (much slower), multilingual-e5-large 73%, multilingual-e5-base 68% |
| Best small English | arctic-embed-xs 70% at the lowest cost among strong models; jina-v2-base-en and arctic-m 75-76% |
| Prefixes matter | arctic-embed-xs without its query prefix: 43%; with it: 70% (an earlier no-prefix result reported in chat was wrong) |
| Surprising lows | bge-m3 62% and jina-v3 62%: possible setup issues (bge-m3 via a custom ONNX registration with CLS pooling); not investigated |

## Caveats
- 106 gold turns from 2 conversations: differences of a few points are noise; the ordering of the top group is not established.
- English-only models cannot serve Archive's Turkish memories (R10); a Turkish check is needed for any multilingual pick.
- Licences: EmbeddingGemma ships under the Gemma terms of use, not an OSI licence; check before committing a paper/TÜBİTAK deliverable to it.
- Adopting any of these is a new runtime dependency (onnxruntime or torch) and needs an ADR, a win-arm64 wheel check, and the full R11 dev evaluation on all three suites.
