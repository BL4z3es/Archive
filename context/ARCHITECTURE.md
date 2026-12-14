# ARCHITECTURE (research PoC phase, ADR-0010)

## 1. Modules

| Module | Owns | Task |
|---|---|---|
| `archive/contracts.py`, `errors.py` | Types and protocols (frozen) | T-101 |
| `archive/casefold.py`, `tokens.py` | Turkish-aware folding, token counting | T-101 |
| `archive/embed/` | `HashingEmbedder` (T-101), `Model2VecEmbedder` (T-102), `GemmaEmbedder` (default, T-124), `get_embedder` | T-101, T-102, T-124 |
| `archive/ltm/` | `InMemoryLTM` reference (T-101), `SQLiteLTM` persistent (T-102) | T-101, T-102 |
| `archive/stm/` | `ShortTermMemory` | T-103 |
| `archive/limbo/` | `Limbo`: preload, refocus, pins, render | T-103 |
| `archive/context/budget.py`, `render.py` | Budget from model window; canonical node rendering | T-101 |
| `archive/context/assembler.py`, `tools.py` | `ContextPack` assembly; LTM tool specs + dispatcher | T-103 |
| `archive/core.py`, `archive/__main__.py` | `MemorySystem` facade; CLI demo | T-106 |
| `archive/llm/` | Optional OpenAI-compatible client + tool loop | T-106 |
| `archive/service/` | Daemon, sessions, agent tools, client, MCP connector, Claude Code hooks (ADR-0018) | T-126, T-127 |
| `archive/code/` | Code memos: Python indexer, agent-written memos (ADR-0018) | T-126 |
| `archive/integrations/`, `plugins/` | Hermes and OpenClaw adapters; Claude Code plugin (ADR-0018) | T-127, T-128 |
| `evals/bench/`, `evals/conditions/`, `evals/metrics.py`, `evals/run.py` | TaskWorld, baselines, metrics, runner, reports | T-104 |
| `evals/public/` | LongMemEval and LoCoMo adapters | T-105 |
| `evals/conditions/limbo.py` | Limbo + ablations as eval conditions | T-106 |

```mermaid
flowchart TB
  CORE["core.MemorySystem"] --> STM["stm.ShortTermMemory"]
  CORE --> LIMBO["limbo.Limbo"]
  CORE --> ASM["context.assembler"]
  CORE --> TOOLS["context.tools.LTMTools"]
  CORE --> BUD["context.budget"]
  LIMBO --> LTM["LongTermStore\n(SQLiteLTM | InMemoryLTM)"]
  LIMBO --> EMB["Embedder"]
  LIMBO --> RND["context.render"]
  TOOLS --> LTM
  TOOLS --> EMB
  EVAL["evals.run"] --> COND["conditions: baselines, limbo, ablations"]
  COND --> LTM
  COND --> RND
```

## 2. Limbo preload algorithm (reference; implement exactly)

Inputs: `ShortTermMemory` (task, steps, focused step), `budget` (tokens), `LimboConfig` C, store, embedder, token counter.

Archived `task` nodes are history: preload never seeds, traverses or loads them (they link to everything a past task used, so they would carry the old task back in). They stay reachable through the tools and can be pinned explicitly.

### 2.1 Queries

| Query | Text | Weight `w` |
|---|---|---|
| `task` | `task.title + "\n" + task.instruction` | 1.0 |
| `focus` | focused step text (if any) | `C.focus_boost` |
| `step` | each other open step (`todo`, `doing`, `blocked`), first 5 in plan order | 0.5 |

All query texts are embedded in one call, with the embedder's query mode when it has one (`embed_queries`, ADR-0017). Done steps are not queries.

Two-stage mode (optional, off by default, ADR-0017): with a `reranker`, the scored candidates plus the first backfill batch are re-ordered by the reranker's weighted cosine to the queries (max over queries, weights as above) before packing, and all of that pool is packable (no `min_score` cut).

### 2.2 Candidate scores

For a node `n` with vector `v_n` (0 if none):

