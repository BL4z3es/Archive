-- Control database <prefix>_control (DATA_MODEL.md). Holds no memory.
-- schema_migrations is created by archive.store.migrate before any migration runs.

CREATE TABLE tenants (
  person_id       text PRIMARY KEY,               -- opaque id from Axiom-AGI
  db_name         text NOT NULL UNIQUE,           -- <prefix>_p_<hash>
  status          text NOT NULL CHECK (status IN ('provisioning','active','suspended','deleting','deleted')),
  schema_version  int  NOT NULL DEFAULT 0,
  active_embedder text,                           -- embedder_id
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
