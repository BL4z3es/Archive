# GraphBundle format (version 1)

| Field | Value |
|---|---|
| Task | T-019 |
| Author | db-engineer |
| Date | 2026-11-07 |
| Status | done |

## 1. Question

What is the exact JSON shape of a `GraphBundle` (contracts.py, `GraphBundle`), the
versioned export of a subgraph of one tenant's knowledge graph, so that a future
import (M3) and other tools can rely on it without reading Archive's code?

## 2. Answer

`format` is always `"archive.graphbundle"`, `version` is `1`. The bundle is the
JSON serialisation of the `GraphBundle` model (pydantic, `model_dump(mode="json")`),
so UUIDs are hex strings and datetimes are ISO 8601 with a `Z` offset or `+00:00`.

Top-level object:

| Key | Type | Meaning |
|---|---|---|
| `format` | string | constant `"archive.graphbundle"` |
| `version` | int | `1` |
| `exported_at` | datetime | when the export ran (UTC) |
| `root_entity_ids` | array of UUID | the seeds the export expanded from |
| `depth` | int | hops exported: the requested depth clamped to 0..2 (`traverse.MAX_DEPTH`) |
| `entities` | array of EntityView | subgraph entities, merged ones excluded |
| `facts` | array of FactView | current (active, `valid_to IS NULL`) facts with subject and object inside the subgraph |
| `provenance` | array of ProvenanceSummary | provenance of the exported facts; summaries only, never episode text |

`EntityView`:

| Key | Type | Meaning |
|---|---|---|
| `id` | UUID | |
| `kind` | string | person, org, place, project, thing, concept, event, self |
| `canonical_name` | string | original language and spelling |
| `aliases` | array of string | |
| `summary` | string | |
| `attributes` | object | free-form JSON |
| `importance` | number 0..1 | |
| `merged_into` | UUID or null | null for every entity in a bundle (merged ones are excluded) |
| `facts` | array of FactView | empty: the bundle carries facts at the top level, not per entity |

`FactView`:

| Key | Type | Meaning |
|---|---|---|
| `id` | UUID | |
| `subject_id` | UUID | |
| `predicate` | string | snake_case |
| `object_id` | UUID or null | set for entity objects |
| `object_value` | any or null | JSON literal for non-entity objects; exactly one of `object_id`, `object_value` is set |
| `statement` | string | natural-language form |
| `confidence` | number 0..1 | |
| `valid_from` | datetime | |
| `valid_to` | datetime or null | null: still current |
| `recorded_at` | datetime | |
| `status` | string | `"active"` for every fact in a bundle |
| `conflict_group` | UUID or null | |

`ProvenanceSummary`:

| Key | Type | Meaning |
|---|---|---|
| `id` | UUID | |
| `source_kind` | string | verified_outcome, user_statement, consolidation, import |
| `verified_by` | string | tests_confirmations, adhoc_agent, harness_boss, user, nightly |
| `outcome_id` | string or null | idempotency key |
| `task_id` | string or null | |
| `agent_id` | string or null | |
| `extractor_model` | string or null | |
| `episode_count` | int | length of the episode id list; the ids and the episode text are never exported |
| `created_at` | datetime | |

## 3. Rules an importer must keep

1. A bundle never contains episode text, only `episode_count` (R6 provenance is
   summarised, R8 the bundle is not an audit log).
2. A bundle is one tenant's data. Cross-person transfer is export then import,
   never a join (R4). Import (M3) must re-resolve entities inside the target
   tenant, never reuse bundle ids blindly.
3. `facts` only holds current facts; superseded and retracted rows are not
   exported, so `status` is always `"active"` and `valid_to` always null in
   version 1.
4. Bumping `version` is a contract change: it needs an ADR (R1), because
   contracts.py is frozen.

## 4. Example (abridged)

```json
{
  "format": "archive.graphbundle",
  "version": 1,
  "exported_at": "2026-11-07T10:00:00+00:00",
  "root_entity_ids": ["4f8b..."],
  "depth": 1,
  "entities": [
    {"id": "4f8b...", "kind": "person", "canonical_name": "Deniz Aydin",
     "aliases": [], "summary": "", "attributes": {}, "importance": 0.5,
     "merged_into": null, "facts": []}
  ],
  "facts": [
    {"id": "9c1d...", "subject_id": "4f8b...", "predicate": "lives_in",
     "object_id": "77aa...", "object_value": null,
     "statement": "Deniz Aydin lives in Ankara.", "confidence": 0.8,
     "valid_from": "2026-03-01T00:00:00+00:00", "valid_to": null,
     "recorded_at": "2026-03-01T00:00:01+00:00", "status": "active",
     "conflict_group": null}
  ],
  "provenance": [
    {"id": "31ee...", "source_kind": "user_statement", "verified_by": "user",
     "outcome_id": "o1", "task_id": null, "agent_id": null,
     "extractor_model": null, "episode_count": 1,
     "created_at": "2026-03-01T00:00:01+00:00"}
  ]
}
```
