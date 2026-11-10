# DATA MODEL (contract)

This is the target schema. T-004 turns it into migrations; differences must be raised, not silently made (R1). Types are PostgreSQL 16. `vector` is pgvector.

## Control database: `<prefix>_control`

`<prefix>` is `ARCHIVE_DB_PREFIX` (ADR-0002): `archive` in production. All databases are UTF8 / C.UTF-8 (R15).

```sql
CREATE TABLE tenants (
  person_id       text PRIMARY KEY,               -- opaque id from Axiom-AGI
  db_name         text NOT NULL UNIQUE,           -- <prefix>_p_<hash>
  status          text NOT NULL CHECK (status IN ('provisioning','active','suspended','deleting','deleted')),
  schema_version  int  NOT NULL DEFAULT 0,
  active_embedder text,                           -- embedder_id
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE schema_migrations (                  -- control-db migrations
  version    int PRIMARY KEY,
  name       text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
);

-- migrations/control/0002_policy.sql (ADR-0011, T-027)
CREATE TABLE policy (                             -- runtime limits and switches
  key        text PRIMARY KEY,                    -- a key of archive/policy/registry.py
  value      jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by text NOT NULL
);

CREATE TABLE policy_history (                     -- every change, append-only
  id         bigserial PRIMARY KEY,
  key        text NOT NULL,
  old_value  jsonb NOT NULL,                      -- effective value before (the default if no row)
  new_value  jsonb NOT NULL,
  changed_by text NOT NULL,                       -- 'api' or 'cli:<os user>'
  changed_at timestamptz NOT NULL DEFAULT now(),
  reason     text NOT NULL
);
CREATE INDEX policy_history_key ON policy_history (key, id DESC);
```

A key with no `policy` row means the registry default. Both tables are control-only: a person's database never holds policy, and policy never holds memory content. The control database has no outbox, so `policy_history` is the record of a change.

## Tenant database: `<prefix>_p_<hash>`

Extensions: `vector`, `pg_trgm`, `pgcrypto`, inherited from the cluster's `template1` (installed there by `deploy/postgres-setup.sh`, because `vector` is not a trusted extension).

Every searchable text column has a `*_folded` twin written by the application with `archive.graph.casefold.fold`; `tsvector`s and trigram indexes use only the folded column (R15).

### Evidence

```sql
CREATE TABLE episodes (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  occurred_at  timestamptz NOT NULL,
  recorded_at  timestamptz NOT NULL DEFAULT now(),
  source       text NOT NULL,          -- voice|dashboard|whatsapp|email|calendar|news|scheduler|agent|tool|user
  actor        text NOT NULL,          -- user|axiom|agent:<id>|external:<name>
  task_id      text,
  content      text NOT NULL,          -- scrubbed
  content_folded text NOT NULL,        -- fold(content)
  metadata     jsonb NOT NULL DEFAULT '{}',
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('simple', content_folded)) STORED
);
CREATE INDEX ON episodes (occurred_at DESC);
CREATE INDEX ON episodes (task_id, occurred_at DESC);
CREATE INDEX ON episodes USING gin (tsv);
```

### Provenance

```sql
CREATE TABLE provenance (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_kind      text NOT NULL CHECK (source_kind IN ('verified_outcome','user_statement','consolidation','import')),
  verified_by      text NOT NULL CHECK (verified_by IN ('tests_confirmations','adhoc_agent','harness_boss','user','nightly')),
  outcome_id       text,               -- idempotency key of the VerifiedOutcome
  task_id          text,
  agent_id         text,
  episode_ids      uuid[] NOT NULL DEFAULT '{}',
  extractor_model  text,               -- model id used for extraction, null if structured input
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON provenance (outcome_id) WHERE outcome_id IS NOT NULL;
```

### Knowledge graph

