# API (contract, research PoC phase)

Library only (HTTP parked, ADR-0010). Types are in `archive/contracts.py`. Behaviour of Limbo is specified in `ARCHITECTURE.md` §2.

## 1. Long-term store

`LongTermStore` protocol in `contracts.py`; executable spec `tests/contract/test_ltm_contract.py`.

| Class | Constructor |
|---|---|
| `archive.ltm.InMemoryLTM` | `InMemoryLTM(embedder_id: str, clock: Clock = utcnow)` |
| `archive.ltm.sqlite_store.SQLiteLTM` | `SQLiteLTM(path: str \| os.PathLike, embedder_id: str, clock: Clock = utcnow, *, text_rank="fts5", bm25_k1=1.2, bm25_b=0.75, user="", lock_timeout=10.0)`; `":memory:"` allowed. Threads and processes may share a file (ADR-0023) |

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
    def block(self, node_id: str) -> str | None   # rendered block of a loaded node (ADR-0018)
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
    def archive_task(self) -> str | None     # write or revise the task node, link `used`; task stays (ADR-0018)
    def end_task(self) -> str | None         # archive task (if archive_tasks), clear STM + Limbo (ADR-0018)
    def set_profile(self, profile) -> PreloadReport          # model switch: rebudget + repack
    def context(self) -> ContextPack         # rebudgets; repacks Limbo if it no longer fits
    def close(self) -> None
