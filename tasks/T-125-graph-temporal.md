---
id: T-125
title: Graph and temporal improvements for Archive v7 (dev only)
executor: manager
depends_on: [T-124]
status: in_progress
---
# T-125: Graph and temporal improvements (v7 candidate)

## Goal
Close the gap on temporal questions and make the long-term graph earn its place on the public benchmarks, without an LLM at ingest. Tune on dev only (LoCoMo conversations 1-2, LongMemEval dev split, ADR-0015); freeze as v7; run held-out once.

## Why (from the v6 held-out runs, T-124)
Same held-out questions, compared with Hindsight's published answer files (different answer and judge models, so indicative only):

| Category | Archive v6 16k | Hindsight |
|---|---|---|
| LoCoMo temporal (258) | 85.3 | 92.2 |
| LongMemEval temporal-reasoning (106) | 91.5 | 97.2 |
| LoCoMo "single-hop" = real multi-hop, cat 1 (239) | **91.2** | 86.6 |
| LoCoMo "multi-hop" = commonsense inference, cat 3 (83) | 65.1 | 71.1 |

AMB names LoCoMo categories by their integer ids; the question text shows cat 1 holds multi-evidence questions ("What type of volunteering have John and Maria both done?") and cat 3 holds speculative inference ("Would John be considered a patriotic person?"). Papers must footnote this. Choosing "temporal" as the target used held-out category totals; the dev split agrees (temporal is the weakest dev category, 23/27). All tuning stays on dev.

## Findings so far (dev, offline retrieval recall, `cache:gemma`, limbo_v4 = v6 config)

Graph ablation, recall / full support:

| Variant | LoCoMo 8k | LoCoMo 16k | LongMemEval 8k | LongMemEval 16k |
|---|---|---|---|---|
| v6 (edges + embedding expansion) | **0.957** / 0.926 | **0.992** / 0.983 | 0.926 / 0.872 | 0.966 / 0.926 |
| no edge spreading (`max_hops=0`) | 0.900 / 0.853 | 0.977 / 0.961 | **0.956 / 0.915** | **0.991 / 0.968** |
| no embedding expansion | 0.959 / 0.931 | 0.992 / 0.983 | 0.926 / 0.872 | 0.966 / 0.926 |
| neither | 0.902 / 0.857 | 0.977 / 0.961 | 0.966 / 0.915 | 0.988 / 0.957 |

- Edge spreading helps LoCoMo (short chat turns; neighbours carry context) and hurts LongMemEval (neighbours are long assistant replies that crowd the budget). Embedding expansion adds nothing measurable on either.
- LoCoMo temporal evidence is already retrieved at 8k (recall 1.000, n = 63): LoCoMo temporal errors are answer-side (date reasoning), not retrieval.
- The heuristic benchmark graph is nearly empty beyond structure: one LoCoMo dev conversation has 419 turns, 5 concept nodes and 10 `mentions` edges; the rest is `in session` and `next`.

## Diagnosis: why spreading hurts LongMemEval
Same token budget, different node counts: at 8k the v6 slot holds 37 nodes, the no-spreading slot 62. Edge neighbours on LongMemEval are long assistant replies (and parts of split turns), so spreading spends the budget on few large nodes. A similarity gate on edge-reached nodes (`graph_gate` 0.5 / 0.7 / 0.85) changed nothing: the neighbours are on topic, just long. LoCoMo turns are short, so the cost never shows there.

## Fix: pack by value per token (`LimboConfig.cost_alpha`)
Candidates ordered by score / max(1, est_tokens/100)^alpha before packing; edges stay on.