```sql
CREATE TABLE entities (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind            text NOT NULL,       -- person|org|place|project|thing|concept|event|self
  canonical_name  text NOT NULL,
  name_folded     text NOT NULL,       -- Turkish-aware casefold of canonical_name
  aliases         text[] NOT NULL DEFAULT '{}',
  aliases_folded  text[] NOT NULL DEFAULT '{}',
  summary         text NOT NULL DEFAULT '',
  attributes      jsonb NOT NULL DEFAULT '{}',
  importance      real NOT NULL DEFAULT 0.5 CHECK (importance BETWEEN 0 AND 1),
  merged_into     uuid REFERENCES entities(id),   -- set by consolidation merge
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON entities USING gin (aliases_folded);
CREATE INDEX ON entities USING gin (name_folded gin_trgm_ops);
-- exactly one entity of kind 'self' = the person this brain belongs to

CREATE TABLE predicates (
  name         text PRIMARY KEY,       -- snake_case, e.g. lives_in, works_on, prefers
  functional   boolean NOT NULL DEFAULT false,
  description  text NOT NULL DEFAULT ''
);

CREATE TABLE facts (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_id     uuid NOT NULL REFERENCES entities(id),
  predicate      text NOT NULL REFERENCES predicates(name),
  object_id      uuid REFERENCES entities(id),
  object_value   jsonb,
  statement      text NOT NULL,        -- natural-language form, scrubbed
  confidence     real NOT NULL DEFAULT 0.8 CHECK (confidence BETWEEN 0 AND 1),
  valid_from     timestamptz NOT NULL,
  valid_to       timestamptz,          -- null = still true
  recorded_at    timestamptz NOT NULL DEFAULT now(),
  status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
  superseded_by  uuid REFERENCES facts(id),
  conflict_group uuid,                 -- facts that contradict each other share a group
  provenance_id  uuid NOT NULL REFERENCES provenance(id),
  CHECK ((object_id IS NOT NULL) <> (object_value IS NOT NULL))
);
CREATE INDEX ON facts (subject_id, predicate) WHERE status = 'active';
CREATE INDEX ON facts (object_id) WHERE object_id IS NOT NULL;
CREATE INDEX ON facts (valid_from, valid_to);
```

### Memories

```sql
CREATE TABLE memories (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind             text NOT NULL CHECK (kind IN ('episodic','semantic','procedural','summary')),
  text             text NOT NULL,      -- scrubbed
  text_folded      text NOT NULL,      -- fold(text)
  fact_id          uuid REFERENCES facts(id),       -- set for semantic memories
  entity_ids       uuid[] NOT NULL DEFAULT '{}',
  episode_ids      uuid[] NOT NULL DEFAULT '{}',
  importance       real NOT NULL DEFAULT 0.5 CHECK (importance BETWEEN 0 AND 1),
  confidence       real NOT NULL DEFAULT 0.8 CHECK (confidence BETWEEN 0 AND 1),
  feedback_mult    real NOT NULL DEFAULT 1.0,
  access_count     int  NOT NULL DEFAULT 0,
  last_accessed_at timestamptz,
  valid_from       timestamptz NOT NULL,
  valid_to         timestamptz,
  recorded_at      timestamptz NOT NULL DEFAULT now(),
  status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
  superseded_by    uuid REFERENCES memories(id),
  provenance_id    uuid NOT NULL REFERENCES provenance(id),
  tsv              tsvector GENERATED ALWAYS AS (to_tsvector('simple', text_folded)) STORED
);
CREATE INDEX ON memories USING gin (tsv);
CREATE INDEX ON memories USING gin (text_folded gin_trgm_ops);
CREATE INDEX ON memories USING gin (entity_ids);
CREATE INDEX ON memories (kind, status, valid_from DESC);
```

### Embeddings (one table per registered embedder)

```sql
CREATE TABLE embedders (
  id          text PRIMARY KEY,        -- e.g. multilingual-e5-small@<revision>:384
  model_name  text NOT NULL,
  revision    text NOT NULL,
  dim         int  NOT NULL,
  normalized  boolean NOT NULL,
  table_name  text NOT NULL UNIQUE,    -- emb_<slug>
  active      boolean NOT NULL DEFAULT false,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON embedders (active) WHERE active;

-- created dynamically when an embedder is registered, dim fixed per table:
-- CREATE TABLE emb_<slug> (
--   memory_id uuid PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
--   vec       vector(<dim>) NOT NULL
-- );
-- CREATE INDEX ON emb_<slug> USING hnsw (vec vector_cosine_ops);
-- Entity summaries get the same treatment: emb_<slug>_entities (entity_id, vec).
```

