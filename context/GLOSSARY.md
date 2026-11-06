# GLOSSARY

| Term | Meaning in Archive |
|---|---|
| **Person / tenant** | One human with one Axiom brain. Identified by `person_id`. Owns one database. |
| **Control database** | `<prefix>_control` (`archive_control` in production): registry of tenants, their database names, schema versions, active embedder. Holds no memory. |
| **Production cluster** | Native Postgres cluster `archive` on the VPS, port 5433, unix socket only, peer auth as OS user `archive`. The only place real memory lives. |
| **Dev cluster** | Native Postgres cluster `archivedev`, port 5434, loopback + tailnet, role/password `archive_dev`. Fictional data only (R18). |
| **DB prefix** | `ARCHIVE_DB_PREFIX`: namespaces control and tenant databases; `archive_t_<8 hex>` per test session. |
| **Folded text** | `fold(text)`: Turkish-aware casefold (R15). Full-text and trigram search run on `*_folded` columns only. |
| **Episode** | One raw, timestamped piece of evidence: a message, a trigger event, a tool result. Append-only. Not a memory. |
| **VerifiedOutcome** | The only input that creates memories. Sent by Tests & Confirmations, an ad-hoc agent, the Harness boss, or the user. Has an idempotency key. |
| **Entity** | A node: person, org, place, project, thing, concept, event. Has canonical name + aliases. |
| **Fact** | A bitemporal edge or attribute: subject, predicate, object (entity or value), natural-language statement, validity interval. |
| **Functional predicate** | A predicate with one current value per subject (e.g. `lives_in`). A new value supersedes the old. |
| **Memory** | A retrievable unit of text with kind (`episodic`, `semantic`, `procedural`, `summary`), embeddings, full-text, importance, validity. |
| **Supersede** | Close the old row's `valid_to`, set `superseded_by`, insert the new row. Never overwrite. |
| **Provenance** | Who/what produced and verified a write: verifier, task, agent, episodes, extraction model. |
| **Embedder** | Archive's own embedding model, identified by `embedder_id` (model name + revision + dim). |
| **Working set** | Short-term memory for one task: pinned items, recalled memories, inline notes, within a token budget. |
| **Recall** | Query long-term memory and (optionally) place results into a task's working set. |
| **ContextPack** | Re-hydration output: a deterministic, token-budgeted text/JSON bundle handed to a model on handoff. |
| **Feedback signal** | Implicit signal logged for free: correction, override, re-ask, ignored scheduled task, explicit thumbs. |
| **Consolidation** | Nightly job: merge duplicate entities, summarise episodes, decay importance, apply signals, write a report. |
| **Outbox** | Table of events written in the same transaction as the change; a dispatcher delivers them (e.g. to the audit log). |
| **GraphBundle** | Portable export of a subgraph for team knowledge transfer between brains. |
| **As-of query** | Retrieval of what was true (and known) at a given time, using `valid_from/valid_to` and `recorded_at`. |
