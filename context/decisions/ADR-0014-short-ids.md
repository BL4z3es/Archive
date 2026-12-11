# ADR-0014: Limbo v4, short node references

Status: Accepted (Unal, 2026-12-01)
Date: 2026-12-01

## Context

Every Limbo block header carries the node id: `[memory] Caroline @ 2023-05-08 (id=amb:conv-26:S0:T2)`. On the public benchmarks ids are long, and with the kind tag they cost about a fifth of a short turn's tokens. T-117 (dev splits only) rendered v3's blocks without the id (`r_render_noid`) and without id and kind (`r_render_bare`): more nodes fit, all-question recall rose on every dev suite at 4k and 8k (LoCoMo 4k 0.725 → 0.753, 8k 0.853 → 0.866; LongMemEval 4k 0.633 → 0.673, 8k 0.816 → 0.826; TaskWorld 4k 0.993 → 0.996), with no loss. Dropping the kind tag added nothing over dropping the id.

The id is not decoration: Archive's tools (`ltm_node`, `ltm_history`, `limbo_pin`) take a node id, so an agent must be able to point at a loaded node. Unal chose short references over dropping ids or a benchmark-only switch.

## Decision

New contract field `LimboConfig.ids`:

| Value | Header | Behaviour |
|---|---|---|
| `"short"` (default) | `[memory] Caroline @ 2023-05-08 (#3)` | Limbo assigns `#1`, `#2`, ... in pack order; an alias, once given, keeps meaning the same node until the next task (`preload` clears, `refocus` and `pin` keep). `Limbo.resolve` maps `#3` or `3` back to the node id; full ids pass through |
| `"full"` | `... (id=<node id>)` | v1-v3 behaviour |

`render_node(node, relations, ref)`: `ref` replaces `id=<node id>` in the header. The tools resolve short references through Limbo before reading the store, and their parameter description says so.

Frozen v1, v2 and v3 pin `ids="full"` (`evals/conditions/limbo.py: frozen_config`), so their numbers reproduce exactly. **v4** = v3 + `ids="short"`: eval condition `limbo_v4`, AMB `ARCHIVE_AMB_CONFIG=v4`.

## Consequences

- An alias is meaningful only inside the current task's Limbo; tool output outside Limbo (`ltm_search` results) still shows full ids, and tools accept both.
- v4's dev numbers decide whether it replaces v3; held-out results are measured once after that, labelled post-hoc for the public test splits like v2 and v3.
