# API (contract, research PoC phase)

Library only (HTTP parked, ADR-0010). Types are in `archive/contracts.py`. Behaviour of Limbo is specified in `ARCHITECTURE.md` §2.

## 1. Long-term store

`LongTermStore` protocol in `contracts.py`; executable spec `tests/contract/test_ltm_contract.py`.

| Class | Constructor |
|---|---|
| `archive.ltm.InMemoryLTM` | `InMemoryLTM(embedder_id: str, clock: Clock = utcnow)` |
| `archive.ltm.sqlite_store.SQLiteLTM` | `SQLiteLTM(path: str \| os.PathLike, embedder_id: str, clock: Clock = utcnow)`; `":memory:"` allowed |

## 2. Embedders

| Name | Class | `embedder_id` |
|---|---|---|
| `gemma` (default, ADR-0017) | `archive.embed.gemma.GemmaEmbedder(model_dir=None, *, batch_size=16, threads=None)` | `embeddinggemma-300m@5090578:768` |
| `hashing` | `archive.embed.HashingEmbedder(dim=256)` | `hashing@v1:256` |
| `model2vec` | `archive.embed.model2vec.Model2VecEmbedder(model="minishlab/potion-multilingual-128M")` | `model2vec@<model>:<dim>` |

`get_embedder(name=DEFAULT_EMBEDDER, **kwargs)`, `DEFAULT_EMBEDDER = "gemma"`. `embed(texts)` returns float32 `(n, dim)`, rows L2-normalised, `embed([])` returns shape `(0, dim)`. Optional `embed_query(texts)` (same shape) encodes search text; `embed_queries(embedder, texts)` uses it when present, else `embed` (ADR-0017).

## 3. Short-term memory: `archive.stm.ShortTermMemory`

```python
class ShortTermMemory:
    def __init__(self, clock: Clock = utcnow) -> None
    task: Task | None                        # property
    steps: list[Step]                        # property, plan order, copies
    reasoning: list[str]                     # property, copies
    notes: list[str]                         # property, copies
    def start(self, task: Task, steps: Sequence[Step] = ()) -> Task | None
        # replace everything (steps, focus, reasoning, notes); set task.created_at if None;
        # return the previous task. Duplicate step ids -> DuplicateId.
    def add_step(self, text: str, refs: Sequence[str] = (), step_id: str | None = None,
                 position: int | None = None) -> Step      # NoActiveTask if no task; id default "s<n>"
    def set_status(self, step_id: str, status: StepStatus) -> Step          # NotFound
    def move_step(self, step_id: str, position: int) -> None                # NotFound
    def focus(self, step_id: str | None) -> Step | None
        # set focus (None clears); a TODO step becomes DOING; NotFound
    def focused(self) -> Step | None
    def open_steps(self) -> list[Step]       # status != DONE, plan order
    def add_reasoning(self, text: str) -> None
    def add_note(self, text: str) -> None
    def render(self, max_reasoning: int = 20) -> str   # deterministic, see below
    def snapshot(self) -> dict               # JSON-serialisable
```

`render()` format (empty sections omitted, `NoActiveTask` if no task):

```
Task: <title> (id=<task id>)
Instruction: <instruction>
Plan:
  1. [done] <text> (id=s1)
  2. [doing] <text> (id=s2) <- focus
Reasoning (last 20 of 31):
  - <text>
Notes:
  - <text>
```

## 4. Limbo: `archive.limbo.Limbo`

```python
class Limbo:
    def __init__(self, store: LongTermStore, embedder: Embedder,
                 counter: TokenCounter = DEFAULT_COUNTER, config: LimboConfig = LimboConfig(),
                 *, reranker: Embedder | None = None) -> None   # reranker: two-stage mode, ADR-0017
    entries: tuple[LimboEntry, ...]          # property, render order
    node_ids: tuple[str, ...]                # property
    used_tokens: int                         # property
    task_id: str | None                      # property
    pinned: tuple[str, ...]                  # property
    def clear(self) -> None
    def preload(self, stm: ShortTermMemory, budget_tokens: int) -> PreloadReport
    def refocus(self, stm: ShortTermMemory, budget_tokens: int) -> PreloadReport
    def pin(self, node_id: str) -> PreloadReport    # repacks with the last stm and budget
    def unpin(self, node_id: str) -> None
    def candidates(self, stm: ShortTermMemory) -> list[LimboEntry]   # scored, unpacked, for evals/debug
    def render(self) -> str
```

Embedder/store mismatch (`store.embedder_id != embedder.embedder_id`) raises `EmbedderMismatch` in `__init__`.

## 5. Context: `archive.context`

```python
# budget.py (T-101)
compute_budget(profile: ModelProfile, stm_tokens: int) -> ContextBudget
profile_for_window(context_window: int) -> ModelProfile
PROFILES: dict[str, ModelProfile]          # tiny-4k, small-8k, mid-32k, large-128k

# render.py (T-101)
render_node(node: Node, relations: Sequence[Relation] = ()) -> str
node_relations(store, node_id, max_relations=4, prefer=()) -> list[Relation]

# assembler.py (T-103)
STM_HEADER: str; LIMBO_HEADER: str; LIMBO_NOTE: str
frame_tokens(stm_text: str, counter: TokenCounter) -> int     # stm_tokens for compute_budget
assemble(stm_text: str, limbo_text: str, limbo_ids: Sequence[str],
         budget: ContextBudget, counter: TokenCounter) -> ContextPack

# tools.py (T-103)
TOOL_SPECS: list[dict]                     # OpenAI function-calling format
class LTMTools:
    def __init__(self, store, embedder, counter=DEFAULT_COUNTER, limbo: Limbo | None = None,
                 task_id: Callable[[], str | None] = lambda: None) -> None
    specs: list[dict]                      # property; omits limbo_pin when limbo is None
    def call(self, name: str, arguments: dict | str) -> str   # never raises on bad input
    def search(self, query: str, k: int = 5, kinds: Sequence[NodeKind] | None = None) -> list[ScoredId]
```

## 6. Facade: `archive.core.MemorySystem` (T-106)

```python
class MemorySystem:
    @classmethod
    def open(cls, path: str | None = None, embedder: str | Embedder = DEFAULT_EMBEDDER,
             profile: str | ModelProfile = "small-8k", *, limbo_config: LimboConfig = LimboConfig(),
             counter: TokenCounter = DEFAULT_COUNTER, clock: Clock = utcnow,
             archive_tasks: bool = True,
             rerank: str | Embedder | None = None) -> "MemorySystem"  # path None -> InMemoryLTM
    store; stm; limbo; tools; embedder; profile              # attributes
    # long-term writes (embed automatically)
    def remember(self, label, text="", kind=NodeKind.CONCEPT, *, node_id=None, lang="und", attrs=None) -> Node
    def relate(self, src, relation, dst, weight=1.0, *, edge_id=None) -> Edge
    def revise(self, node_id, *, label=None, text=None, attrs=None) -> Node
    def log(self, role, content, *, mentions=(), task_id=<current>) -> Episode
    # task lifecycle
    def start_task(self, title, instruction="", *, steps=(), refs=(), task_id=None) -> PreloadReport
    def add_step(self, text, *, refs=(), position=None) -> Step
    def focus(self, step_id) -> PreloadReport
    def complete(self, step_id) -> PreloadReport
    def think(self, text) -> None            # reasoning chain
    def note(self, text) -> None
    def set_profile(self, profile) -> PreloadReport          # model switch: rebudget + repack
    def context(self) -> ContextPack         # rebudgets; repacks Limbo if it no longer fits
    def close(self) -> None
```
