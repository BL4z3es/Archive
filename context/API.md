# API (contract)

Two surfaces, one semantics. The **library** (`archive`) is the source of truth; the **HTTP service** (`archive.api`) is a thin mapping of it. T-002 encodes the models and protocols below in `archive/contracts.py` and `archive/errors.py`; after that, R1 applies.

## 1. Library

```python
from archive import Archive

archive = await Archive.connect(settings)          # control-db pool, router, embedder registry
brain = await archive.for_person("person_123")     # TenantArchive; provisions on first use
```

### `TenantArchive`

| Method | Signature | Sync/async semantics |
|---|---|---|
| `log_episode` | `(EpisodeIn) -> EpisodeRef` | Immediate write |
| `commit` | `(VerifiedOutcome) -> CommitAccepted` | Enqueues job; idempotent on `outcome_id` |
| `commit_status` | `(job_id) -> CommitStatus` | Read |
| `job_status` | `(job_id) -> JobStatus` | Read; any job kind (added in T-002 for `GET /jobs/{job_id}`) |
| `recall` | `(RecallQuery) -> RecallResult` | Immediate read; if `task_id` set, also adds to that working set |
| `open_working_set` | `(WorkingSetOpen) -> WorkingSet` | Immediate |
| `add_to_working_set` | `(task_id, WorkingSetAdd) -> WorkingSet` | Immediate, evicts to budget |
| `get_working_set` | `(task_id) -> WorkingSet` | Read |
| `close_working_set` | `(task_id) -> None` | Immediate |
| `rehydrate` | `(RehydrateRequest) -> ContextPack` | Immediate read |
| `signal` | `(FeedbackSignalIn) -> SignalRef` | Immediate write |
| `consolidate` | `(ConsolidateRequest) -> JobRef` | Enqueues job |
| `latest_consolidation` | `() -> ConsolidationReport \| None` | Read |
| `forget` | `(ForgetRequest) -> JobRef` | Enqueues job; requires `confirmed=True` |
| `entity` | `(name_or_id) -> EntityView \| None` | Read (library only takes a name or an id; over HTTP see the entity routes) |
| `neighbors` | `(entity_id, depth=1, as_of=None) -> GraphView` | Read |
| `export_subgraph` | `(entity_ids, depth) -> GraphBundle` | Read (M2) |

### Models (pydantic v2; field names are the contract)

```python
class EpisodeIn(BaseModel):
    occurred_at: datetime
    source: Literal["voice","dashboard","whatsapp","email","calendar","news","scheduler","agent","tool","user"]
    actor: str                          # "user" | "axiom" | "agent:<id>" | "external:<name>"
    content: str
    task_id: str | None = None
    metadata: dict[str, Any] = {}

class Learning(BaseModel):
    statement: str                      # natural language
    kind: Literal["fact","procedure","preference","event"] = "fact"
    subject: str | None = None          # entity name, if known
    predicate: str | None = None
    object: str | None = None           # entity name or literal
    valid_from: datetime | None = None
    confidence: float = 0.8

class VerifiedOutcome(BaseModel):
    outcome_id: str                     # idempotency key, unique per outcome
    verified_by: Literal["tests_confirmations","adhoc_agent","harness_boss","user"]
    task_id: str | None = None
    agent_id: str | None = None
    occurred_at: datetime
    summary: str                        # what happened, becomes an episodic memory
    learnings: list[Learning] = []      # if empty, Extractor derives them from summary + episodes
    episode_ids: list[UUID] = []
    importance_hint: float | None = None

class CommitAccepted(BaseModel):
    job_id: UUID
    duplicate: bool                     # true if outcome_id was already committed

class CommitResult(BaseModel):
    outcome_id: str
    created_memory_ids: list[UUID]
    created_fact_ids: list[UUID]
    superseded_fact_ids: list[UUID]
    deduplicated: int
    conflicts: list[UUID]               # conflict_group ids
    redactions: int

class CommitStatus(BaseModel):
    job_id: UUID
    status: Literal["queued","running","done","failed"]
    result: CommitResult | None = None
    error: str | None = None

class RecallQuery(BaseModel):
    text: str
    k: int = 10
    kinds: list[Literal["episodic","semantic","procedural","summary"]] | None = None
    entities: list[str] = []            # names or ids to bias toward
    as_of: datetime | None = None
    token_budget: int | None = None
    task_id: str | None = None          # if set, results are added to this working set
    include_superseded: bool = False

class RecalledMemory(BaseModel):
    id: UUID
    kind: str
    text: str
    score: float
    valid_from: datetime
    valid_to: datetime | None
    entity_ids: list[UUID]
    why: dict[str, float]               # per-retriever ranks + multipliers, for debugging/evals

class RecallResult(BaseModel):
    memories: list[RecalledMemory]
    tokens: int
    latency_ms: float

class WorkingSetOpen(BaseModel):
    task_id: str
    goal: str = ""
    token_budget: int = 4000
    ttl_seconds: int = 86400
    parent_task_id: str | None = None

class WorkingSetAdd(BaseModel):
    memory_id: UUID | None = None
    inline_text: str | None = None      # exactly one of memory_id / inline_text
    pinned: bool = False
    score: float = 0.0

class WorkingSet(BaseModel):
    task_id: str
    goal: str
    state: dict[str, Any]
    token_budget: int
    tokens_used: int
    items: list["WorkingSetItem"]

class RehydrateRequest(BaseModel):
    task_id: str
    token_budget: int
    format: Literal["text","json"] = "text"
    recall_query: str | None = None     # defaults to the working set goal

class ContextPack(BaseModel):
    task_id: str
    format: str
    content: str                        # deterministic
    sections: dict[str, int]            # section -> tokens
    tokens: int
    source_ids: list[UUID]

class FeedbackSignalIn(BaseModel):
    kind: Literal["correction","override","re_ask","ignored_scheduled_task","explicit_positive","explicit_negative"]
    occurred_at: datetime
    task_id: str | None = None
    memory_ids: list[UUID] = []
    payload: dict[str, Any] = {}

class ForgetRequest(BaseModel):
    memory_ids: list[UUID] = []
    entity_ids: list[UUID] = []         # forgets the entity, its facts, and memories that only reference it
    text_match: str | None = None
    confirmed: bool                     # must be True; Authorization Gate confirmed with the user
```