| Component | Definition |
|---|---|
| `sim(n)` | `max_i w_i * max(0, cos(q_i, v_n))` |
| `txt(n)` | `text_search(task text + " " + focus text, C.text_seed_k)` score divided by the top hit's score, else 0. Only if `C.use_text`. |
| `ref(n)` | 1 if `n` is in `task.refs` or any open step's `refs`, else 0 |
| `act(n)` | Activation from 2.3 and 2.4 |
| **`score(n)`** | `C.w_sim*sim + C.w_graph*act + C.w_text*txt + ref` |

### 2.3 Seeds and spreading activation

1. Seeds: `ref` nodes (activation 1.0, reason `ref`); for each query `store.knn(q_i, C.seed_k)` hits (activation `w_i*cos`, reason `knn:<query>`); text hits (activation `txt`, reason `text`). A node's seed activation is the max over its sources. Seeds have `hops = 0`.
2. If `C.use_graph`: for `h = 1 .. C.max_hops`, for each node `u` whose activation was set or raised in the previous round (sorted by id), for each current edge of `u` (both directions) to neighbour `x`:
   `a = act(u) * edge.weight * C.hop_decay / sqrt(max(1, degree(u)))`.
   If `a > act(x)`: `act(x) = a`, add reason `edge:<relation>:<u>`, and `hops(x) = h` if `x` had no hops yet.
   The square-root degree term stops hubs (e.g. "Python") from flooding Limbo.
3. If `C.use_expand`: take the top `C.expand_top` candidates by `score` (ties by id). For each `u`, `store.knn(v_u, C.expand_k, exclude=[u])`. For each hit `m` with cosine `c > 0`:
   `a = max(act(u), sim(u)) * c * C.expand_decay`. If `a > act(m)`: `act(m) = a`, reason `near:<u>`, `hops(m) = hops(u) + 1` if unset.
   This is how "the node currently in use pulls in its nearest embeddings".
4. Recompute `score` for every candidate (sim is computed for graph-reached nodes too).

### 2.4 Packing

1. Drop candidates with `score < C.min_score`. Order: pinned first (in pin order), then `score` descending, ties by id.
2. `prefer` = ids of all kept candidates. Relation lines follow `C.relations` (ADR-0013):
   - `"always"` (v1, v2; "force links"): each block = `render_node(node, node_relations(store, id, 4, prefer))` while packing.
   - `"never"`: each block = `render_node(node)` (header and text only).
   - `"auto"` (default, v3; "links only if room"): pack with `"never"` blocks, then walk the loaded entries in pack order and swap in the block with relations whenever the swap still fits the budget. Links never displace a node, so `"auto"` loads exactly the `"never"` set.

   `entry.tokens = counter.count(block + "\n")` of the final block.
   Header references follow `C.ids` (ADR-0014): `"short"` (default, v4) renders `(#n)`, a per-task alias assigned in pack order, committed only when the node is packed, kept across `refocus` and `pin`, reset by `preload`; `Limbo.resolve` and the tools map it back to the node id. `"full"` (v1-v3) renders `(id=<node id>)`.
3. First-fit greedy: walk the order, add a block if `used + tokens <= budget`, otherwise skip it and keep walking (a smaller block later may still fit). Pins come first in the walk, so they win any contest for space; a pin that does not fit at all stays pinned but is not loaded (and is listed in `evicted` if it was loaded before).
4. v2 (ADR-0011): if `C.backfill_k > 0`, the walk continues after the scored candidates through the top `backfill_k` nodes of a hybrid ranking (RRF of kNN for every query and full text on task plus focus), skipping nodes already ranked, with the same `prefer` set. Backfill only uses budget the scored candidates left, so v1 entries never change.
5. `render()` = blocks joined by `"\n"` in pack order. Invariant: `counter.count(render()) <= budget` for `CharTokenCounter`.
6. Log `AccessReason.PRELOAD` for loaded ids (preload: all; refocus: only ids not loaded before), with the task id.

### 2.5 Refocus, pins, clear

| Operation | Behaviour |
|---|---|
| `preload(stm, budget)` | `clear()`, then 2.1 to 2.4. Requires `stm.task` (else `NoActiveTask`). |
| `refocus(stm, budget)` | 2.1 to 2.4 without clearing pins; `evicted` = previously loaded ids no longer loaded |
| `pin(node_id)` | Mark as pinned (must exist, else `NotFound`); takes effect at the next pack, which `pin` triggers with the last budget |
| `clear()` | Empty entries, pins, task id. Called on every task change (R5). |

