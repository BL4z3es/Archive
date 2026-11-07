# ADR-0010: Encryption at rest: volume-level for the production cluster and encrypted backups; no field-level encryption of searchable text
Status: Proposed (needs Unal and the architect)
Date: 2026-11-07

## Context

CONTEXT.md (non-goals table) left the choice open: "Disk-level in M1, field-level decision in T-021". Archive holds one person's whole memory per tenant database in the production cluster `archive` (port 5433, socket only, peer auth, ADR-0009) on a single RackNerd VPS that also runs Nebula, Remote Manager (root) and claude-tasks.

### Where the plaintext lives today

| Copy | Columns or files | Why it must be plaintext for the current design |
|---|---|---|
| Heap rows | `memories.text`, `text_folded`; `episodes.content`, `content_folded`; `facts.statement`; `entities.canonical_name`, `name_folded`, `aliases`, `aliases_folded`, `summary`; `working_set_items.inline_text`; `working_sets.goal`; `feedback_signals.payload`; `episodes.metadata`; `consolidation_runs.report` | Returned to callers (recall, rehydrate, entity views) |
| Generated columns | `memories.tsv`, `episodes.tsv` (`to_tsvector('simple', *_folded)`, STORED) | Full-text recall; a tsvector lists every word and its positions, so it is the text minus word order and punctuation |
| GIN trigram indexes | `memories.text_folded gin_trgm_ops`, `entities.name_folded gin_trgm_ops` | Fuzzy recall (`<%`, `word_similarity`) and entity resolution (`similarity >= 0.55`) |
| GIN array index | `entities.aliases_folded` | Exact alias resolution |
| Vectors | `emb_<slug>`, `emb_<slug>_entities` (HNSW) | Vector recall and entity resolution; embeddings are not encrypted by any option here and carry the meaning of the text. Research has shown text can be partly reconstructed from sentence embeddings; UNVERIFIED for this model (MiniLM-L12) |
| WAL | the cluster's `pg_wal` | Every change, including rows later superseded or forgotten |
| Free space | heap pages after `forget` (T-019) until vacuum and reuse | Hard delete does not erase disk blocks |
| Process memory, swap | Postgres shared buffers, the API and worker heaps, the embedding model's inputs | Unavoidable while serving |
| Outside the cluster | LLM provider (when `ARCHIVE_EXTRACTOR_BASE_URL` is set: summaries and episodes are sent there), journald (HARDENING H-7: entity names in URLs), future backups (none exist today, HARDENING H-8) | |

### Threats

| Id | Threat | Example on this VPS |
|---|---|---|
| T1 | Offline copy of the disk | provider snapshot or image, a decommissioned or replaced drive, a disk image leaked from the provider |
| T2 | A backup leaves the box | a `pg_dump` copied to the laptop, synced to Google Drive by RM's Files tool, or uploaded somewhere |
| T3 | Root or OS user `archive` on the live box | a compromised RM (root), a claude-tasks sandbox escape, a compromised Archive process (runs as `archive`, owns every tenant database) |
| T4 | Database-role compromise without OS access | SQL injection in Archive (none found, HARDENING), a leaked superuser session |
| T5 | Provider with live access | hypervisor operator reading RAM or the console of the running VM |
| T6 | Forget completeness | a person asks to be forgotten; their rows survive in WAL, free space and backups |

### Measured cost of field-level encryption (pgcrypto)

Stand-in cluster (PostgreSQL 16.15, 4 vCPU Xeon 2.30 GHz), 20,000 rows of about 131 characters, symmetric `pgp_sym_encrypt`. These are session observations from the T-021 security pass (probe kept outside the repo, throwaway database, dropped). The second reviewer reproduced the scale independently on another throwaway database: encrypt 20k rows 5.43 s, decrypt-and-scan 5,301 ms, plaintext indexed 1.4 ms, and the generated tsvector over `pgp_sym_decrypt` accepted with the key literal in the catalog:

| Operation | Result |
|---|---|
| Insert and encrypt 20,000 rows | 6.81 s |
| Indexed search on plaintext (`tsv @@ ... OR t ILIKE ...` with GIN indexes) | 21 ms |
| Same search on ciphertext (`pgp_sym_decrypt(e, key) ILIKE ...`, no index possible) | 5,509 ms |
| Ciphertext size | 197 bytes average for 131 bytes of text |
| `GENERATED ALWAYS AS (to_tsvector('simple', pgp_sym_decrypt(e, 'k3y'))) STORED` | accepted by Postgres, which stores the key literal in the catalog and the plaintext lexemes in the column: encryption undone |

