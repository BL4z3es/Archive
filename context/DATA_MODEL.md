# DATA MODEL (contract, research PoC phase)

The logical model is `archive/contracts.py`. This file fixes the **SQLite layout** of `SQLiteLTM` (T-102). One file = one memory. Differences must be raised, not silently made (R1).

## Conventions

| Item | Rule |
|---|---|
| Time | `INTEGER` microseconds since the Unix epoch, UTC. Converted to/from aware `datetime` (UTC) at the boundary. Never ISO strings (they do not sort reliably when microseconds are zero). |
| JSON | `attrs`, `mentions` as `TEXT` JSON (`ensure_ascii=False`, `sort_keys=True`) |
| Vectors | `BLOB` of little-endian float32, `dim` column; one current vector per node |
| Folded text | Full-text columns hold `archive.casefold.fold` output (R10). Queries are folded the same way. |
| Pragmas | `journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL` |
| Schema version | `meta.schema_version = '2'` (ADR-0023). A version 1 file is upgraded in one transaction when it is opened; `'3'` = file tables of `archive.files`, written with the first file. A higher version raises `ConfigError` |

## Tables

```sql
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- schema_version, embedder_id (set on first open; mismatch on reopen -> EmbedderMismatch), dim (set by first vector),
-- gen (change counter: another process's commit is noticed and the read caches dropped)

CREATE TABLE nodes (
  id          TEXT NOT NULL,
  version     INTEGER NOT NULL,
  kind        TEXT NOT NULL,
  label       TEXT NOT NULL,
  text        TEXT NOT NULL DEFAULT '',
  lang        TEXT NOT NULL DEFAULT 'und',
  attrs       TEXT NOT NULL DEFAULT '{}',
  valid_from  INTEGER NOT NULL,
  valid_to    INTEGER,                      -- NULL = current version
  user        TEXT NOT NULL DEFAULT '',     -- schema 2; '' = the single user of the service
  PRIMARY KEY (id, version)
);
CREATE INDEX nodes_user ON nodes(user, kind) WHERE valid_to IS NULL;
CREATE UNIQUE INDEX nodes_current ON nodes(id) WHERE valid_to IS NULL;
CREATE INDEX nodes_kind ON nodes(kind) WHERE valid_to IS NULL;

CREATE TABLE vectors (
  node_id TEXT PRIMARY KEY,
  dim     INTEGER NOT NULL,
  vec     BLOB NOT NULL
);

CREATE TABLE edges (
  id          TEXT PRIMARY KEY,
  src         TEXT NOT NULL,
  dst         TEXT NOT NULL,
  relation    TEXT NOT NULL,
  weight      REAL NOT NULL CHECK (weight > 0 AND weight <= 1),
  attrs       TEXT NOT NULL DEFAULT '{}',
  valid_from  INTEGER NOT NULL,
  valid_to    INTEGER
);
CREATE INDEX edges_src ON edges(src) WHERE valid_to IS NULL;
CREATE INDEX edges_dst ON edges(dst) WHERE valid_to IS NULL;

CREATE TABLE episodes (
  id          TEXT PRIMARY KEY,
  role        TEXT NOT NULL,
  content     TEXT NOT NULL,
  task_id     TEXT,
  occurred_at INTEGER NOT NULL,
  mentions    TEXT NOT NULL DEFAULT '[]',
  attrs       TEXT NOT NULL DEFAULT '{}',
  user        TEXT NOT NULL DEFAULT ''      -- schema 2
);
CREATE INDEX episodes_user ON episodes(user);

CREATE TABLE node_dates (                   -- schema 2: resolved relative dates of a node version
  id TEXT PRIMARY KEY, version INTEGER NOT NULL, text TEXT
);
CREATE INDEX episodes_time ON episodes(occurred_at, id);
CREATE INDEX episodes_task ON episodes(task_id, occurred_at);

CREATE TABLE access_log (
  seq      INTEGER PRIMARY KEY AUTOINCREMENT,
  node_id  TEXT NOT NULL,
  at       INTEGER NOT NULL,
  reason   TEXT NOT NULL,
  task_id  TEXT
);
CREATE INDEX access_node ON access_log(node_id, seq);

-- Full text, maintained by the application (delete + insert on update):
CREATE VIRTUAL TABLE nodes_fts USING fts5(id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
--   body = fold(label + " " + label + " " + text) of the current version (label counted twice)
CREATE VIRTUAL TABLE episodes_fts USING fts5(id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
--   body = fold(content)
```

## Reserved `attrs` keys

| Key | Set by | Meaning |
|---|---|---|
| `written_by` | the service (ADR-0026) | client that created the node; the same in every version; absent if unknown |
| `changed_by` | the service (ADR-0026) | client that wrote this version; from version 2 on |

`archive.context.render` shows them as `written by client X; changed by client Y` (the second part from version 2 on). Writers outside the service do not set them.

## Behaviour notes

| Operation | SQLite behaviour |
|---|---|
| `knn` | Brute force with numpy over a cached matrix of current vectors (rebuilt lazily after any vector write); scores are dot products of L2-normalised vectors; ties by id |
| `text_search`, `episode_search` | FTS5 `MATCH` of the folded query tokens joined with `OR`, each token double-quoted; score = `-bm25(...)` (positive, higher is better); ties by id. This is `text_rank="fts5"`, the default; `"tfidf"` and `"bm25"` score like `InMemoryLTM` over one user's nodes (`archive.vb5`, ADR-0023) |
| `update_node` | One transaction: close current row (`valid_to = now`), insert version+1 (`valid_from = now`), replace FTS row, replace vector if given |
| `episodes(limit=n)` | The most recent `n`, returned in ascending time order |
| Kinds | Stored as the `NodeKind` value string; returned as `NodeKind` |
