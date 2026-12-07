# T-123: query-focused extractive compression of loaded memories

Executor: worker (branch `claude/t-123-query-focused-extractive-d1f2`). Part of T-118 round 2.
Data: TaskWorld dev (seeds 0-4), LoCoMo dev (conv-26, conv-30), LongMemEval dev (ADR-0015 split).
model2vec embedder, memory store, `--jobs 1` throughout (2.4 GB RSS cap on this host).

## Question

Limbo packs whole memory nodes into the token budget. On LongMemEval many nodes are long
assistant replies (split into #pN parts of up to 1,500 chars); most of their text is irrelevant
to the question, yet each costs its full length, so fewer distinct memories fit. If each packed
node keeps only the sentences most relevant to the query (by the run's own embedder, no LLM),
do more gold nodes fit, without dropping the answer-bearing text?

## Method

`evals/conditions/research/compress.py` subclasses `LimboCondition` (v4 config: v2 + relations
auto + short ids) and swaps `archive.limbo.limbo.render_node` for a compressing renderer for
the duration of each load (same pattern as `research/render.py`). Per load:

- Query text = task title + instruction (+ focused step), the same text Limbo searches with.
- Nodes whose text is at or below `min_chars` stay whole.
- Longer nodes: split text into sentences (`[.!?]` followed by whitespace, or a newline;
  no content rules), score each sentence by cosine to the query under the run's embedder
  (one batch per node, cached per node id so the relations pass reuses it), keep the top k
  sentences **in original order**, joined by a space. Header line always kept.
- k = `min(cap, n_sentences)` for the `sentences` cap, `ceil(fraction * n_sentences)` for
  `fraction`, always at least 1 so a long node never loses its whole body.

### Frozen grid (fixed before the first run, 8 configurations)

| Condition | cap_mode | cap_value | min_chars |
|---|---|---|---|
| c_s2_m300 | sentences | 2 | 300 |
| c_s2_m600 | sentences | 2 | 600 |
| c_s4_m300 | sentences | 4 | 300 |
| c_s4_m600 | sentences | 4 | 600 |
| c_f03_m300 | fraction | 0.3 | 300 |
| c_f03_m600 | fraction | 0.3 | 600 |
| c_f05_m300 | fraction | 0.5 | 300 |
| c_f05_m600 | fraction | 0.5 | 600 |

Scoring is embedding-only (BM25 was listed as optional in the brief and was not added;
the frozen grid has no BM25 parameter).

## Guard metric: answer retention

`scripts/research/answer_retention.py`. For each dev question it replays the baseline
`limbo_v4` packing decision (no gold read by the condition, R8), then, only to score:
answer string = the question's `answer` field, case-insensitive (`archive.casefold.fold`).
A question is eligible only when an uncompressed *packed* gold node carried the answer.
Retention = share of eligible questions where a packed gold node still contains the answer
after compression. LoCoMo additionally requires the answer to occur in the evidence dialog
text (per the brief), which is why eligible counts are 38-50 of 231 tasks.

## Results

### TaskWorld dev (5 worlds, 150 tasks, model2vec, windows 4096/8192)

Run: `evals/reports/2026-12-07-9811db5-dev-model2vec-t123.{md,csv}`.

| Window | Condition | All recall | All full support | Tokens | ms | Δ recall vs v4 [CI] |
|---|---|---|---|---|---|---|
| 4096 | limbo_v4 | 0.995 | 0.988 | 1630 | 133.3 | - |
| 4096 | all 8 c_* | 0.995 | 0.988 | 1630 | 124.3-143.6 | +0.0000 [0,0] (all 8) |
| 8192 | limbo_v4 | 1.000 | 0.998 | 4644 | 154.2 | - |
| 8192 | all 8 c_* | 1.000 | 0.998 | 4644 | 145.7-157.4 | +0.0000 [0,0] (all 8) |

Paired bootstrap over 150 tasks: every condition, both windows, both metrics, Δ exactly
0.0000 with CI [0,0]. Compression never triggers: TaskWorld node texts are short. No drop
(R11 gate passed), no cost to TaskWorld.

### LoCoMo dev (2 conversations, 231 tasks, model2vec, windows 4096/8192/16384/32768)

Run: `evals/reports/2026-12-07-ec28d92-locomo-dev-model2vec-t123.{md,csv}`.
Multi-evidence scorecard: `evals/reports/2026-12-07-ec28d92-t123-multi-evidence.md`.

Key structural fact: **no LoCoMo dev node exceeds 600 chars** (longest is 434; longest in
conv-26 is 434 chars). Every `m600` configuration is therefore byte-identical to `limbo_v4`
(recall/full-support/token columns match exactly at all four windows). Only the `m300`
configurations compress anything, and only a handful of nodes sit in the 300-434 char band.

| Window | Condition | All recall | All full support | Multi recall | Multi full | Nodes@4k | ms | Δ all recall vs v4 [CI] |
|---|---|---|---|---|---|---|---|---|
| 4096 | limbo_v4 | 0.742 | 0.688 | 0.507 | 0.278 | 36.0 | 16.8 | - |
| 4096 | c_s2_m300 | 0.755 | 0.701 | 0.526 | 0.296 | 37.7 | 42.0 | +0.013 [+0.002, +0.028] |
| 4096 | c_f05_m300 | 0.748 | 0.693 | 0.516 | 0.278 | 37.1 | 38.6 | +0.006 [+0.000, +0.017] |
| 4096 | c_s4_m300 / c_f03_m300 | 0.746 | 0.688 | 0.507 | 0.259 | 36.7/37.5 | 38.0/44.3 | +0.004 [-0.004, +0.017] |
| 4096 | all m600 | 0.742 | 0.688 | 0.507 | 0.278 | 36.0 | 17.4-19.0 | +0.0000 [0,0] |
| 8192 | limbo_v4 | 0.866 | 0.823 | 0.743 | 0.556 | 95.1 | 22.7 | - |
| 8192 | all 8 c_* | 0.866 | 0.823 | 0.743 | 0.556 | 95.1-100.0 | 21.2-55.0 | +0.0000 [0,0] |
| 16384 | limbo_v4 | 0.947 | 0.922 | 0.901 | 0.796 | - | 30.2 | - |
| 16384 | all m300 | 0.951 | 0.926 | 0.901 | 0.796 | - | 56.8-78.4 | +0.004 [+0.000, +0.013] |
| 16384 | all m600 | 0.947 | 0.922 | 0.901 | 0.796 | - | 27.2-32.8 | +0.0000 [0,0] |
| 32768 | limbo_v4 | 0.999 | 0.996 | 0.994 | 0.981 | - | 37.1 | - |
| 32768 | c_f03_m300 / c_f05_m300 | 1.000 | 1.000 | 1.000 | 1.000 | - | 73.5/78.7 | +0.001 [+0.000, +0.006] |
| 32768 | c_s2_m300 | 1.000 | 1.000 | 1.000 | 1.000 | - | 79.0 | +0.001 [+0.000, +0.006] |
| 32768 | c_s4_m300 | 0.999 | 0.996 | 0.994 | 0.981 | - | 77.7 | +0.0000 [0,0] |
| 32768 | all m600 | 0.999 | 0.996 | 0.994 | 0.981 | - | 37.5-43.3 | +0.0000 [0,0] |

Note on sign conventions: `evals.report`'s own paired section prints baseline-minus-condition
(so a negative number there = condition better). The table above is condition-minus-baseline;
positive = compression better. `c_s2_m300` at 4k is +1.3 points of all-question recall
(CI [+0.002, +0.028] excludes 0); multi-evidence recall +0.019 [0, +0.046], multi full
support +0.019 [0, +0.074] (lower bound at 0). Everywhere else differences are 0 or
single-task effects of +0.004 to +0.006.

Mechanism: compression fits more nodes into the same budget (c_s2_m300 loads 37.7 nodes at
4k vs 36.0 baseline, +4.7%), and at 16k/32k a few extra gold turns land. Retention stays
1.000 everywhere, so the gains are not bought by cutting evidence.

### Answer retention (guard)

Run: `evals/reports/2026-12-07-ec28d92-locomo-retention-t123.{md,csv}` (LoCoMo, 4 windows),
`evals/reports/2026-12-07-a1876ea-longmemeval-retention-t123cal.{md,csv}` (LongMemEval,
first 5 dev questions, 4096/8192).

| Suite | Windows | Eligible questions | Retention, all 8 configs |
|---|---|---|---|
| LoCoMo dev | 4096 | 38 | 1.000 |
| LoCoMo dev | 8192 | 42 | 1.000 |
| LoCoMo dev | 16384 | 47 | 1.000 |
| LoCoMo dev | 32768 | 50 | 1.000 |
| LongMemEval dev (5-question calibration) | 4096 | 2 | 1.000 |
| LongMemEval dev (5-question calibration) | 8192 | 3 | 1.000 |

No configuration loses any answer retention on the measured questions; the >2-point drop
rule is not triggered anywhere.

### LongMemEval dev: measured only on a 5-question calibration (memory cap)

This host's RSS ceiling (2.4 GB) is below the combined floor of loading model2vec
(2.23 GB) plus parsing the 277 MB LongMemEval JSON (2.15 GB) plus building worlds and
running 9 conditions; the one full-grid attempt was killed by the platform. Measured
subset instead: `evals/reports/2026-12-07-ca5c698-longmemeval-dev-model2vec-t123cal.{md,csv}`
(first 5 dev questions, 4096/8192, `limbo_v4` vs `c_s2_m300` vs `c_f03_m300`).
This subset is dominated by `single-session-user` questions and is **not** a substitute
for the full dev run.

| Window | Condition | All recall | All full support | Nodes loaded | Tokens | ms |
|---|---|---|---|---|---|---|
| 4096 | limbo_v4 | 0.400 | 0.400 | 42.8 | 1680 | 123.2 |
| 4096 | c_s2_m300 | 0.400 | 0.400 | 51.4 | 1677 | 756.4 |
| 4096 | c_f03_m300 | 0.400 | 0.400 | 47.8 | 1677 | 547.9 |
| 8192 | limbo_v4 | 0.467 | 0.400 | 86.6 | 4731 | 79.8 |
| 8192 | c_s2_m300 | 0.467 | 0.400 | 107.4 | 4724 | 1777.2 |
| 8192 | c_f03_m300 | 0.467 | 0.400 | 98.2 | 4728 | 510.5 |

On these five questions compression fits **+20-24% more nodes** into the same budget
(51.4 vs 42.8 at 4k; 107.4 vs 86.6 at 8k) at identical recall and full support (paired Δ
exactly 0). Node-count lift is the intended mechanism working on the long-part nodes;
whether it converts into recall on the other question types (which carry more gold parts)
needs the full run.

## Cost

Per-load `ms` (includes Limbo ranking, identical across conditions, plus sentence embedding):

| Suite, window | limbo_v4 | best c_* | worst c_* |
|---|---|---|---|
| TaskWorld 4k/8k | 133 / 154 | 124 / 146 | 144 / 157 |
| LoCoMo 4k | 16.8 | 17.4 | 44.3 |
| LoCoMo 8k | 22.7 | 21.2 | 55.0 |
| LoCoMo 16k/32k | 30.2 / 37.1 | 27.2 / 37.5 | 78.4 / 79.0 |
| LongMemEval 5q 4k | 123.2 | 547.9 | 756.4 |
| LongMemEval 5q 8k | 79.8 | 510.5 | 1777.2 |

Compression is neutral-to-cheap on TaskWorld (never fires) and cheap on LoCoMo (few long
nodes). On LongMemEval it is the dominant per-load cost: +0.4-1.7 s/load on the calibration
subset, i.e. above the protocol's 100 ms/query budget on the worlds with many long parts.
Sentences are embedded in one batch per node and cached per load; the cost scales with
(total long-node characters per load) x (how many candidate nodes are long), which is
largest exactly on LongMemEval's split assistant replies. Any adoption on LongMemEval must
quote this next to its recall gain; if the recall gain does not materialise on the full
run, the latency alone rules it out.

No ingest cost: compression happens only at load time; store writes are unchanged (the
guard measures baseline ingest only once per world, shared by all configs).

## Verdict: promising (LongMemEval undecided pending the full run)

- **TaskWorld**: adopt-safe, no change at all (Δ = 0 everywhere).
- **LoCoMo**: `m600` variants are a no-op; `m300` variants are neutral-to-slightly-positive
  (best: `c_s2_m300`, +1.3 pts all recall at 4k with CI clear of 0, retention 1.000). The
  signal is real but small and concentrated at the smallest window.
- **LongMemEval**: the node-count mechanism works (+20-24% more nodes on the 5-question
  subset) but recall conversion is unproven; latency there is the highest of any condition
  in this round. The full dev run on the larger machine decides adopt vs drop.

If the full LongMemEval run shows `c_s2_m300` at or above baseline recall with retention
still >= 0.98, `c_s2_m300` is the adopt candidate; otherwise drop the whole family
(no configuration wins consistently enough elsewhere to justify the load-time cost).

## Commands

TaskWorld dev (run here, done):
```
HF_HUB_OFFLINE=1 env/bin/python -m evals.run --suite dev --embedder model2vec \
  --windows 4096,8192 \
  --conditions limbo_v4,c_s2_m300,c_s2_m600,c_s4_m300,c_s4_m600,c_f03_m300,c_f03_m600,c_f05_m300,c_f05_m600 \
  --jobs 1 --store memory --tag t123
```

LoCoMo dev (run here, done):
```
HF_HUB_OFFLINE=1 env/bin/python -m evals.run --suite locomo --split dev --embedder model2vec \
  --windows 4096,8192,16384,32768 \
  --conditions limbo_v4,c_s2_m300,c_s2_m600,c_s4_m300,c_s4_m600,c_f03_m300,c_f03_m600,c_f05_m300,c_f05_m600 \
  --jobs 1 --store memory --tag t123
```

**LongMemEval dev (run on the larger machine):**
```
HF_HUB_OFFLINE=1 env/bin/python -m evals.run --suite longmemeval --split dev --embedder model2vec \
  --windows 4096,8192,16384,32768 \
  --conditions limbo_v4,c_s2_m300,c_s2_m600,c_s4_m300,c_s4_m600,c_f03_m300,c_f03_m600,c_f05_m300,c_f05_m600 \
  --jobs 2 --store memory --tag t123
```

**Answer retention on LongMemEval dev (larger machine):**
```
HF_HUB_OFFLINE=1 env/bin/python scripts/research/answer_retention.py \
  --suite longmemeval --embedder model2vec --windows 4096,8192,16384,32768 --tag t123
```

Then the paired scorecard:
```
env/bin/python -m evals.multi_evidence \
  --runs evals/reports/<lme>.csv evals/reports/2026-12-07-ec28d92-locomo-dev-model2vec-t123.csv \
        evals/reports/2026-12-07-9811db5-dev-model2vec-t123.csv \
  --baseline limbo_v4 --score --label "T-123 compression" --out evals/reports/<date>-t123-multi-evidence.md
```

## Threats to validity / limitations

- LongMemEval full dev is unmeasured here (memory cap); the 5-question subset is skewed to
  `single-session-user` and must not be quoted as the dev result.
- Retention is a string-containment guard, not an answer-accuracy measure: a paraphrase
  answer that survives compression in a different wording still counts as retained, and a
  correct answer whose exact string was dropped counts as lost even if a model could
  re-derive it. It is the required conservative guard, nothing more.
- LoCoMo eligible questions (38-50) are those whose answer string occurs verbatim in an
  evidence dialog; this subset is easier than the full 231 and the retention 1.000 there
  does not bound losses on other questions.
- TaskWorld's nodes being too short to compress means TaskWorld contributes only a
  no-harm check, no evidence of benefit.
- All numbers are dev only (R8); no test split was touched. No LLM was called; scoring uses
  only the run's own embedder.

## Manager addendum: LongMemEval dev measured (2026-12-07), verdict **drop**

Run on a larger machine with the commands above (`evals/reports/2026-12-07-7d932ff-longmemeval-dev-model2vec-t123.{md,csv}`, `...-longmemeval-retention-t123.{md,csv}`).

| Condition | Recall 4k / 8k / 16k / 32k | Preload ms 4k / 32k | Answer retention 4k / 8k / 16k / 32k |
|---|---|---|---|
| limbo_v4 (v5) | 0.737 / 0.840 / 0.940 / 0.954 | 20 / 35 | 1.000 (reference) |
| c_s2_m300 (best recall) | 0.779 / 0.854 / 0.951 / 0.980 | 198 / 654 | 0.857 / 0.871 / 0.895 / 0.897 |
| c_s4_m600 / c_f05_m600 (most retention) | 0.758 / 0.845 / 0.949 / 0.964 ; 0.748 / 0.840 / 0.940 / 0.956 | 153 / 565-582 | 0.929 / 0.935 / 0.947 / 0.949 |

Every configuration loses the answer string in 5-14% of eligible questions (guard: at most 2 points), so the node-level recall gain is partly illusory: the node counts as loaded after its answer sentence was cut. Preload also becomes 8-19x slower (153-654 ms vs 20-35 ms), past the 100 ms limit. **Drop**; the code stays as a documented negative result.