Extrapolated to the 100k-memory budget: about 27 s per recall for the decrypt-and-scan path against a 300 ms budget (ARCHITECTURE §11). Not measured at 100k.

## Options

| | A. Volume or directory encryption of the production cluster's data directory | B. pgcrypto field-level on content columns | C. Application-level field encryption (Python) | D. Encrypted backups | E. Per-tenant keys (crypto-shredding) |
|---|---|---|---|---|---|
| Full-text (`tsv`) | unchanged | breaks: tsv over ciphertext is noise; a tsv over decrypted text stores the plaintext lexemes | same as B | unchanged | same as B or C |
| Trigram indexes (`text_folded`, `name_folded`) | unchanged | break: no index over ciphertext; every query decrypts every row (5.5 s per 20k rows above) | same as B | unchanged | same as B or C |
| Entity resolution (exact, trigram, vector on names) | unchanged | exact match only through a blind index (HMAC of `name_folded`), which leaks equality; trigram resolution gone, so duplicates multiply | same as B | unchanged | same as B or C |
| Vector search | unchanged | unchanged, and still leaks meaning (vectors stay plaintext) | same | unchanged | same |
| Consolidation | unchanged | must decrypt every episode and fact it reads, under `COMMIT_LOCK` | same | unchanged | same |
| Contracts | none | changes DATA_MODEL (R1): column types, generated columns, indexes | same, plus a new dependency (`cryptography`, R3) | none | changes DATA_MODEL and control schema |
| Key location | passphrase held by Unal, entered after each boot; key in kernel memory while mounted | in every query's parameters and in `/etc/archive/archive.env` on the same box; logged in full if slow-query logging is ever enabled (`log_parameter_max_length = -1`, HARDENING H-16) | in the service's environment on the same box | public key on the VPS, private key offline | per tenant, wrapped by a master key on the same box |
| T1 offline disk copy | mitigates (if the key is not on the same disk) | mitigates the heap copy only; tsv, trigram and vector indexes, WAL and the catalog still hold content unless all are dropped | as B | no | as B |
| T2 backup leaves the box | no (a dump is plaintext) | partly (dump holds ciphertext, but also any plaintext indexes it rebuilds from) | partly | mitigates | partly |
| T3 root or `archive` on the live box | no | no (key is on the box; `archive` can decrypt) | no | no for data on the box; yes for backups already taken | no |
| T4 DB-role compromise | no | only if the key never reaches the database; pgcrypto puts it there | yes for content columns, no for indexes and vectors | no | as C |
| T5 provider with live access | no | no | no | yes for backups | no |
| T6 forget completeness | no | no | no | no (old backups keep the person) | yes, by destroying the tenant key, if every copy (indexes, vectors, backups) is encrypted under it |

## Decision (proposed)

1. **No field-level encryption of searchable text** (`text`, `text_folded`, `content`, `content_folded`, `statement`, entity names and aliases) in M2. Retrieval needs the plaintext in `tsv`, the trigram indexes and the vectors, so B and C would protect a copy that the indexes repeat, cost two to three orders of magnitude on recall (measured above), remove fuzzy entity resolution, change frozen contracts, and still keep the key on the same box. None of the threats they would cover (T4) is the likely one here.
2. **Encrypt the production cluster's data directory at the volume or directory level** (option A), with a key that is not stored on the VPS: either a LUKS2 volume (a dedicated block device if RackNerd offers one, else a LUKS2 container file) mounted at the cluster's data directory, or fscrypt on that directory if the root filesystem is ext4 with the `encrypt` feature. Unal unlocks it after each reboot over SSH; `postgresql@16-archive` must not start until it is mounted. WAL lives inside the data directory by default (`pg_createcluster`), so it is covered; the dev cluster `archivedev` is not (fictional data, R18). This mitigates T1 only, and says so.
3. **Every backup is encrypted before it leaves the cluster directory** (option D), to an `age` public key whose private key is offline (Unal's laptop and a paper copy). Plaintext dumps never go to Google Drive or the laptop. `age` is an apt CLI tool, not a Python dependency (R3 does not apply). Today there is no backup at all (HARDENING H-8); the backup task adds both at once.
4. **Swap is encrypted or off**, so shared buffers and process heaps holding memory text do not land on disk in the clear.
5. **The production cluster's logging stays content-free**: `postgres-setup.sh` writes `log_statement = none` and `log_parameter_max_length = 0` (today's default is `-1`, full parameters, which would log memory text the day someone enables slow-query logging).
6. **Per-tenant keys and crypto-shredding (E) are deferred** to M3 or to the first backup retention longer than a forget request may wait. Until then, `forget` (T-019) documents its residue: WAL until recycled, free space until reused, and backups until they age out; a person's removal from backups is by retention, not by rewriting them.
7. **Data leaving the box is out of scope for at-rest encryption** and is recorded instead: with a hosted extractor, every outcome summary and its episodes go to that provider (HARDENING H-15); the RUNBOOK names the provider and requires `https`.

