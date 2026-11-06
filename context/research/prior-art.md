# Prior art: agent memory systems and benchmarks

| Field | Value |
|---|---|
| Task | T-003 |
| Author | researcher |
| Date | 2026-11-06 |
| Status | done |

Every claim below links to a primary source (paper, official repo, official docs, model card) or is marked `UNVERIFIED:`. Benchmark numbers are copied from the cited table, not recomputed. Numbers a vendor reports about a competitor are labelled as vendor-run.

## 1. Question

What have existing agent memory systems (Mem0, Zep/Graphiti, Letta/MemGPT, A-MEM, LangMem) and benchmarks (LongMemEval, LoCoMo) learned about memory models, write triggers, conflict handling and retrieval, and which of those lessons support, challenge or refine Archive's ADRs?

## 2. Sources

| # | Source | Kind |
|---|---|---|
| S1 | [Mem0 paper, arXiv:2504.19413](https://arxiv.org/abs/2504.19413) ([HTML](https://arxiv.org/html/2504.19413)) | paper |
| S2 | [mem0ai/mem0 README](https://github.com/mem0ai/mem0) ([LICENSE](https://github.com/mem0ai/mem0/blob/main/LICENSE)) | repo |
| S3 | [Zep paper, arXiv:2501.13956](https://arxiv.org/abs/2501.13956) ([HTML](https://arxiv.org/html/2501.13956)) | paper |
| S4 | [getzep/graphiti README](https://github.com/getzep/graphiti) | repo |
| S5 | [Zep blog: "Lies, Damn Lies, & Statistics: Is Mem0 Really SOTA?"](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/) | vendor blog |
| S6 | [MemGPT paper, arXiv:2310.08560](https://arxiv.org/abs/2310.08560) ([HTML](https://arxiv.org/html/2310.08560)) | paper |
| S7 | [Letta V1 base memory tools, `archive` branch](https://github.com/letta-ai/letta/blob/archive/letta/functions/function_sets/base.py); [letta-ai/letta README](https://github.com/letta-ai/letta) | repo |
| S8 | [letta-ai/letta-code README](https://github.com/letta-ai/letta-code); [Sleep-time Compute, arXiv:2504.13171](https://arxiv.org/abs/2504.13171) | repo, paper |
| S9 | [A-MEM paper, arXiv:2502.12110](https://arxiv.org/abs/2502.12110) ([HTML v11](https://arxiv.org/html/2502.12110v11)); [WujiangXu/A-mem-sys](https://github.com/WujiangXu/A-mem-sys) | paper, repo |
| S10 | [LangMem conceptual guide](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/); [langchain-ai/langmem](https://github.com/langchain-ai/langmem) | docs, repo |
| S11 | [LongMemEval paper, arXiv:2410.10813](https://arxiv.org/abs/2410.10813) ([HTML](https://arxiv.org/html/2410.10813)); [xiaowu0162/LongMemEval](https://github.com/xiaowu0162/LongMemEval) | paper, repo |
| S12 | [LoCoMo paper, arXiv:2402.17753](https://arxiv.org/abs/2402.17753) ([HTML](https://arxiv.org/html/2402.17753)); [snap-research/locomo LICENSE.txt](https://github.com/snap-research/locomo/blob/main/LICENSE.txt) | paper, repo |
| S13 | [TR-MTEB, Findings of EMNLP 2025](https://aclanthology.org/2025.findings-emnlp.471.pdf) | paper |
| S14 | Model cards: [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), [bge-m3](https://huggingface.co/BAAI/bge-m3), [gte-multilingual-base](https://huggingface.co/Alibaba-NLP/gte-multilingual-base), [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | model cards |
| S15 | [qdrant/fastembed](https://github.com/qdrant/fastembed) (`fastembed/text/*.py`, README) | repo |

Licenses were read from each repo's LICENSE file on 2026-11-06.

## 3. Findings: systems

### 3.1 Mem0

| Aspect | Finding | Source |
|---|---|---|
| Memory model | Paper version: flat natural-language memories in a vector store; graph variant Mem0g stores entities (type, embedding, created timestamp) and directed labelled triplets | S1 |
| Write trigger | Every new message pair (m_t-1, m_t). Extraction prompt gets a periodically refreshed conversation summary plus the last m = 10 messages | S1 |
| Conflict handling | For each candidate fact, retrieve top s = 10 similar memories; an LLM tool call picks ADD, UPDATE, DELETE or NOOP. DELETE removes contradicted memories. In Mem0g, obsolete edges are marked invalid, not deleted | S1 |
| Change since paper | README "New Memory Algorithm (April 2026)": "Single-pass ADD-only extraction, one LLM call, no UPDATE/DELETE. Memories accumulate; nothing is overwritten." Also "Agent-generated facts are first-class" and "Multi-signal retrieval: semantic, BM25 keyword, and entity matching scored in parallel and fused" | S2 |
| Retrieval | Paper: dense similarity; Mem0g adds entity-centric subgraph expansion and query-to-triplet similarity. April 2026: semantic + BM25 + entity, fused | S1, S2 |
| Results | LoCoMo LLM-as-judge J (Table 2): Mem0 66.88, Mem0g 68.44, full-context 72.90, best RAG 60.97; p95 total latency Mem0 1.440 s, full-context 17.117 s. Adversarial category excluded (no ground truth) | S1 Table 2 |
| Results (newer) | README: LoCoMo 92.5, LongMemEval 94.4 on the managed platform, "includes proprietary optimizations not available in the open-source SDK" | S2. `UNVERIFIED:` methodology page not opened, not reproduced |
| License | Apache-2.0 | S2 |

### 3.2 Zep / Graphiti

| Aspect | Finding | Source |
|---|---|---|
| Memory model | Three-tier graph: episode subgraph (raw messages stored losslessly, episodic edges to mentioned entities), semantic entity subgraph (entities + fact edges), community subgraph (label-propagation clusters with summaries) | S3 |
| Bitemporal | Two timelines: T (world) with `t_valid`, `t_invalid`; T' (system) with `t'_created`, `t'_expired`. Relative dates are resolved against each message's reference timestamp | S3 |
| Write trigger | Each ingested episode (message, text or JSON) | S3, S4 |
| Entity resolution | Embed name (1024-d) + full-text search over names and summaries, then an LLM decides duplicate and writes a merged name/summary. Writes use predefined Cypher, not LLM-generated queries | S3 |
| Conflict handling | LLM compares a new edge with semantically related edges; on a temporally overlapping contradiction, the old edge's `t_invalid` is set to the new edge's `t_valid`. Old facts are invalidated, never deleted | S3, S4 |
| Retrieval | Cosine similarity, BM25, and BFS up to n hops; rerankers RRF, MMR, episode-mentions, node distance, cross-encoder. Constructor renders facts with their valid/invalid dates. README: "without reliance on LLM summarization" | S3, S4 |
| Results | LongMemEval_S (Table 2): gpt-4o full-context 60.2% vs Zep 71.2%; gpt-4o-mini 55.4% vs 63.8%; context 115k vs 1.6k tokens. Per type (Table 3): Zep got worse on single-session-assistant (gpt-4o 94.6% to 80.4%) and, for gpt-4o-mini, on knowledge-update (76.9% to 74.4%). DMR: Zep 94.8% vs MemGPT 93.4% (gpt-4-turbo); authors call DMR small and weak | S3 Tables 2 and 3, DMR table |
| License | Apache-2.0 (Graphiti). Zep cloud is a commercial service | S4 |

### 3.3 Letta / MemGPT

| Aspect | Finding | Source |
|---|---|---|
| Memory model | OS analogy: main context (system instructions, read/write working context, FIFO message queue with a recursive summary) and external context (recall storage = message history, archival storage = arbitrary text) | S6 |
| Write trigger | The LLM itself, through function calls. Queue manager inserts a memory-pressure warning at a warning threshold (example 70% of context) and evicts plus re-summarises at the flush threshold (example 100%) | S6 |
| Tools (Letta V1) | `core_memory_append`, `core_memory_replace`, `memory_replace`, `memory_insert`, `memory_rethink`, `memory_apply_patch`, `archival_memory_insert`, `archival_memory_search`, `conversation_search` | S7 |
| Conflict handling | No explicit mechanism: the agent rewrites its memory blocks in place | S6, S7 |
| Retrieval | Agent-initiated search over archival and recall storage | S6, S7 |
| Current state | Letta V1 server is retired to the `archive` branch; active code is `letta-code`, with git-tracked "MemFS" and background "dreaming" (formerly sleep-time compute) that reviews conversations and updates memory | S7, S8. `UNVERIFIED:` MemFS internals not examined |
| Results | DMR (Table 2): GPT-4 Turbo 35.3% alone vs 93.4% with MemGPT | S6 Table 2 |
| License | Apache-2.0 (letta and letta-code) | S7, S8 |

### 3.4 A-MEM

| Aspect | Finding | Source |
|---|---|---|
| Memory model | Zettelkasten notes: content, timestamp, LLM keywords, tags, contextual description, embedding, links | S9 §3.1 |
| Write trigger | Every new memory (interaction) | S9 |
| Linking | Top-k cosine neighbours as candidates, LLM decides links | S9 (Eqs. 4 to 6) |
| Conflict handling | "Memory evolution": LLM may rewrite neighbours' context, keywords and tags; the updated note replaces the original | S9 (Eq. 7) |
| Retrieval | Cosine top-k over notes, plus linked notes | S9 (Eqs. 8 to 10) |
| Results | LoCoMo and DialSim, F1/BLEU-1. GPT-4o-mini multi-hop F1 27.02 vs LoCoMo baseline 25.02. Text claims ~1,200 tokens per memory operation while Table 1 lists 2,520 (GPT-4o-mini) and 1,216 (GPT-4o): internally inconsistent | S9 Table 1 |
| Embedder | `all-minilm-l6-v2` (English-only) | S9 §4.2 |
| License | MIT (A-mem-sys, AgenticMemory) | S9 |

### 3.5 LangMem

| Aspect | Finding | Source |
|---|---|---|
| Memory model | Semantic, episodic, procedural (procedural = prompt refinement). Two shapes: collections (many records, reconciled) and profiles (one document updated in place) | S10 |
| Write trigger | Hot path (agent tools `create_manage_memory_tool`, `create_search_memory_tool`) or background memory manager after a conversation goes inactive | S10 |
| Conflict handling | LLM memory manager extracts, updates, removes outdated, and consolidates | S10 |
| Retrieval | Key lookup, semantic search, metadata filter over LangGraph `BaseStore` (e.g. `AsyncPostgresStore`). Guide says recall should weigh similarity, importance and strength (recency, frequency of use) | S10 |
| Results | No own benchmark found. Mem0 reports LangMem at J 58.10, p95 60.40 s on LoCoMo (vendor-run) | S1 Table 2 |
| License | MIT | S10 |

### 3.6 Benchmark disputes

| Claim | Source |
|---|---|
| Mem0 paper reports Zep at LoCoMo J 65.99 (vendor-run) | S1 Table 2 |
| Zep says Mem0 misconfigured Zep (both speakers as one user, timestamps appended to text, sequential searches) and reports a corrected 75.14% ± 0.17 | S5 |
| Zep says LoCoMo conversations (about 16k to 26k tokens) fit in context, a full-context baseline beats Mem0, category 5 lacks ground truth, some questions are flawed, and there are no knowledge-update questions; recommends LongMemEval | S5 |
| Mem0's counter-correction of Zep's number | `UNVERIFIED:` seen only in secondary write-ups, not used |

Takeaway: vendor-reported cross-system numbers on LoCoMo move by 10 points depending on who runs them. They are not a basis for Archive decisions.

## 4. Findings: benchmarks

| Aspect | LongMemEval (S11) | LoCoMo (S12) |
|---|---|---|
| Venue | ICLR 2025 | arXiv preprint 2024 |
| Size | 500 questions; `_S` about 115k tokens, about 50 sessions per problem; `_M` 500 sessions, about 1.5M tokens | 50 conversations, avg 304.9 turns, 19.3 sessions, 9,209 tokens; 7,512 QA |
| Categories | single-session-user, single-session-assistant, single-session-preference, multi-session, knowledge-update, temporal-reasoning; 30 abstention (false premise) questions, `question_id` ending in `_abs` | single-hop 2,705, multi-hop 1,104, temporal 1,547, open-domain 285, adversarial 1,871 |
| Scoring | gpt-4o judge, >97% agreement with humans | F1 (partial match) |
| Retrieval labels | `answer_session_ids` (session) and `has_answer` (turn): recall can be scored without a reader LLM | none at retrieval level found |
| Key findings | Rounds beat sessions as value granularity; fact-augmented keys give +9.4% recall@k and +5.4% accuracy on average; time-aware query expansion +6.8% to 11.3% temporal recall only with GPT-4o; Llama 3.1 8B invents time ranges and lowers recall; dense retrievers beat BM25 in most settings (Table 9) | Human F1 87.9 vs best model 37.8; RAG over "observations" (extracted assertions) at top-5 scores 41.4, above raw dialog (31.7) and session summaries (32.5) |
| License | Dataset MIT (repo LICENSE) | CC BY-NC 4.0 |

Gap: neither benchmark tests task isolation, cross-lingual recall, or Turkish. Archive's `task_isolation` and `cross_lingual` categories have no prior-art dataset.

## 5. Mapping onto Archive's ADRs

| # | Finding | ADR | Effect |
|---|---|---|---|
| F1 | Mem0 moved from LLM ADD/UPDATE/DELETE to ADD-only, "nothing is overwritten" (S2); Mem0g and Graphiti invalidate rather than delete (S1, S3) | ADR-0003 | supports |
| F2 | Graphiti keeps a system-time end (`t'_expired`) separate from world-time end (`t_invalid`) (S3). Archive's `facts`/`memories` have `valid_from`, `valid_to`, `recorded_at` but no system-time end (DATA_MODEL). The as-of predicate in ARCHITECTURE §5 filters on `valid_to`, so when a supersession recorded after t back-dates `valid_to` before t, `as_of = t` hides a fact Axiom actually held at t. "What Axiom knew at t" is derivable only by joining `superseded_by` to the successor's `recorded_at` | ADR-0003 | refines (needs ADR, R1) |
| F3 | Graphiti sets the old edge's `t_invalid` to the new edge's `t_valid`, not to ingestion time (S3) | ADR-0003, ARCH §4 step 6 | refines |
| F4 | Graphiti resolves relative dates against each episode's reference timestamp (S3); LongMemEval temporal questions depend on it (S11) | ADR-0005, ARCH §4 step 4 | refines |
| F5 | Graphiti detects contradictions with an LLM over semantically related edges (S3); Archive only compares same subject + predicate with a functionality flag. Paraphrased predicates (`lives_in` vs `moved_to`) escape it | ADR-0003, ARCH §4 step 6 | challenges (mitigate via predicate normalisation in the extractor) |
| F6 | Graphiti retrieval = cosine + BM25 + BFS, RRF fusion, no LLM summarisation at query time (S3, S4); Mem0 April 2026 also fuses semantic + BM25 + entity (S2) | ADR-0007 | supports |
| F7 | Graphiti offers MMR and cross-encoder rerankers (S3) | ADR-0007 | revisit M2 (cross-encoder costs latency; MMR is deterministic) |
| F8 | Graphiti entity resolution = embedding + full-text + LLM tie-break (S3) | ARCH §4 step 5 | supports |
| F9 | LoCoMo RAG over extracted observations beats raw dialog and summaries (S12) | ADR-0005 | supports (episodes as evidence, facts as memories) |
| F10 | LongMemEval: fact-augmented keys raise recall (S11). Archive already writes one semantic memory per fact | ADR-0007, ARCH §3 | supports; key expansion for episodic memories is a candidate experiment |
| F11 | LongMemEval: time-aware query expansion needs a strong LLM; a small one hurts recall (S11) | ADR-0007 | supports "no LLM at read time in M1" |
| F12 | Zep regressed on single-session-assistant (S3 Table 3): memory that summarises the user loses what the assistant said | ADR-0005, evals | refines (Axiom's own verified outputs must be recallable) |
| F13 | MemGPT/Letta: the reasoning model edits its own memory in place via tools (S6, S7) | ADR-0005, ADR-0003 | challenges the Letta approach; Archive keeps writes behind verified commits |
| F14 | Letta dreaming / sleep-time compute and LangMem background manager consolidate off the hot path (S8, S10) | ARCH §8, R16 | supports nightly consolidation |
| F15 | A-MEM memory evolution replaces neighbour notes (S9) | ADR-0003 | challenges (reject) |
| F16 | LangMem: recall should weigh similarity, importance, recency and frequency (S10) | ARCH §5 ranker | supports |
| F17 | A-MEM uses `all-minilm-l6-v2`; TR-MTEB scores it 37.06 Mean (Task) vs 62.53 for multilingual-e5-small (S9, S13) | ADR-0004 | supports owning a multilingual embedder |
| F18 | Vendor cross-system numbers disagree by about 10 points (S1, S5) | ADR-0007, R11 | supports the own-suite eval gate |
| F19 | Mem0 April 2026: "Agent-generated facts are first-class" when an agent confirms an action (S2) | ADR-0005 | supports (agents as verifiers) |

## 6. Eval questions worth stealing

Patterns only, rewritten with fictional people and in TR/EN. LoCoMo is CC BY-NC 4.0: no data copied. LongMemEval is MIT: copying is allowed, but patterns are enough for the seed suite.

| Category | Pattern (origin) | Fictional example | Gold |
|---|---|---|---|
| `single_hop` | Fact mentioned once in passing inside a long episode (LongMemEval single-session-user) | "Bisikletimi Kadıköy'deki Pedal Dükkanı'ndan aldım" buried in a planning task; ask "Where did Deniz buy the bike?" | that memory |
| `single_hop` | What the assistant itself delivered (LongMemEval single-session-assistant; Zep's weak spot, F12) | Outcome: "Axiom recommended the Tuesday 07:40 ferry"; ask "Hangi vapuru önermiştin?" | the outcome's episodic memory |
| `single_hop` | Implicit preference used for a recommendation (LongMemEval single-session-preference) | Stored: Deniz is vegetarian; ask "suggest a dinner place for Deniz" | preference memory in top k |
| `multi_hop` | Aggregation across sessions (LongMemEval multi-session) | Three separate outcomes each log a book Deniz finished; ask "How many books did Deniz finish this month?" | all three in `must_include` |
| `multi_hop` | Relation chain (LoCoMo multi-hop) | "Who coaches the team Ece's brother plays for?" | brother fact, team fact, coach fact |
| `temporal` | Relative date anchored at episode time (Graphiti, F4) | Episode dated 2026-03-12 says "geçen salı taşındım"; ask "Where did Ece live on 2026-03-05?" | old city, with `as_of` |
| `temporal` | Ordering of two events (LongMemEval Table 11 style) | "Which came first, the guitar lessons or the amp purchase?" | both event memories |
| `temporal` | Duration between events | "How long had Ece been at the new job when she joined the club?" | both memories |
| `knowledge_update` | Chain of updates A to B to C | City Ankara, then İzmir, then Bursa; ask current city | Bursa; `must_exclude` Ankara, İzmir |
| `knowledge_update` | Late-arriving update with an earlier `valid_from` (F2, F3) | Learned on 2026-05-01 that the move happened on 2026-04-10 | `as_of` 2026-04-20 returns new city; current returns new city |
| `knowledge_update` | Complement, not contradiction (Mem0 UPDATE vs ADD) | "Ece also speaks German" after "Ece speaks English" | both kept |
| `abstention` | False premise (LongMemEval `_abs`) | Only a dog is stored; ask "Deniz'in kedisinin adı ne?" | `must_include` empty |
| `abstention` | Near-miss entity (LoCoMo adversarial style) | Ask about "Ece Yıldız" when only "Ece Yılmaz" exists | empty or low score |
| `cross_lingual` | Each row above with query and memory in different languages, plus Turkish i forms and suffixes (R15) | Memory "IŞIK moved to İstanbul"; query "Işık İstanbul'a ne zaman taşındı?" | same gold |
| `task_isolation` | No prior art found | Inline note in task A must never appear in task B's recall | `isolation_violations = 0` |

## 7. Notes for T-008 (embedder selection)

| Model | Params | Dim | Max tokens | License | TR-MTEB Mean (Task) / Retrieval / Bitext | Other score | fastembed | Notes |
|---|---|---|---|---|---|---|---|---|
| `intfloat/multilingual-e5-small` | 118M (S13 App.) | 384 (config) | 512 | MIT | 62.53 / 56.53 / 97.46 | | via `add_custom_model` (README example) | Needs `query: ` / `passage: ` prefixes; repo ships ONNX incl. qint8 avx512 |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | `UNVERIFIED` | 384 (config; S13 table prints 768) | 512 position embeddings | Apache-2.0 | 58.94 / 46.57 / 93.67 | | built-in | Repo ships `model_qint8_arm64.onnx`. `UNVERIFIED:` effective `max_seq_length` |
| `BAAI/bge-m3` | about 0.6B (S14 Qwen table) | 1024 | 8192 | MIT | not evaluated in S13 | MMTEB 59.56, Retrieval 54.60 (leaderboard values quoted in the Qwen3 card) | `UNVERIFIED:` not found in the fastembed files checked | Dense + sparse + multi-vector in one model; heaviest of the three original candidates |
| `Alibaba-NLP/gte-multilingual-base` | 305M | 768 (card; S13 table prints 1024) | 8192 | Apache-2.0 | 64.49 / 57.51 / 97.98 | | `UNVERIFIED` | Requires `trust_remote_code=True`: runs repo code at load, a supply-chain concern |
| `Qwen/Qwen3-Embedding-0.6B` | 0.6B | up to 1024 (MRL 32 to 1024) | 32k | Apache-2.0 | not evaluated in S13 | MMTEB 64.33, Retrieval 64.64 (self-reported in card) | `UNVERIFIED` | Instruction prefix on queries; 28 layers, so `UNVERIFIED:` likely slow on CPU |

Reference ceiling, not a candidate: `multilingual-e5-large` tops TR-MTEB at 66.82 / 60.62 (S13 Table 2).

| Observation | Source |
|---|---|
| TR-MTEB's 11 retrieval datasets are Turkish (native or translated into Turkish, Table 8); none pairs a Turkish query with an English document. Bitext mining is the only cross-lingual signal, so Archive's own `cross_lingual` eval stays decisive | S13 Table 8 |
| Dim values printed in TR-MTEB Table 2 disagree with two model configs; trust the configs | S13, S14 |
| `UNVERIFIED:` CPU latency and win-arm64 install for every candidate; T-008 must measure (ADR-0004 criteria 3 and 4) | |

## 8. What it means for Archive

| Area | Meaning |
|---|---|
| Write path | Archive's verified-commit gate (ADR-0005) and supersede-never-overwrite (ADR-0003) are stricter than every system reviewed, and the field leader (Mem0) has moved toward ADD-only. Keep both |
| Temporal model | The one real gap is system-time end (F2) and how `valid_to` is set (F3). Fixable additively under R17 |
| Extraction | Relative-date resolution and predicate normalisation belong in the extractor prompt and schema (F4, F5) |
| Retrieval | The hybrid RRF design matches Graphiti and Mem0's newest algorithm (F6). Rerankers and LLM query expansion stay out of M1 |
| Evals | LongMemEval's taxonomy maps cleanly onto Archive's categories and adds two missing angles: assistant-said recall and multi-update chains |
| Benchmarks | Do not chase LoCoMo numbers (license, flaws, vendor disputes). LongMemEval_S is MIT and has retrieval labels, but is English-only |

## 9. Recommendations

| # | Tag | Recommendation | Reason | ADR |
|---|---|---|---|---|
| 1 | `adopt now` | Architect writes an ADR-0003 amendment: either add a nullable system-time end column (`expired_at`, set when a row is superseded or retracted, R17-safe) or define "known at t" as-of via the successor's `recorded_at`; and specify that superseding sets `old.valid_to = new.valid_from` | F2, F3; the demo goal "never return a stale fact as current" needs an exact as-of rule; DATA_MODEL change needs an ADR (R1) | ADR-0003 |
| 2 | `adopt now` | Extractor contract: resolve relative dates against the outcome/episode reference timestamp; default `valid_from` to that timestamp; emit canonical predicates from the `predicates` table so functional supersession fires | F4, F5; cheap prompt/schema work, no read-path cost | ADR-0005, ADR-0003, ADR-0008 |
| 3 | `adopt now` | T-006 seed suite covers every pattern in §6, each in TR, EN and mixed, including assistant-said recall, multi-update chains, late-arriving updates and false-premise abstention | F12, F18; prior art shows where systems fail silently | ADR-0007 |
| 4 | `revisit M2` | Run LongMemEval_S (MIT) as an external retrieval check scored on `answer_session_ids` (no reader LLM), and test MMR and fact-key expansion for episodic memories; cross-encoder only if the eval gain fits the 300 ms budget | F7, F10; English-only, so never a gate | ADR-0007 |
| 5 | `reject` | LLM-decided in-place UPDATE/DELETE, A-MEM memory evolution, LangMem profiles, Letta self-edited blocks, and extraction from every message | Lose history, no trust boundary; Mem0 itself moved to ADD-only (F1, F13, F15) | ADR-0003, ADR-0005 |

## 10. Unverified items

| Item |
|---|
| Mem0 April 2026 LoCoMo 92.5 / LongMemEval 94.4 (README only; managed platform; not reproduced) |
| Mem0's counter-correction of Zep's LoCoMo score (secondary sources only) |
| Zep's corrected 75.14% is vendor-reported and not reproduced |
| Letta MemFS and dreaming internals |
| fastembed support for `bge-m3`, `gte-multilingual-base`, `Qwen3-Embedding-0.6B` |
| Parameter count and effective `max_seq_length` of `paraphrase-multilingual-MiniLM-L12-v2` |
| CPU latency and win-arm64 installability of all embedder candidates |