```

## 6b. Conversation library: `archive.vb5.Archive` (ADR-0023)

`Archive.open(path=None, *, window=8192, config=None, **settings)`, then `add_session`, `add_turns`, `recall`, `load`, `edit`, `forget`, `for_user`, `add_file`, `reindex`, `settings`. Command line: `python -m archive.vb5 --help`. The reference is in Turkish: `docs/KULLANIM.md` (calls) and `docs/AYARLAR.md` (settings). `edit` and `forget` are the only calls that remove data (ADR-0024). `open(loaded_embedder=...)` shares a model that is already in memory. The library never downloads a model while opening; `python -m archive.models download NAME` does.

## 7. Service: hosted MCP, agent tools, plugin (ADR-0018 to ADR-0021, ADR-0025)

### 7.1 Files and settings

`ARCHIVE_HOME` (default `~/.archive`): `memory.sqlite3` (the shared graph), `conversations.sqlite3` (§7.3b, made on first use), `incoming/` (files being read), `clients.json` (names, token hashes and rights of the clients, §7.1b; mode 600), `daemon.json` (pid, port, token; mode 600), `daemon.lock` (OS lock), `sessions/<hash>.json` (STM snapshots). Env: `ARCHIVE_EMBEDDER` (default `gemma`), `ARCHIVE_PROFILE` (default `small-8k`, or a window size), `ARCHIVE_FILES` (default `text`; `off`, or some of `text,ocr,audio,photo,music`), `ARCHIVE_PORT` (fixed 127.0.0.1 port; default random), `ARCHIVE_TOKEN` (fixed bearer token of the client `owner`; default random, written to `daemon.json`).

First start (ADR-0023): the service downloads its default model if it is absent, and copies an older memory file to `memory.schema1.bak.sqlite3` before the store upgrades it. Both happen before `ready`.

Hosted: `archive serve` runs under a service manager with `ARCHIVE_PORT` and `ARCHIVE_TOKEN`, behind an HTTPS reverse proxy that forwards a public path (e.g. `/archive/mcp`) to `/mcp`. `code_index` paths are read on the server.

Session key: `mcp:<Mcp-Session-Id>` (the id the service gives at `initialize`), else `mcp:remote`. Clients other than `owner` have their own: `mcp:<client>:<Mcp-Session-Id>`, else `mcp:<client>:remote`.

### 7.1b Clients (`archive.service.clients`, ADR-0026)

`archive client add NAME [--no-read] [--write] [--user U ...] [--common] [--all-users]` prints a new token once; without options it can only read facts; `list`, `set NAME` (replaces all rights, same options and default; keeps the token), `rotate NAME`, `remove NAME`. The command works on `ARCHIVE_HOME`; a running service sees the change at its next request.

`clients.json`: `{"clients": {NAME: {"token_sha256", "read", "write", "users", "created_at"}}}`; `users` is `"*"` or a list of names, `""` for the common memory. NAME: 1 to 32 of `a-z 0-9 . _ -`, not `owner`. A file that cannot be read lets nobody but `owner` in.

| Right | Tools |
|---|---|
| `read` | `ltm_*`, `limbo_pin`, `task_*`, `step_*` |
| `write` | `memory_*`, `code_*`; without it a task that ends is not archived as a node |
| `users` | `chat_*`, `file_*`, for the listed users only |

The user `axiom` is reserved (`RESERVED_USERS`): only the client `axiom` and `owner` can use it, whatever `users` says.

`owner` (`ARCHIVE_TOKEN`) may do everything. A refused call answers `error: not allowed: ...`. Writes go through `archive.service.provenance.StampedStore`, which records the client in the node (`context/DATA_MODEL.md`).

### 7.2 HTTP routes (127.0.0.1)

| Route | Auth | Body / returns |
|---|---|---|
| `POST /mcp` | `Authorization: Bearer <token>` (`ARCHIVE_TOKEN`, a client's token or an OAuth access token) | MCP JSON-RPC (Streamable HTTP, JSON responses, batches allowed); `initialize` sets `Mcp-Session-Id`; notifications get 202 |
| `POST /mcp/<token>` | token in the path | same, for hosts that cannot send headers |
| `GET /mcp`, `DELETE /mcp` | as above | 405 (no server stream, sessions need no teardown) |
| `GET /v1/health` | bearer | `{ok, ready, error, version, embedder, pid, build, sessions}` (deploy check) |
| `GET /rm/widgets`, `GET /rm/health` | header `X-RM-App`, and no `X-Forwarded-For` | numbers for Remote Manager on the same machine, never content (ADR-0028); all others get 401 |
| `GET /.well-known/oauth-protected-resource[/mcp]`, `GET /.well-known/oauth-authorization-server` (also `openid-configuration`) | none | OAuth metadata (RFC 9728, RFC 8414), ADR-0021 |
| `POST /oauth/register`, `GET/POST /oauth/authorize`, `POST /oauth/token` | none | dynamic registration, consent page (asks for `ARCHIVE_TOKEN` or a client's token; the connection acts as that client), code + PKCE S256 and rotating refresh tokens; `/mcp` then accepts the access token |
| `GET /connect` | none | the plugin's connect page (`?code=XXXX-XXXX`), ADR-0020 |
| `POST /connect/new` | none | `{code, secret, expires_in}`: a pairing (15 min, at most 500 open) |
| `GET /connect/s/<code>` | none | `{state, mode, url, message, code}` for the page (never the token) |
| `POST /connect/s/<code>/choose` | none | `{mode: "local"}` or `{mode: "remote", url, token}`; one choice until a failure reopens it |
| `GET /connect/s/<code>/poll` | `X-Connect-Secret` | the state; the first poll after a choice also carries `token` (then dropped) |
| `POST /connect/s/<code>/result` | `X-Connect-Secret` | `{ok: true | false | null, message, url}`: done, failed (back to waiting) or progress |

MCP methods: `initialize` (instructions = `archive.service.guide.GUIDE`, plus the limits of a limited client), `ping`, `tools/list` (`TOOL_SPECS` + `AGENT_SPECS` + `CHAT_SPECS`, only those the client may use), `tools/call` (text result, `isError` when it starts with `error:`; never a protocol error for bad model input), `resources/list` and `prompts/list` (empty). MCP replies to `POST /mcp` use `Transfer-Encoding: chunked` with real framing (T-133); other replies send `Content-Length`. Errors: 401 bad token (with `WWW-Authenticate: Bearer resource_metadata=...`), 400 bad JSON, 403 foreign `Origin` on a non-hosted service, 413 body over 4 MiB.

Every write tool passes `archive.service.redact.redact` first.

### 7.3 Agent tools (`archive.service.agent_tools.AGENT_SPECS`)

| Tool | Arguments | Effect |
|---|---|---|
| `memory_remember` | `label`, `text`, `kind` (not `task`), `lang` | New node; same folded label + kind updates the existing node instead |
| `memory_relate` | `src`, `relation`, `dst`, `weight` | New edge unless the same current edge exists |
| `memory_revise` | `node_id`, `label`, `text` | New node version |
| `task_start` | `title`, `instruction`, `steps`, `refs` | `MemorySystem.start_task`; returns STM + Limbo |
| `step_add`, `step_focus`, `step_done`, `task_note` | | STM changes; focus and done return newly loaded memory |
| `task_context` | `full` | STM + Limbo, or only what was not shown yet |
| `task_end` | | `MemorySystem.end_task` |
| `code_index` | `path` | `archive.code.index_path` (paths on the server) |
| `code_index_files` | `repo`, `files` [{`path`, `source`}] | `archive.code.index_sources` for files a client sends: at most 200 files and 3 MiB per call, relative `.py` paths; deleted files are not detected |
| `code_memo` | `path`, `qualname`, `memo`, `language` | `archive.code.write_memo` |

Node references accept short Limbo refs (`#3`, ADR-0014). Each session remembers which Limbo nodes it has shown, so refocus results and `task_context` show a node once per task.