## Follow-up steps

| # | Step | Who | Notes |
|---|---|---|---|
| 1 | Check the VPS: block devices (`lsblk`), root filesystem type and `encrypt` feature (`tune2fs -l`), whether `dm_crypt` loads, and whether RackNerd offers an extra volume and console access for boot-time unlock | Unal (root) | UNVERIFIED today: none of this was checked from the review machine |
| 2 | Stop `archive` units and `postgresql@16-archive`, create the encrypted volume or fscrypt directory, move the cluster's data directory into it (rsync, keep permissions), mount, start, run `archive.healthcheck` | Unal (root) | One planned downtime; take an encrypted backup first (step 4) |
| 3 | Make the cluster unit require the mount (`RequiresMountsFor=` drop-in for `postgresql@16-archive`); document the unlock command in the RUNBOOK | task (ops-engineer) + Unal installs | Archive is down after a reboot until Unal unlocks; the orchestrator must tolerate that (R16; client SDK T-017 retries) |
| 4 | Backup task: `pg_dump` per tenant plus the control database, piped to `age -r <public key>`, retention, restore drill; never a plaintext file on disk | task (ops-engineer), root parts by Unal | Restore must be tested, or the backup does not exist |
| 5 | Encrypted swap (or `swapoff` if RAM allows; ADR-0009 notes the RAM is shared) | Unal (root) | |
| 6 | `postgres-setup.sh` writes `log_parameter_max_length = 0` and `log_statement = none` for the production cluster | task (ops-engineer), Unal re-runs the script | |
| 7 | T-019 documents forget's residue (WAL, free space, backups) in `docs/RUNBOOK.md` | T-019 follow-up | |
| 8 | Record ADR-0010 in `context/decisions/README.md` and the BOARD approvals log once accepted | manager | |

## Consequences

- Recall, entity resolution and consolidation keep their current behaviour and latency; no contract changes.
- A stolen or leaked disk image of the production volume is unreadable without Unal's passphrase. Root, the `archive` user and the provider's live access still see everything; the defence there is the rest of HARDENING (sandboxed units, no TCP listener, peer auth), not encryption.
- Every reboot needs Unal before Archive is back. Unattended unlock (a key file on the same disk, or TPM-less auto-unlock) would defeat the point and is not allowed.
- Backups become safe to store off the box, which is the largest real exposure once they exist.
- Forget is complete for the live database only; backups forget by retention.

## Alternatives rejected

- **pgcrypto field-level encryption (B)**: breaks full-text and trigram search and fuzzy entity resolution; about 5.5 s per 20k rows to search ciphertext against 21 ms indexed; the key travels in every query and sits in the env file next to the data; a generated tsvector over decrypted text stores the key literal and the plaintext lexemes. Protects only against a database-role compromise that never reaches the OS, which pgcrypto itself undermines.
- **Application-level field encryption (C)**: same search losses as B, plus a new native dependency (`cryptography`, R3, win-arm64 check) for little gain, because the key is still in the service's environment.
- **Blind indexes (HMAC of folded text) for exact matching**: keep only exact lookups, leak equality and frequency, and give nothing for full-text or trigram queries.
- **Encrypt only `episodes.content`** (recall does not search episodes): `content_folded` and the episode `tsv` hold the same text (frozen DATA_MODEL), memories and consolidation summaries repeat parts of it, and the key would still be on the box.
- **Disk encryption with automatic unlock**: a key on the same VPS protects nothing against T1.
- **Nothing beyond the provider's disk handling**: leaves T1 and, once backups exist, T2 fully open for a life's memory.
