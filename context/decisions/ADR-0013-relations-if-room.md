# ADR-0013: Limbo v3, relation lines only if room

Status: Accepted (Unal, 2026-11-30)
Date: 2026-11-30

## Context

Every block Limbo loads carries up to four relation lines (`relations: uses → pytest; ← needed by Release checklist`). They cost tokens: at a fixed budget, fewer nodes fit. T-114 (research, dev splits only) tested a packer that renders no relation lines on top of the frozen v2 config (`r_packing_render0`: v2's budget-scaled seeding and backfill, ADR-0011) against frozen v1 (`limbo`) with model2vec at 4k and 8k windows. It gained multi-evidence recall on every dev suite and lost on none:

| Dev suite | Window | Multi-evidence recall v1 → render0 | Δ [95% CI] |
|---|---|---|---|
| TaskWorld | 4k | 0.925 → 0.993 | +0.069 [+0.056, +0.082] |
| TaskWorld | 8k | 0.998 → 0.999 | +0.001 [+0.000, +0.003] |
| LongMemEval | 4k | 0.383 → 0.516 | +0.133 [+0.062, +0.214] |
| LongMemEval | 8k | 0.592 → 0.679 | +0.087 [+0.036, +0.145] |
| LoCoMo | 4k | 0.447 → 0.489 | +0.041 [+0.014, +0.072] |
| LoCoMo | 8k | 0.631 → 0.743 | +0.113 [+0.056, +0.174] |

Multi-evidence questions are Archive's measured weak spot (AMB LoCoMo conv-41: 14/31 "single-hop" answered; every failure had evidence missing from the context, T-109).

Dropping relation lines always has a cost that recall does not measure: the answer model no longer sees how loaded memories connect, and Archive is presented as graph memory.

## Decision

New contract field `LimboConfig.relations` (one of `"auto"`, `"always"`, `"never"`):

| Value | Behaviour |
|---|---|
| `"auto"` (default) | Links only if room: pack nodes without relation lines, then add relation lines back to loaded nodes, in load order, while the budget allows. A link never displaces a node. With room to spare, identical to `"always"` |
| `"always"` | Every block carries its relation lines while packing (v1/v2 behaviour). Unal asked for this as the option to force links |
| `"never"` | Header and text only (T-114's `render0`) |

The graph still decides what is loaded (seeds, spreading activation, `prefer`); `relations` only changes what the model sees of it.

The frozen v1 and v2 configs pin `"always"` (`evals/conditions/limbo.py: frozen_config`), so every published number reproduces exactly. **v3** = frozen v2 + `relations="auto"`: eval condition `limbo_v3`, AMB `ARCHIVE_AMB_CONFIG=v3`. v2 is the base because the gain needs both halves: the space freed by dropping links is filled by v2's backfill (on LoCoMo dev at 8k, v1 + `"auto"` gained +0.045 multi-evidence recall, v2 + no links +0.113). `limbo_v1_auto` (v1 + `"auto"`) is kept as an ablation.

## Evaluation protocol

1. Dev (all three suites, 4k and 8k): `limbo` rows must match the earlier runs exactly; `limbo_v3` must gain on multi-evidence recall with no loss on any suite (the T-111 bar).
2. v3 was designed after v1's test results were seen, so its LoCoMo and LongMemEval test numbers are **post-hoc** and labelled as such. The clean test is a fresh TaskWorld split, seeds 300 to 309, never generated before this ADR.
3. Answer accuracy (what recall cannot show): AMB on held-out LoCoMo and LongMemEval, `archive` v1 and v3 paired under the same answer and judge models.

## Consequences

- Archive's default output changes: a default `MemorySystem` now loads more memories and shows fewer links when the budget is tight.
- v1/v2 stay in the record unchanged; v3 is reported beside them.
- The paper must state that at tight budgets the model sees the graph's selection, not its edges.

## Alternatives rejected

| Option | Why not |
|---|---|
| `"never"` as default | Throws away links even when there is room; weakens the graph story for no measured gain at large windows |
| Keep `"always"` | Leaves the measured multi-evidence gain unused |
| Shorter relation lines | T-114's `render1`/`render2` (fewer relations per node) gained less than `render0` on every suite |