### 7.3b Conversations and files (`archive.service.conversations.CHAT_SPECS`, ADR-0025)

| Tool | Arguments | Effect |
|---|---|---|
| `chat_save` | `turns` [{`speaker`, `text`}] (at most 200), `session_id`, `date`, `user` | New session, or added to one of the same day; returns the session id and message ids |
| `chat_recall` | `question`, `since`, `until`, `user` | `archive.vb5` recall within the profile's budget: messages with full ids, file text, resolved dates, a note when the answer may be missing, a mark on replaced facts |
| `chat_read` | `id`, `start`, `user` | No id: the latest 20 sessions. Session id: 60 messages from `start`. Message id: it, 2 neighbours on each side, its earlier texts |
| `chat_revise` | `id`, `text`, `user` | Corrects a message; the old text is kept and shown by `chat_read` |
| `file_add` | `name`, `text` or `content_base64`, `note`, `date`, `session_id`, `user` | The text of the file becomes searchable; small files are read before the answer, others in the background |
| `file_list` | `user` | Files, what was read, and why not |

They use `conversations.sqlite3` only; the tools of 7.3 use `memory.sqlite3` only. `user` separates memories; a client's `users` right limits which it may name (§7.1b). There is no delete tool: `python -m archive.vb5 forget ARCHIVE_HOME/conversations.sqlite3 ...` on the server (ADR-0024).

### 7.4 Code nodes (`archive.code`)

`entity` nodes, id `code:<repo>:<path>[:<qualname>]`, attrs `type` (file, class, function), `repo`, `path`, `qualname`, `lineno`, `signature`, `doc`, `src_sha`, `language`, `memo`, `memo_stale`, `removed`. Edges `defined in`, `method of`, `calls` (weight 0.5).

### 7.5 Claude Code plugin (`plugin/`, ADR-0020)

A thin client, stdlib Python 3.9+ behind `plugin/scripts/archive` (sh). State in `~/.archive` (`ARCHIVE_CLIENT_HOME`): `client.json` (`mode` remote|local, `url`, `token`, `local` {port, data, embedder}, hook switches `recall`, `block_local_memory`, `stop_nudge`; mode 600), `pending.json`, `local/` (venv, data, log), `import-state.json` (imported item id -> content key), `recall/` (node ids shown per conversation). Commands: `connect start|wait`, `connect --url --token`, `connect --local`, `status`, `disconnect`, `local start|stop|status`, `set`, `index`, `add` (files of at most 3 MB to `file_add`), `import scan|mark`, `hook <Event>`. The MCP entry is registered with `claude mcp add --scope user`; `plugin/.mcp.json` also names the hosted server for the account plugin, and `ARCHIVE_CLIENT_URL` / `ARCHIVE_CLIENT_TOKEN` configure hooks without `client.json` (ADR-0027).