### Models API.md references but did not spell out (added in T-002)

Encoded in `archive/contracts.py` with the models above; frozen with them (R1). Inputs forbid unknown fields and read naive datetimes as UTC; outputs ignore unknown fields; `ExtractedEntity` and `ExtractionResult` ignore unknown fields (LLM output).

Value constraints encoded beyond the sketches above: `Learning.confidence` and `VerifiedOutcome.importance_hint` in 0..1; `VerifiedOutcome.outcome_id`, `WorkingSetOpen.task_id`, `ExtractedEntity.name` non-empty; `RecallQuery.k` 1..100; `RecallQuery.token_budget`, `WorkingSetOpen.token_budget`, `WorkingSetOpen.ttl_seconds`, `RehydrateRequest.token_budget` > 0; `ForgetRequest` needs a non-blank selector (`confirmed` is checked by `forget`, which raises `NotConfirmed`).

| Model | Fields |
|---|---|
| `EpisodeRef` | `id: UUID`, `recorded_at: datetime` |
| `JobRef` | `job_id: UUID`, `kind: commit\|consolidate\|reembed\|forget`, `status: queued\|running\|done\|failed = queued`, `duplicate: bool = False` |
| `JobStatus` | `job_id`, `kind`, `status`, `attempts: int`, `result: dict \| None`, `error: str \| None` |
| `WorkingSetItem` | `id: UUID`, `memory_id: UUID \| None`, `inline_text: str \| None`, `text: str` (memory text or note), `pinned: bool`, `score: float`, `tokens: int`, `added_at: datetime`, `inherited_from: str \| None` (parent task id, for a parent's pinned item) |
| `SignalRef` | `id: UUID`, `warnings: list[str]` (e.g. unknown memory ids, ignored) |
| `ConsolidateRequest` | `window_from: datetime \| None` (default: previous run's `window_to`, else 24 h ago), `window_to: datetime \| None` (default: now) |
| `ConsolidationReport` | `run_id: UUID`, `started_at`, `finished_at \| None`, `window_from`, `window_to`, `stats: dict`, `report: str` |
| `FactView` | `id`, `subject_id`, `predicate`, `object_id \| None`, `object_value \| None`, `statement`, `confidence`, `valid_from`, `valid_to \| None`, `recorded_at`, `status`, `conflict_group \| None` |
| `EntityView` | `id`, `kind`, `canonical_name`, `aliases`, `summary`, `attributes`, `importance`, `merged_into \| None`, `facts: list[FactView]` (current facts with this subject) |
| `GraphView` | `root_id`, `depth`, `as_of \| None`, `entities: list[EntityView]` (facts empty), `facts: list[FactView]` (the edges) |
| `ProvenanceSummary` | `id`, `source_kind`, `verified_by`, `outcome_id`, `task_id`, `agent_id`, `extractor_model`, `episode_count: int`, `created_at` |
| `GraphBundle` | `format = "archive.graphbundle"`, `version: int = 1`, `exported_at`, `root_entity_ids`, `depth`, `entities`, `facts`, `provenance: list[ProvenanceSummary]` (never episode text) |
| `ExtractedEntity` | `name` (original language and spelling), `kind: person\|org\|place\|project\|thing\|concept\|event\|self = thing`, `aliases`, `summary` |
| `ExtractionResult` | `entities: list[ExtractedEntity]`, `learnings: list[Learning]` (facts, procedures, preferences, events), `model_id: str \| None` |
| `OutboxEvent` | `id: int`, `type: str`, `payload: dict` (ids and counts only, I8), `created_at` |

### Facade (`archive/core.py`)

`TenantArchive` has `person_id`, `pool`, `settings`, `embedder`, `extractor`, `counter`. Each method calls `archive.<module>.<function>(tenant, ...)` as listed in `core.IMPLEMENTATIONS`, and raises `NotImplementedError("T-XXX")` while that task has not landed (HTTP: 501). `rehydrate(request, counter=None)` uses `counter`, else `tenant.counter`, else the default (T-014). `Archive.connect(settings, *, embedder=None, extractor=None, counter=None)` uses `archive.tenancy.router.TenantRouter(settings)` (`open`, `pool`, `close`), and `archive.embed.load` / `archive.extract.load` / `archive.tokens.CharEstimateCounter` when present.

### Protocols (pluggable)

```python
class Embedder(Protocol):
    embedder_id: str
    dim: int
    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...

class Extractor(Protocol):
    model_id: str
    async def extract(self, summary: str, episodes: list[str], known_entities: list[str]) -> ExtractionResult: ...

class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...

class EventSink(Protocol):              # outbox dispatcher target
    async def deliver(self, events: list[OutboxEvent]) -> None: ...
```

### Errors (`archive.errors`)

| Exception | HTTP | When |
|---|---|---|
| `ArchiveError` | 500 | Base |
| `TenantNotFound` | 404 | Person not provisioned and auto-provision disabled |
| `TenantUnavailable` | 503 | Tenant status not `active` |
| `ValidationFailed` | 422 | Contract violation |
| `NotConfirmed` | 409 | `forget` without `confirmed=True` |
| `WorkingSetNotFound` | 404 | Unknown/closed task |
| `BudgetExceeded` | 413 | Pinned items alone exceed token budget |
| `JobNotFound` | 404 | Unknown job id, or not a commit job for `commit_status` (code `job_not_found`; defined in `archive.errors` since T-027, still importable from `archive.commit.service`) |
| `EmbedderMismatch` | 500 | Query/document vectors from different embedders |

## 2. HTTP (`/v1`, JSON, loopback only `127.0.0.1:8795`, service-token auth via `Authorization: Bearer` on every route except `/v1/health`)

| Method | Path | Body → Response |
|---|---|---|
| `GET` | `/v1/health` | → `{status, db, embedder_id, commit}`. **No auth** (easy-deploy and Remote Manager probe it on loopback); returns no memory content and no person ids |
| `POST` | `/v1/persons/{pid}/episodes` | `EpisodeIn` → `201 EpisodeRef` |
| `POST` | `/v1/persons/{pid}/outcomes` | `VerifiedOutcome` → `202 CommitAccepted` |
| `GET` | `/v1/persons/{pid}/jobs/{job_id}` | → `CommitStatus` for a commit job, `JobStatus` for any other kind |
| `POST` | `/v1/persons/{pid}/recall` | `RecallQuery` → `RecallResult` |
| `POST` | `/v1/persons/{pid}/working-sets` | `WorkingSetOpen` → `201 WorkingSet` |
| `GET` | `/v1/persons/{pid}/working-sets/{task_id}` | → `WorkingSet` |
| `POST` | `/v1/persons/{pid}/working-sets/{task_id}/items` | `WorkingSetAdd` → `WorkingSet` |
| `DELETE` | `/v1/persons/{pid}/working-sets/{task_id}` | → `204` |
| `POST` | `/v1/persons/{pid}/rehydrate` | `RehydrateRequest` → `ContextPack` |
| `POST` | `/v1/persons/{pid}/signals` | `FeedbackSignalIn` → `201 SignalRef` |
| `POST` | `/v1/persons/{pid}/consolidate` | `ConsolidateRequest` → `202 JobRef` |
| `GET` | `/v1/persons/{pid}/consolidation/latest` | → `ConsolidationReport` |
| `POST` | `/v1/persons/{pid}/forget` | `ForgetRequest` → `202 JobRef` |
| `GET` | `/v1/persons/{pid}/entities?name=` | → `EntityView` for the entity with that name or alias (`404 not_found` if none; `name` is required) |
| `GET` | `/v1/persons/{pid}/entities/{id}` | → `EntityView`; ids only: a value that is not a UUID answers `422 validation_failed` pointing to `?name=` |
| `GET` | `/v1/persons/{pid}/entities/{id}/neighbors?depth=&as_of=` | → `GraphView` |
| `GET` | `/v1/admin/policy` | → `{policy: [{key, value, default, is_default, kind, description}]}` |
| `PUT` | `/v1/admin/policy/{key}` | `{value, reason}` → `{key, old, new, changed}`; recorded with `changed_by = "api"`; `422` for an unknown key, a wrong type or an empty reason |

The service runs a worker loop for `jobs` in-process by default (`ARCHIVE_WORKERS=N`) and can run workers as a separate process (`python -m archive.worker`).

### Runtime rules (policy, ADR-0011)

Every limit and switch below is a policy key (`archive/policy/registry.py`), stored in the control database, read with a cache of `ARCHIVE_POLICY_CACHE_SECONDS` (default 30), changed while Archive runs and audited in `policy_history`. A change takes effect within the cache time, with no restart. The owner chose no hardcoded floors: a change can switch a safeguard off. An invalid change (unknown key, wrong type, no reason) is refused with `422`. Change a key with `python -m archive.ops policy set <key> <json> --reason "..."` or `PUT /v1/admin/policy/{key}`; `policy list` is also an RM action.

Enforced at the HTTP layer (the library does not apply the size and id limits). Every violation answers `422 validation_failed` with a message that names the key and the limit and never echoes the input, before any database is created.

| Key | Default | Rule |
|---|---|---|
| `limits.episode_content_chars` | 65536 | `EpisodeIn.content` length |
| `limits.outcome_summary_chars` | 65536 | `VerifiedOutcome.summary` length |
| `limits.recall_text_chars` | 2048 | `RecallQuery.text` length |
| `limits.recall_words` | 64 | `RecallQuery.text` whitespace-separated words |
| `limits.token_budget_max` | 200000 | `token_budget` of recall, working-set open and rehydrate |
| `limits.ttl_seconds_max` | 2592000 | `WorkingSetOpen.ttl_seconds` |
| `limits.scrub_window_chars` | 65536 | the scrubber's window (`MAX_SCRUB_CHARS` is the fallback while the store has not loaded a row) |
| `ids.forbidden_task_id_chars` | `["/"]` | a `task_id` (or `parent_task_id`) containing any of these is refused, in bodies and in `/working-sets/{task_id}` paths |
| `ids.forbidden_task_ids` | `[".", ".."]` | these task ids are refused |
| `forget.min_chars` | 3 | shortest folded `text_match` |
| `forget.whole_words` | `true` | `text_match` matches whole words; `false` matches substrings |
| `forget.stopwords` | about 40 Turkish and English common words | a `text_match` made only of these (after folding) is refused |
| `forget.max_memories_per_text_match` | 200 | a `text_match` hitting more memories than this is refused, naming the count; checked when the forget is accepted (`422`) and again when the job runs (job `failed`, nothing deleted) |
| `tenancy.reads_provision` | `false` | whether a read may create a person's database (below) |

**Unknown person on a read.** With `tenancy.reads_provision` off, these answer `404 tenant_not_found` for a person without a database and create nothing: `GET` jobs, working sets, consolidation, entities and neighbors, `POST /recall`, `POST /rehydrate`, and `POST .../working-sets/{task_id}/items` and `DELETE .../working-sets/{task_id}` (they need an existing set). Writes still provision on first use: episodes, outcomes, signals, `POST /working-sets`, consolidate, forget. The library's `for_person` is unchanged and still provisions.