### Short-term memory

```sql
CREATE TABLE working_sets (
  task_id        text PRIMARY KEY,
  parent_task_id text REFERENCES working_sets(task_id),
  goal           text NOT NULL DEFAULT '',
  state          jsonb NOT NULL DEFAULT '{}',
  token_budget   int  NOT NULL,
  opened_at      timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz NOT NULL,
  closed_at      timestamptz
);

CREATE TABLE working_set_items (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id     text NOT NULL REFERENCES working_sets(task_id) ON DELETE CASCADE,
  memory_id   uuid REFERENCES memories(id),
  inline_text text,                    -- scratch note, not a memory
  pinned      boolean NOT NULL DEFAULT false,
  score       real NOT NULL DEFAULT 0,
  tokens      int  NOT NULL,
  added_at    timestamptz NOT NULL DEFAULT now(),
  CHECK ((memory_id IS NOT NULL) <> (inline_text IS NOT NULL))
);
CREATE UNIQUE INDEX ON working_set_items (task_id, memory_id) WHERE memory_id IS NOT NULL;
```

### Signals, consolidation, jobs, outbox

```sql
CREATE TABLE feedback_signals (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind         text NOT NULL CHECK (kind IN ('correction','override','re_ask','ignored_scheduled_task','explicit_positive','explicit_negative')),
  occurred_at  timestamptz NOT NULL,
  task_id      text,
  memory_ids   uuid[] NOT NULL DEFAULT '{}',
  payload      jsonb NOT NULL DEFAULT '{}',
  processed_at timestamptz
);
CREATE INDEX ON feedback_signals (processed_at) WHERE processed_at IS NULL;

CREATE TABLE consolidation_runs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  window_from timestamptz NOT NULL,
  window_to   timestamptz NOT NULL,
  stats       jsonb NOT NULL DEFAULT '{}',
  report      text NOT NULL DEFAULT ''
);

CREATE TABLE jobs (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind         text NOT NULL CHECK (kind IN ('commit','consolidate','reembed','forget')),
  dedupe_key   text,                   -- e.g. outcome_id
  payload      jsonb NOT NULL,
  status       text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  attempts     int  NOT NULL DEFAULT 0,
  lease_until  timestamptz,
  result       jsonb,
  error        text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON jobs (kind, dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX ON jobs (status, created_at) WHERE status IN ('queued','running');

CREATE TABLE outbox_events (
  id           bigserial PRIMARY KEY,
  type         text NOT NULL,
  payload      jsonb NOT NULL,         -- ids only, never content
  created_at   timestamptz NOT NULL DEFAULT now(),
  delivered_at timestamptz
);
CREATE INDEX ON outbox_events (id) WHERE delivered_at IS NULL;

CREATE TABLE schedules (                        -- read by archive-worker (ADR-0009)
  kind        text PRIMARY KEY CHECK (kind IN ('consolidate')),
  local_time  time NOT NULL,             -- from ARCHIVE_CONSOLIDATE_AT
  timezone    text NOT NULL,             -- IANA, e.g. Europe/Istanbul
  last_run_at timestamptz,
  next_run_at timestamptz NOT NULL
);

CREATE TABLE schema_migrations (
  version    int PRIMARY KEY,
  name       text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
);
```

## Invariants (tested)

| # | Invariant |
|---|---|
| I1 | Every `facts` and `memories` row has a `provenance_id` |
| I2 | For a functional predicate, at most one `active` fact per subject with `valid_to IS NULL` |
| I3 | `superseded_by` set ⇔ `status = 'superseded'` ⇔ `valid_to IS NOT NULL` |
| I4 | Every `semantic` memory has a `fact_id`; its status mirrors the fact's status |
| I5 | Every `active` memory has a row in the active embedder's table (after commit job completes) |
| I6 | Exactly one entity with `kind = 'self'` per tenant |
| I7 | No content column contains a string matching the secret scrubber's detectors |
| I8 | `outbox_events.payload` contains no `text`/`content`/`statement` keys |
| I9 | Every `*_folded` column equals `fold()` of its source column |
