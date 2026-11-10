-- Runtime policy (ADR-0011): every limit and switch Archive enforces, changeable while it runs.
-- Additive only (R17): the previous commit's code ignores both tables. A key with no row
-- means "the default in archive/policy/registry.py", so an empty table is a valid state.

CREATE TABLE policy (
  key         text PRIMARY KEY,
  value       jsonb NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now(),
  updated_by  text NOT NULL
);

-- Every change: who, when, old and new value, why. old_value is the effective value before
-- the change (the registry default when the key had no row).
CREATE TABLE policy_history (
  id          bigserial PRIMARY KEY,
  key         text NOT NULL,
  old_value   jsonb NOT NULL,
  new_value   jsonb NOT NULL,
  changed_by  text NOT NULL,
  changed_at  timestamptz NOT NULL DEFAULT now(),
  reason      text NOT NULL
);
CREATE INDEX policy_history_key ON policy_history (key, id DESC);
