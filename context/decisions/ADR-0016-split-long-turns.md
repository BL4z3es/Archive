# ADR-0016: Archive v5, long turns split instead of truncated

Status: Accepted (Unal, 2026-12-04)
Date: 2026-12-04

## Context

The public-benchmark graph builder (`evals/public/common.py: build_world`, also used by the AMB adapter) truncated every turn at `TEXT_CAP` = 1,500 characters. On LongMemEval, 29% of turns are longer (mostly assistant replies); 4 of 191 evidence turns in the dev split were cut. In the LongMemEval dev answer run at 32k (T-117), 2 of 10 wrong answers said outright that "the retrieved conversation is cut off before" the answer. Found while diagnosing the dev failures after v4 was locked; the v4 held-out runs were paused (Unal) before any v4 LongMemEval held-out result was seen.

## Decision

A turn longer than `TEXT_CAP` becomes consecutive part nodes (`split_text`: cut at paragraph, then sentence, then hard, each part at most `TEXT_CAP`). The first part keeps the turn id; later parts are `<turn id>#p2`, `#p3`, ...; labels get `(part k/n)`. Parts are chained by `next` and sit in the turn's session; each part gets its own entity `mentions`. A gold turn that is split expands to all its parts in `gold`, `step_gold` and `gold_tags`, so offline recall counts a split turn as found only when every part is loaded.

`SPLIT_LONG_TURNS = True` is the new default; `build_world(..., split=False)` reproduces the graphs behind v1-v4. In AMB, configs v1-v4 build unsplit graphs and **v5** = v4 + split turns (`ARCHIVE_AMB_CONFIG=v5`).

## Consequences

- LoCoMo has no turn over 1,500 characters, so LoCoMo graphs and v5 = v4 there; the change matters for LongMemEval.
- Offline public-benchmark numbers produced after this change use split graphs and the expanded gold; earlier CSVs used truncated graphs. Paired comparisons are only made within one graph version.
