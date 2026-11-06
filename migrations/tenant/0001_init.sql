-- Tenant database <prefix>_p_<hash> (DATA_MODEL.md), exactly as the contract.
-- Extensions vector, pg_trgm, pgcrypto come from the cluster's template1.
-- schema_migrations is created by archive.store.migrate before any migration runs.
-- emb_<slug> tables are created at embedder registration (archive.embed.registry), not here.

-- Evidence ------------------------------------------------------------------

CREATE TABLE episodes (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  occurred_at  timestamptz NOT NULL,
  recorded_at  timestamptz NOT NULL DEFAULT now(),
  source       text NOT NULL,
  actor        text NOT NULL,
  task_id      text,
  content      text NOT NULL,
  content_folded text NOT NULL,
  metadata     jsonb NOT NULL DEFAULT '{}',
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('simple', content_folded)) STORED
);
CREATE INDEX ON episodes (occurred_at DESC);
CREATE INDEX ON episodes (task_id, occurred_at DESC);
CREATE INDEX ON episodes USING gin (tsv);

-- Provenance ----------------------------------------------------------------

CREATE TABLE provenance (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_kind      text NOT NULL CHECK (source_kind IN ('verified_outcome','user_statement','consolidation','import')),
  verified_by      text NOT NULL CHECK (verified_by IN ('tests_confirmations','adhoc_agent','harness_boss','user','nightly')),
  outcome_id       text,
  task_id          text,
  agent_id         text,
  episode_ids      uuid[] NOT NULL DEFAULT '{}',
  extractor_model  text,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON provenance (outcome_id) WHERE outcome_id IS NOT NULL;

-- Knowledge graph -----------------------------------------------------------

CREATE TABLE entities (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind            text NOT NULL,
  canonical_name  text NOT NULL,
  name_folded     text NOT NULL,
  aliases         text[] NOT NULL DEFAULT '{}',
  aliases_folded  text[] NOT NULL DEFAULT '{}',
  summary         text NOT NULL DEFAULT '',
  attributes      jsonb NOT NULL DEFAULT '{}',
  importance      real NOT NULL DEFAULT 0.5 CHECK (importance BETWEEN 0 AND 1),
  merged_into     uuid REFERENCES entities(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON entities USING gin (aliases_folded);
CREATE INDEX ON entities USING gin (name_folded gin_trgm_ops);

CREATE TABLE predicates (
  name         text PRIMARY KEY,
  functional   boolean NOT NULL DEFAULT false,
  description  text NOT NULL DEFAULT ''
);

CREATE TABLE facts (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_id     uuid NOT NULL REFERENCES entities(id),
  predicate      text NOT NULL REFERENCES predicates(name),
  object_id      uuid REFERENCES entities(id),
  object_value   jsonb,
  statement      text NOT NULL,
  confidence     real NOT NULL DEFAULT 0.8 CHECK (confidence BETWEEN 0 AND 1),
  valid_from     timestamptz NOT NULL,
  valid_to       timestamptz,
  recorded_at    timestamptz NOT NULL DEFAULT now(),
  status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
  superseded_by  uuid REFERENCES facts(id),
  conflict_group uuid,
  provenance_id  uuid NOT NULL REFERENCES provenance(id),
  CHECK ((object_id IS NOT NULL) <> (object_value IS NOT NULL))
);
CREATE INDEX ON facts (subject_id, predicate) WHERE status = 'active';
CREATE INDEX ON facts (object_id) WHERE object_id IS NOT NULL;
CREATE INDEX ON facts (valid_from, valid_to);

-- Memories ------------------------------------------------------------------

CREATE TABLE memories (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind             text NOT NULL CHECK (kind IN ('episodic','semantic','procedural','summary')),
  text             text NOT NULL,
  text_folded      text NOT NULL,
  fact_id          uuid REFERENCES facts(id),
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

-- Embedders (one emb_<slug> table per registered embedder) ------------------

CREATE TABLE embedders (
  id          text PRIMARY KEY,
  model_name  text NOT NULL,
  revision    text NOT NULL,
  dim         int  NOT NULL,
  normalized  boolean NOT NULL,
  table_name  text NOT NULL UNIQUE,
  active      boolean NOT NULL DEFAULT false,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON embedders (active) WHERE active;

-- Short-term memory ---------------------------------------------------------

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
  inline_text text,
  pinned      boolean NOT NULL DEFAULT false,
  score       real NOT NULL DEFAULT 0,
  tokens      int  NOT NULL,
  added_at    timestamptz NOT NULL DEFAULT now(),
  CHECK ((memory_id IS NOT NULL) <> (inline_text IS NOT NULL))
);
CREATE UNIQUE INDEX ON working_set_items (task_id, memory_id) WHERE memory_id IS NOT NULL;

-- Signals, consolidation, jobs, outbox, schedules ---------------------------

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
  dedupe_key   text,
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
  payload      jsonb NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  delivered_at timestamptz
);
CREATE INDEX ON outbox_events (id) WHERE delivered_at IS NULL;

CREATE TABLE schedules (
  kind        text PRIMARY KEY CHECK (kind IN ('consolidate')),
  local_time  time NOT NULL,
  timezone    text NOT NULL,
  last_run_at timestamptz,
  next_run_at timestamptz NOT NULL
);