## 3. Context assembly

```
## Short-term memory (current task)
<stm.render()>

## Limbo (preloaded long-term knowledge for this task)
Long-term memory holds more; use the ltm_* tools to search it.
<limbo.render()>
```

`stm_tokens` passed to `compute_budget` = tokens of everything above except the Limbo body (headers + note included). `ContextPack.tokens = counter.count(text)`.

## 4. LTM tools (model-facing)

| Tool | Args | Does | Logs |
|---|---|---|---|
| `ltm_search` | `query`, `k=5`, `kinds?` | Hybrid: `knn(embed(query), 2k)` + `text_search(query, 2k)`, fused by reciprocal rank (k=60), top k rendered | `SEARCH` |
| `ltm_node` | `node_id` | Node + up to 8 relations + version count + last access | `READ` |
| `ltm_history` | `node_id` | All versions + last 20 access events (historical references) | `READ` |
| `ltm_episodes` | `query?`, `task_id?`, `limit=10` | Raw chat search or a task's chat log | none |
| `limbo_pin` | `node_id` | Pin a node into Limbo | via preload |

Specs are OpenAI function-calling JSON; dispatch returns strings and never raises on bad model input (returns `error: ...`).

## 5. Facade lifecycle (`core.MemorySystem`)

```mermaid
sequenceDiagram
  participant A as Agent / caller
  participant M as MemorySystem
  participant S as STM
  participant L as Limbo
  participant T as LTM
  A->>M: start_task(title, instruction, steps)
  M->>T: archive previous task (optional TASK node)
  M->>S: start(task, steps)
  M->>L: clear()
  M->>M: budget = compute_budget(profile, tokens(STM frame))
  M->>L: preload(S, budget.limbo_tokens)
  L->>T: knn, text_search, edges_of, log_access(PRELOAD)
  A->>M: focus(step_id)
  M->>L: refocus(S, budget)
  A->>M: context()
  M-->>A: ContextPack (STM + Limbo, within window)
  A->>M: tools.call("ltm_search", {...})
  M->>T: search, log_access(SEARCH)
```

## 6. Evaluation architecture

See `evals/README.md`. Runner builds a fresh store per (world, condition), computes the same budget for every condition from the window sweep, walks tasks and steps in order, scores each load against gold.

## 7. Service: Archive for many agents (ADR-0018)

```mermaid
flowchart LR
  CC["Claude Code hooks\n(archive hook)"] --> D
  MCP["MCP hosts\n(archive mcp, stdio)"] --> D
  PY["Python agents\n(ArchiveClient)"] --> D
  D["daemon: 127.0.0.1 HTTP\nbearer token"] --> W["one worker thread"]
  W --> REG["SessionRegistry:\none MemorySystem per session"]
  REG --> LTM["SQLiteLTM\nARCHIVE_HOME/memory.sqlite3"]
  REG --> EMB["Embedder (gemma)"]
```

- One daemon per user, started by the first client; an OS file lock stops a second one. The HTTP server answers health while the model loads.
- All store and embedder work runs on one worker thread, in arrival order. A long `code_index` delays every other call until it ends.
- Each session has its own STM and Limbo; all share the graph. In Claude Code a session is one conversation, and each subagent has its own (the PreToolUse hook tags tool calls with the conversation and agent id). STM, pins and the shown-node set are saved after each change and restored after a restart.
- Hosts that inject context every turn (Claude Code) get STM only when it changed and each Limbo node once per task, within `max_chars` (Claude Code: 10,000 characters).
- Without an active task, a prompt gets a recall (long-term search with the prompt, cosine thresholds) instead of Limbo. Agents rarely start tasks on their own (ADR-0018 amendment).
- Claude Code: if a turn edited files and saved no memory, the Stop hook asks once for memory writes.
- `code_index` parses on the request thread and queues store work in steps, so other agents' calls interleave.
- Retrieval (Limbo preload, refocus, packing, search) is the library code of §2 to §5, unchanged.
