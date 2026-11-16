# CONTEXT: what Archive is (research PoC phase, ADR-0010)

## Purpose

Archive is a proof-of-concept memory system for LLM agents, built for a research paper and a TÜBİTAK 2204-A project. It is **not** Axiom-AGI's production backbone in this phase.

**The question it answers:** at a fixed context-window budget, does loading a task-scoped "Limbo" (preloaded from a long-term graph by embedding neighbourhood and graph relations, cleared on task change) put more of the needed knowledge in front of the model, with less stale material, than the usual alternatives (chat-history window, vector RAG, keyword/graph retrieval)?

**The end goal:** benchmark scores that show the system is worth using, measured fairly and reproducibly.

## The three tiers

```mermaid
flowchart LR
  subgraph CW["Model context window (size = ModelProfile.context_window)"]
    STM["Short-term memory\ntask, plan, ordered steps,\nreasoning chain, notes"]
    LIMBO["Limbo\nskills, terms, memories\nfor this task"]
  end
  subgraph LTM["Long-term memory (SQLite)"]
    G["Graph: nodes + word edges\n(one embedding per node)"]
    EP["Episodes: every chat message"]
    VER["Node versions"]
    ACC["Access log: every read"]
  end
  STM -- "task text, focused step" --> PRE["Preloader\nkNN seeds + spreading activation\n+ embedding expansion"]
  G --> PRE
  PRE -- "packed to budget" --> LIMBO
  CW -. "ltm_search / ltm_node / ltm_history tools" .-> LTM
  PRE -- "log PRELOAD" --> ACC
```

| Tier | Holds | Lifetime | In context window |
|---|---|---|---|
| STM | Current task: instruction, plan, ordered to-dos with status, focused step, reasoning chain, notes | One task | Always, in full |
| Limbo | Long-term nodes (skills = how-to, concepts/terms, entities, facts, memories) relevant to the current task and focused step | Cleared on task change; repacked on focus change | Always, up to its budget |
| LTM | Everything: graph, embeddings, chats, versions, access history | Forever | Only via tool calls |

### Lifecycle

| Event | What happens |
|---|---|
| `start_task` (task change) | STM replaced; Limbo cleared; budget recomputed from the model window and STM size; Limbo preloaded; loaded nodes logged as read |
| `focus(step)` | Limbo repacked with the focused step as a boosted query; pinned nodes kept; evictions reported |
| STM grows (reasoning, notes) | Budget recomputed; Limbo repacked if it no longer fits |
| Model calls `ltm_search` etc. | LTM searched (hybrid vector + text); results logged as read; model may `limbo_pin` a result |
| Any message | Stored as an episode (never deleted) |

### How the window size steers Limbo

`archive/context/budget.py`: `limbo = window - output_reserve - system - tools - STM - dialogue_share x available`. A 4k model gets only the highest-scoring nodes; a 128k model gets a wide neighbourhood. The evals sweep window sizes to show how each method uses extra room.

## Scope

### In scope
- STM, Limbo (preloader, packer, refocus, pins), LTM (SQLite store, versions, access log, episodes), embedders, context assembly, LTM tools.
- `MemorySystem` facade (`archive/core.py`) and a CLI demo.
- Evals: TaskWorld (synthetic, controlled, bilingual TR/EN), LongMemEval and LoCoMo adapters (retrieval level), baselines, ablations, window sweep, bootstrap CIs, generated reports.
- Optional: OpenAI-compatible LLM client for an end-to-end QA eval when an endpoint is configured.

### Non-goals in this phase
- Multi-tenant hosting, HTTP service, deploy wiring, audit log, secret vault.
- LLM-based graph extraction as a required step (graphs come from the benchmark or from explicit `remember`/`relate` calls; heuristic graph building for public chat benchmarks).
- Writing the paper or the 2204-A report. Archive produces code, data and factual eval reports; the author writes the research text.

## Prior art the work must position against

`context/research/prior-art.md` (T-108). At minimum: MemGPT/Letta (tiered main/archival memory), Generative Agents (recency/importance/relevance retrieval), HippoRAG (knowledge graph + personalised PageRank), Zep/Graphiti (temporal knowledge graph), Mem0, A-MEM, ACT-R spreading activation, CoALA (taxonomy), LongMemEval and LoCoMo (benchmarks).
