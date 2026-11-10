-- T-030 (P-7): a lease token per claim. Additive (R17): a nullable column the previous
-- commit's code ignores. Every claim sets a fresh token; complete, fail, release and
-- extend_lease match on it, so a worker whose lease expired cannot touch a re-claimed job.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS lease_token uuid;