| Variant | LoCoMo 4k | LoCoMo 8k | LoCoMo 16k | LongMemEval 4k | LongMemEval 8k | LongMemEval 16k |
|---|---|---|---|---|---|---|
| v6 | 0.869 / 0.818 | 0.957 / 0.926 | 0.992 / 0.983 | 0.840 / 0.745 | 0.926 / 0.872 | 0.966 / 0.926 |
| cost_alpha 0.5 | 0.869 / 0.818 | 0.955 / 0.922 | 0.992 / 0.983 | 0.878 / 0.798 | 0.957 / 0.904 | 0.983 / 0.968 |
| **cost_alpha 0.75** | 0.869 / 0.818 | 0.957 / 0.926 | 0.992 / 0.983 | **0.911 / 0.830** | **0.965 / 0.926** | 0.981 / 0.957 |
| cost_alpha 1.0 | 0.869 / 0.818 | 0.957 / 0.926 | 0.992 / 0.983 | 0.910 / 0.830 | 0.959 / 0.915 | 0.981 / 0.957 |
| cost_alpha 1.0 + topics | 0.869 / 0.823 | 0.957 / 0.926 | 0.993 / 0.987 | 0.903 / 0.819 | 0.965 / 0.936 | 0.979 / 0.957 |
| cost_alpha 1.5 | 0.867 / 0.814 | 0.959 / 0.931 | 0.990 / 0.978 | 0.861 / 0.787 | 0.957 / 0.915 | 0.974 / 0.957 |

Selection rule of `evals/configs/frozen.json` (sum of recall + full support at 4k and 8k over the dev benchmarks): cost_alpha 0.75 = 7.202, 1.0 + topics 7.198, 1.0 = 7.184, v6 = 6.953. TaskWorld dev unchanged by cost_alpha 0.75 (4k 0.994 / 0.989, 8k 0.999 / 0.998, leak identical). Topics add a graph feature for no measurable gain; dropped. `days` nodes: no retrieval effect (LoCoMo temporal evidence already found; LongMemEval questions rarely name a date).

## Candidate v7 (not frozen)
v6 + `cost_alpha = 0.75` (retrieval), plus answer-side changes still to be measured with a small dev API run: `annotate` (resolved dates in turn text) and a date-ordered Limbo slot. Adopting `cost_alpha` (a LimboConfig field) needs an ADR.

## v7 dev answer check (AMB, Kimi K3.1 Pro / Mistral Large 4, 16k, dev data only)
- LoCoMo dev sample (101: all 63 temporal + 25% of the rest, conv-26/30): v6 96.0, v7 96.0 (1 fixed, 1 broken). Dev temporal is at ceiling (v6 96.8 vs 85.3 held-out), so LoCoMo dev cannot show a temporal gain.
- The one break was a calendar-week label ("last week [week of 2023-06-26]" for a Sunday July 9 turn) that moved the answer into June; weeks now resolve relative to when said ("the week before 2023-07-09").
- LongMemEval dev (all 101, paired with the v6 dev answers): v6 92.1, v7 93.1 (4 fixed, 3 broken); temporal 23 -> 24, knowledge-update 15 -> 16, multi-session 24 -> 23; median context 8.8k -> 9.1k tokens. Within noise at n = 101.
- Reading so far: at 16k v6 already retrieves 97-99% of evidence, so v7's packing gain shows at small windows (offline +7 recall at 4k), not as 16k answer accuracy. Date ordering fixed the target failure ("order of airlines").

## Vector size (research only, not adopted)
Simulated Matryoshka truncation / int8 / binary on dev retrieval: 768x8bit and 512x8bit match float32; 256 and below lose 2-3 points at 4k/8k. Unal 2026-12-13: keep full float32 768-d vectors until a comprehensive test (beyond dev retrieval) shows no loss.

## Code (on the dev branch, off by default)
- `archive/dates.py` + `tests/unit/test_dates.py`: rule-based date resolution (EN + TR).
- `evals/public/common.py`: graph features `annotate`, `days`, `topics` (`features=` / `ARCHIVE_GRAPH`); `ARCHIVE_GRAPH_W` per-relation weights for ablations.
- `archive/contracts.py`, `archive/limbo/limbo.py`: experimental `graph_gate` and `cost_alpha` (0 = off).

## Owns
`archive/dates.py`, graph-building code in `evals/public/common.py`, `graph_gate` / `cost_alpha` in `archive/contracts.py` and `archive/limbo/limbo.py`, `tests/unit/test_dates.py`, this file, doc lines in `docs/RESULTS.md`.
