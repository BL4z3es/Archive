# T-114: selection and packing for multi-evidence recall

Status: **PARTIAL; TaskWorld pending, run by manager.** The complete LoCoMo
and LongMemEval dev grids and the TaskWorld baseline budget diagnostic are
measured. The TaskWorld grid and the TaskWorld/LongMemEval field audits are
pending manager runs after this service hit its memory cap. All comparisons use
dev splits only, with model2vec, in-memory stores and windows 4096 and 8192.
No condition reads gold, benchmark answers or benchmark metadata.

## 1. Budget diagnostic first

The diagnostics are separate gold-aware scripts outside the repository
(`$TMPDIR/t114/diagnose.py` and the streaming replacement
`$TMPDIR/t114/stream_diagnostic.py`). They read only the named dev suites and
replay the unmodified Limbo conditions. Gold is never available to any
`r_packing_*` condition. The first non-streaming TaskWorld attempt was stopped
because it repeated expensive rendering; the streaming version captures the
same quantities while the baseline is already loading.

### LoCoMo dev, all 231 questions, 54 multi-evidence questions

| Condition | Window | Mean loaded | Mean pool | Mean candidates | Tokens per loaded node | Relation tokens per node | Relation share of loaded tokens | Mean skipped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| limbo | 4096 | 21.44 | 189.16 | 193.03 | 81.34 | 28.97 | 35.62% | 167.72 |
| limbo | 8192 | 57.63 | 189.16 | 193.03 | 83.50 | 28.99 | 34.72% | 131.53 |
| limbo_v2 | 4096 | 21.45 | 332.43 | 193.03 | 81.32 | 28.97 | 35.63% | 310.98 |
| limbo_v2 | 8192 | 57.28 | 360.18 | 275.01 | 84.08 | 29.01 | 34.50% | 302.90 |

| Condition | Window | Multi-evidence micro recall | Gold in pool but not packed | Gold absent from pool | Gold excluded by min_score | Median rank of gold in pool |
|---|---:|---:|---:|---:|---:|---:|
| limbo | 4096 | 0.424 | 37 | 39 | 0 | 8 |
| limbo | 8192 | 0.614 | 12 | 39 | 0 | 8 |
| limbo_v2 | 4096 | 0.424 | 73 | 3 | 0 | 12 |
| limbo_v2 | 8192 | 0.636 | 47 | 1 | 0 | 12.5 |

The cost figures count `render_node(...)+"\n"` with the runner's
`CharTokenCounter`. Relation cost is the difference from the same block with no
relations; it includes the small rounding interaction from removing that line.
Skipped is candidate-pool size minus loaded nodes. Recall in this diagnostic is
micro recall across gold nodes; the scorecard below uses the protocol's mean of
per-task recall.

**Decision.** Relations consume roughly one third of the rendering budget, so
rendering 0, 1 or 2 relations is promising. At v1, absent evidence remains a
large limitation, especially at 8192. V2's backfill brings almost all missed
LoCoMo evidence into its pool but does not bring it into the packed prefix.
Thus selection and ranking have room to help on v2. No missed gold was removed
by `min_score` after it had entered Limbo's candidate list.

### TaskWorld dev, 5 seeds, 523 load points, 373 multi-evidence load points

| Condition | Window | Mean loaded | Mean pool | Mean candidates | Tokens per loaded node | Relation tokens per node | Relation share of loaded tokens | Mean skipped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| limbo | 4096 | 32.76 | 1437.39 | 1624.61 | 51.86 | 25.89 | 49.91% | 1404.64 |
| limbo | 8192 | 89.85 | 1437.39 | 1624.61 | 53.09 | 26.55 | 50.00% | 1347.55 |
| limbo_v2 | 4096 | 32.86 | 1636.06 | 1624.61 | 51.76 | 25.80 | 49.85% | 1603.20 |
| limbo_v2 | 8192 | 91.94 | 1875.55 | 1898.47 | 51.91 | 25.66 | 49.43% | 1783.60 |

| Condition | Window | Multi-evidence micro recall | Gold in pool but not packed | Gold absent from pool | Gold excluded by min_score | Median rank of gold in pool |
|---|---:|---:|---:|---:|---:|---:|
| limbo | 4096 | 0.908 | 113 | 87 | 22 | 44 |
| limbo | 8192 | 0.997 | 3 | 87 | 22 | 44 |
| limbo_v2 | 4096 | 0.908 | 113 | 87 | 22 | 44 |
| limbo_v2 | 8192 | 0.991 | 11 | 69 | 17 | 56.5 |

TaskWorld uses explicit refs, whose loadable nodes can enter the rendered load
through Limbo's ref reasons without appearing in the `sc.act` candidate list.
The streaming diagnostic's relation-cost rows omit those uncommon ref-only
blocks, so the reported relation share is a lower bound; total loaded tokens
are always measured from the exact rendered blocks. LoCoMo has no such refs and
needs no such adjustment. TaskWorld diagnostic units are load points because
TaskWorld tasks have steps; the scorecard correctly averages load points within
each task first.

TaskWorld's 8k v1 misses are dominated by pool absence rather than packing,
while its relations take about half the rendering cost. It is therefore an
important check against assuming that cheaper rendering alone fixes retrieval.

TaskWorld's baseline diagnostic is measured; its method grid is pending. The
LongMemEval budget diagnostic and field audit are pending, run by manager.
Method grids below are complete for LoCoMo and LongMemEval.

## 2. Experimental design

All selection methods use the v2 candidate pool unless explicitly labelled as a
pool variant. The local first-fit packer mirrors
`evals/conditions.packing.pack`, using the runner's counter and retaining the
full `render_node` header and text of every loaded node. Its only text change is
the allowed 0, 1 or 2 relation lines instead of 4. Scored candidates, not
backfill, remain the preferred neighbours when selecting relations, matching
Limbo exactly.

`r_packing_pool_v1` and `r_packing_pool_v2` are controls. Unit tests verify
byte-for-byte equality with `limbo` and `limbo_v2` on the smoke world over
budgets 0, 1, 10, 100, 1000 and 100000, using the hashing embedder.

The parameter grid was declared before the first research-condition run. Each
variant is a separately registered condition; there are three values for every
method parameter. Values are visible in condition names.

| Family | Registered parameterisations |
|---|---|
| Rendering | `r_packing_render{0,1,2}` |
| MMR | `r_packing_mmr{50,70,90}`: lambda 0.50, 0.70, 0.90 |
| Coverage | `r_packing_coverage{25,50,75}`: relevance alpha 0.25, 0.50, 0.75 |
| Density | `r_packing_density{0,50,100}`: density 0, 0.50, 1.00 |
| Dedup | `r_packing_dedup{95,98,100}`: cosine 0.95, 0.98, 1.00 |
| Pool | `r_packing_pool_v1`, `r_packing_pool_v2`, `r_packing_pool_wide` |
| RRF | `r_packing_rrf{20,60,100}`: k 20, 60, 100 |
| Quotas | `r_packing_quota{25,50,75}`: total soft reserve 0.25, 0.50, 0.75 |

The wide pool uses `seed_k=16`, `min_score=0`, `backfill_k=400`; v1 uses
`seed_k=8`, `min_score=0.05`, `backfill_k=0`, `seed_tokens=0`; v2 uses the
frozen `seed_k=8`, `min_score=0.05`, `backfill_k=200`, `seed_tokens=250`.
These are three predeclared pool parameterisations, not a silently tuned grid.

## 3. Methods and sources

### 3.1 Token-efficient rendering

**Idea.** Spend fewer tokens on relation labels so more complete evidence nodes
fit. This is a budgeted extractive rendering choice, informed by Lin and Bilmes
(2010), [Multi-document Summarization via Budgeted Maximization of Submodular
Functions](https://aclanthology.org/N10-1134). It does not claim that the paper
studied Archive relation lines.

**Implementation.** 0, 1 or 2 calls' worth of `node_relations` output, with the
same preferred-neighbour ordering. Full header and full node text are kept.
The v2 pool and Limbo order do not change.

**Results.** `render0` versus `limbo` on the two completed suites. Every delta
is a paired mean difference with a 95% bootstrap CI over tasks. Tokens are the
mean tokens actually used; all-task full support is in the generated scorecard.

| Suite, window | Multi recall, render0 vs limbo | Multi full support | All-task recall | Tokens, render0 vs limbo |
|---|---|---|---|---|
| LoCoMo 4096 | 0.489 vs 0.447, +0.041 [+0.014,+0.072] | 0.259 vs 0.222, +0.037 [0.000,+0.093] | 0.725 vs 0.685, +0.040 [+0.018,+0.064] | 1695 vs 1689 |
| LoCoMo 8192 | 0.743 vs 0.631, +0.113 [+0.056,+0.174] | 0.556 vs 0.426, +0.130 [+0.037,+0.222] | 0.853 vs 0.810, +0.044 [+0.019,+0.071] | 4745 vs 4743 |
| LongMemEval 4096 | 0.516 vs 0.383, +0.133 [+0.062,+0.214] | 0.312 vs 0.156, +0.156 [+0.062,+0.281] | 0.633 vs 0.503, +0.130 [+0.076,+0.194] | 1677 vs 1680 |
| LongMemEval 8192 | 0.679 vs 0.592, +0.087 [+0.036,+0.145] | 0.438 vs 0.406, +0.031 [0.000,+0.094] | 0.816 vs 0.691, +0.125 [+0.071,+0.189] | 4731 vs 4741 |

TaskWorld: **pending, run by manager**. No claim is made about its metrics.
The two-suite selection score is 3.991 for `render0`, versus 3.263 for `limbo`
and 3.221 for `limbo_v2`. This is not the required three-suite score.

**T-111 bar:** **not yet determined.** On both completed suites and both
windows, render0 gains multi-evidence recall/full support and all-task recall.
The required TaskWorld no-loss check is still missing. It must not be called a
pass until that run completes; any TaskWorld loss will be reported plainly.

**Why it fits more evidence.** It changes only rendering, not Limbo's pool or
order: zero relation lines instead of four, while preserving every included
node's header and full text. The saved tokens let first-fit packing reach
farther down the same list. In the completed LoCoMo audit, mean loaded nodes
rise from 21.437 to 33.394 at 4k (+55.8%), and from 57.628 to 87.541 at 8k
(+51.9%). Aggregate relation tokens per baseline loaded node are 28.99.
The render0 condition uses v2, so the audit's direct v1 comparison also
includes v2 backfill; it is a cost/field audit, not a new recall metric.

**Fields dropped, and the relation-line correction.** `render_node` writes
`[kind] label (id=...)` plus full node text. It never writes `valid_from`, a
version timestamp, `lang`, or node attrs. Public-turn dates are in labels such
as speaker @ YYYY-MM-DD, and those labels are retained byte-for-byte. Render0
therefore drops no date field. Its only dropped fields are relation triples:
direction, relation label and neighbour label, up to four triples per node.
Dates appearing only in a neighbour's label are lost when that relation line
is removed; dates in the loaded node's own label/text are not. A temporal
answer needing a relation or a neighbouring turn not otherwise loaded could
lose useful information, which retrieval recall cannot detect.

The first audit pass mistakenly reconstructed relation preferences from loaded
IDs rather than Limbo's candidate set and measured render0 with four relation
lines instead of zero. Its relation counts are not used here. The corrected
audit uses scored candidates as preferred neighbours, exact Limbo blocks for
the baseline, and bare blocks with zero relations for render0. Its raw LoCoMo
output contains public-benchmark text and remains outside the repository (R12);
only aggregates are recorded here. Corrected TaskWorld and LongMemEval audits
are **pending, run by manager** using the committed script.

**Verdict.** **The only manager candidate so far.** It improves both measured
suites at both windows and preserves node headers, ids, full text and dates in
labels/text. Relation information is deliberately discarded, so downstream
answer-quality checks remain necessary, as does the TaskWorld no-loss result.

### 3.2 Maximal Marginal Relevance

**Idea.** Greedily maximise lambda times normalised Limbo relevance minus
(1-lambda) times maximum similarity to an already selected node. Source:
Carbonell and Goldstein (1998), [The Use of MMR, Diversity-Based Reranking for
Reordering Documents and Producing Summaries](https://ir.webis.de/anthology/publications/rec+conf+sigir+CarbonellG98).

**Implementation.** Min-max normalise the scores within the v2 pool. Cosine
similarity uses only vectors already stored by the run's embedder; negative
similarity is clipped at zero. Ties use node id. Lambda is 0.50, 0.70 or 0.90.
Selection order changes; text and candidate membership do not.

**Results.** LoCoMo multi recall / full support, 4k then 8k: lambda 0.50 gives
0.410/0.148, 0.585/0.407; lambda 0.70 gives 0.460/0.222, 0.634/0.444; lambda
0.90 gives 0.469/0.241, 0.640/0.407. At 4k lambda 0.90 gains +0.022 multi
recall [0.000,+0.050] and +0.019 full support [0.000,+0.056] versus `limbo`;
at 8k its CIs include zero for both. LongMemEval is negative: multi recall/full
support is 0.284/0.062, 0.438/0.156 at lambda 0.50, 0.341/0.094, 0.472/0.219
at lambda 0.70, and 0.383/0.156, 0.566/0.344 at lambda 0.90. Even the best
MMR loses multi recall at 8k. Latency on LongMemEval is about 170-216 ms/load.

**Verdict.** **Drop MMR as a standalone candidate.** It sometimes helps LoCoMo
at 4k but loses on LongMemEval, so it fails the no-loss bar. Any future MMR
combination must be separately validated and cannot be justified by LoCoMo
alone. Full TaskWorld results are pending manager.

### 3.3 Query-facet coverage

**Idea.** Prevent one facet from taking the budget by adding a
 diminishing-returns coverage term to Limbo relevance. Source: Lin and Bilmes
(2011), [A Class of Submodular Functions for Document Summarization](https://aclanthology.org/P11-1052/).
The specific query-term instantiation here is ours, not a reproduction of their
sentence-selection features.

**Implementation.** Facets are folded query tokens of length at least 2, minus a
small fixed English/Turkish stopword list, weighted by
`log(1 + N / document_frequency)`. Document frequencies are built in `setup`
from public store contents. A candidate's first coverage of a facet gains its
full weight; later coverage gains zero. Greedily maximise
`alpha * normalised_relevance + (1-alpha) * coverage_gain`. Alpha is 0.25,
0.50 or 0.75. The coverage objective is monotone submodular; relevance is a
modular additive term. Cost-aware submodular optimisation is not claimed.

**Results.** On LoCoMo all alpha values give the same loads: multi recall/full
support 0.457/0.222 at 4k and 0.635/0.426 at 8k; the 4k multi-recall gain is
+0.010 [0.000,+0.026]. LongMemEval reverses that result: alpha 0.25/0.50
gives 0.228/0.094 at 4k and 0.537/0.281 at 8k; alpha 0.75 gives 0.232/0.094
and 0.537/0.281. At 4k multi recall falls -0.155 [-0.270,-0.029] for alpha
0.25; at 8k full support falls -0.125 [-0.250,-0.031]. Some all-task means
improve but that does not repair the multi-evidence loss. Latency is about
56-70 ms/load on LongMemEval after the output-equivalent lazy-greedy change.

**Verdict.** **Drop.** Coverage is not a safe no-loss method: it buys a small
LoCoMo 4k gain with substantial LongMemEval multi-evidence losses.

### 3.4 Value-density packing

**Idea.** Favour evidence that contributes more score per rendered token. The
classical value/weight greedy idea comes from Dantzig (1957),
[Discrete-Variable Extremum Problems](https://econpapers.repec.org/RePEc:inm:oropre:v:5:y:1957:i:2:p:266-288).
This implementation is a greedy heuristic, not an exact 0/1 knapsack optimum.

**Implementation.** Render each v2 candidate once to get its token cost. Sort
by a mix of min-max normalised Limbo score and nonnegative score divided by
cost, then first-fit pack. Density is 0, 0.50 or 1.00. The zero variant is the
normalised-score control; it differs from raw Limbo order only by ties.

**Results.** LoCoMo multi recall / full support at density 1 is 0.358/0.130
at 4k and 0.516/0.315 at 8k, versus `limbo` 0.447/0.222 and 0.631/0.426.
Its multi-recall deltas are -0.090 [-0.147,-0.039] and -0.115 [-0.192,-0.044].
LongMemEval gives 0.253/0.094 at 4k and 0.422/0.188 at 8k, versus baseline
0.383/0.156 and 0.592/0.406. Density 0.50 leaves target metrics at v2 levels;
density 0 is the normalised-score control. Latency is about 64-77 ms/load on
LongMemEval.

**Verdict.** **Drop pure density; no reason to combine the mixture.** Score
per token selects short nodes instead of needed evidence. This negative result
concerns this greedy proxy, not a claim about exact knapsack optimisation.

### 3.5 Near-duplicate removal

**Idea.** Do not let duplicate or almost duplicate evidence consume the budget.
Source: Broder (1997), [On the Resemblance and Containment of Documents](https://www.cs.princeton.edu/courses/archive/spring13/cos598C/broder97resemblance.pdf).
The vector-threshold instantiation is ours, not Broder's shingle resemblance
algorithm.

**Implementation.** Walk the v2 pool in Limbo order. Drop exact matches of the
full folded node text (or label when text is empty), then candidates whose
cosine similarity to any retained candidate is at least 0.95, 0.98 or 1.00.
Retained order is otherwise unchanged.

**Results.** Threshold 0.98 and 1.00 reproduce v2 on LoCoMo: multi
recall/full support 0.447/0.222 at 4k, 0.635/0.426 at 8k. Threshold 0.95
matches at 4k but falls to 0.626/0.407 at 8k. LongMemEval also does not
improve on its baseline: all thresholds give multi recall 0.383 at 4k and
0.581 at 8k, versus `limbo` 0.383/0.592. It is expensive: about 190-319 ms/load
on LongMemEval, versus 34-43 ms for `limbo`.

**Verdict.** **Drop.** Near-duplicate removal is mostly a no-op on the measured
suites and does not raise the target; it adds substantial latency.

### 3.6 Pool size versus order

**Idea.** Separate missing evidence caused by candidate generation from missing
evidence caused by packing. This uses the existing v1 and v2 designs, not a new
retrieval model.

**Implementation.** Three controls: v1, v2, and wide v2 with doubled seed and
backfill sizes and no score threshold. All use Limbo's order and four relation
lines. The diagnostic above already shows that v2 repairs pool membership much
more than packed recall on LoCoMo.

**Results.** V1/v2 controls match their baselines. On LoCoMo the wide pool
gives 0.447/0.241 multi recall/full support at 4k and 0.635/0.426 at 8k; it
lowers all-task recall from v2's 0.685 to 0.650 at 4k. On LongMemEval it gives
0.357/0.094 at 4k and 0.576/0.375 at 8k, versus v1's 0.383/0.156 and
0.592/0.406. V2 improves LongMemEval all-task recall at 8k from 0.691 to
0.760 but does not improve the target.

**Verdict.** **Keep v2 as the base pool; drop the wide pool.** Pool widening
alone does not fix packing and can hurt both target and all-task recall.

### 3.7 Component rank fusion

**Idea.** Combine Limbo's similarity, graph activation and text evidence by
rank rather than weighted raw scores. Source: Cormack, Clarke and Büttcher
(2009), [Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank
Learning Methods](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf).

**Implementation.** For scored v2 candidates, sum `1/(k+rank)` over the three
internal component lists. A missing component contributes zero. The v2 backfill
list is retained after the fused scored list and is not treated as a fused
component. This is the only condition family that intentionally replaces
Limbo's scored ranking. k is 20, 60 or 100.

**Results.** On LoCoMo, k100 gives multi recall/full support 0.452/0.241 at
4k and 0.649/0.444 at 8k, with all-task recall never above baseline. On
LongMemEval it gives 0.378/0.125 at 4k and 0.498/0.250 at 8k, versus baseline
0.383/0.156 and 0.592/0.406. At 8k multi recall falls -0.094 [-0.184,-0.015]
and full support -0.156 [-0.281,-0.062]. k20 and k60 are also negative.
Latency is about 72-100 ms/load on LongMemEval.

**Verdict.** **Drop RRF.** Its small LoCoMo gains do not transfer to
LongMemEval; it fails the no-loss requirement.

### 3.8 Per-source quotas

**Idea.** Protect candidates discovered by each retrieval route from being
crowded out. The general explicit-diversification motivation follows Agrawal,
Gollapudi, Halverson and Ieong (2009), [Diversifying Search Results](https://www.microsoft.com/en-us/research/wp-content/uploads/2009/02/diversifying-wsdm09.pdf).
Per-source token quotas are our implementation, not their taxonomy model.

**Implementation.** Label a candidate `knn` if it has a kNN or ref reason,
`text` if it has a text reason, otherwise `graph` (including edge/near
expansion and non-scored backfill). Scan these groups in that order with a soft
allowance of `budget * reserve / 3` each, then fill all remaining space in the
original Limbo order. Reserve is 0.25, 0.50 or 0.75. The final scan reuses
unused allowances and cannot exceed budget.

**Results.** Reserve 0.25 and 0.50 reproduce v2 on LoCoMo. Reserve 0.75
changes only full support at 4k, +0.019 [0.000,+0.056] versus `limbo`. On
LongMemEval reserve 0.25 gives multi recall/full support 0.409/0.188 at 4k,
+0.026 [0.000,+0.062] and +0.031 [0.000,+0.094], but matches v2 at 8k. Reserve
0.75 drops to 0.362/0.094 at 4k. Latency is about 53-72 ms/load on
LongMemEval.

**Verdict.** **Do not select quotas.** Reserve 0.25 is a possible future
sensitivity check, but it does not improve the target on LoCoMo and is not a
consistent gain over `limbo`.

## 4. Cross-suite scorecard and ranked shortlist

The two-suite scorecard is
`evals/reports/2026-11-26-04abd44-research-packing.md`, generated with
`python -m evals.multi_evidence --score` from the completed 12,012-row LoCoMo
and 4,888-row LongMemEval CSVs. It includes all 24 research parameterisations,
`limbo`, `limbo_v2`, paired bootstrap CIs, latency and summed score. The
LoCoMo-only original is `evals/reports/2026-11-24-0ba7113-research-packing.md`.
**TaskWorld is not in these scorecards; the three-suite acceptance report is
still pending.** No test split was run.

| Rank | Manager action | Two-suite multi recall + full support | Evidence and limitation |
|---|---|---:|---|
| 1 | **Only candidate: `r_packing_render0`** | **3.991** vs limbo 3.263, v2 3.221 | Gains on both measured suites; TaskWorld and relation-loss risk still open |
| 2 | **Use v2 as the base pool** | 3.221 | Wider pool does not improve target and hurts some all-task metrics |
| 3 | **No other selection for now** | See full scorecard | MMR, coverage, density, dedup, RRF and quotas do not consistently help |

### Optimisation and regression verification

The committed selector implementations use matrix similarity updates for MMR,
lazy greedy selection for coverage, batched similarity checks for dedup, and
Limbo's monotone-counter render-skip bound. Their method parameters and
selection semantics did not change. The full optimised LoCoMo rerun has zero
non-latency differences in all 12,012 rows against the original CSV. Smoke
checks against the original implementation also matched exactly for all nine
MMR/coverage/dedup parameterisations across four budgets.

Earlier unoptimised TaskWorld and LongMemEval attempts timed out without CSVs.
The successful completed grids use the verified optimised implementation.
Latency remains a shared-host measurement, not an isolated microbenchmark.

### Incomplete work handed to manager

The TaskWorld grid never completed a CSV in this service, including a
single-worker attempt that hit the background time limit. The manager reported
2,470 MB usage over a 2,457 MB service cap and moved remaining grid runs to
their machine. The corrected TaskWorld and LongMemEval field audits are also
incomplete and are marked pending manager. No further runs were launched after
that handoff instruction. No TaskWorld or LongMemEval raw audit JSONL is
committed; the completed LoCoMo raw JSONL is also excluded under R12.

## 5. Considered and skipped, or out of scope

- **Exact dynamic-programming knapsack:** considered. The token budget is
  integer and could make a naive exact solver expensive; more importantly it
  would optimise proxy score, not measured evidence support. Greedy density was
  selected for a cheap interpretable comparison.
- **Semantic facet induction or latent topic quotas:** skipped. A learned topic
  model or clustering procedure would add modelling assumptions and substantial
  compute. Query terms, source labels and existing graph/vector evidence are a
  cleaner no-extra-model comparison. Query expansion and graph diversification
  belong to T-112 and T-113, not this module.
- **BRIEF evidence compression:** out of scope. Li et al. (2025),
  [BRIEF: Bridging Retrieval and Inference for Multi-hop Reasoning via
  Compression](https://arxiv.org/html/2410.15277v2) uses a learned compressor
  for query-aware multi-hop summaries. It adds a model and would replace full
  evidence text, contrary to this task's rendering constraint.
- **Cross-encoder or LLM reranking:** out of scope. Both require an additional
  model and often network inference. T-111 already treats the reranker as an
  upper-bound comparison, not an allowed method here.
- **LLM query decomposition or answer-aware packing:** out of scope. It needs
  an LLM and, in the answer-aware case, risks using unavailable evidence labels.

## 6. Verification

- Initial fast suite: `env/bin/python -m pytest -q -m "not slow"` -> passed
  (before the research module was added).
- Research tests: `env/bin/python -m pytest -q tests/evals/test_research_packing.py`
  -> 29 passed.
- Ruff on owned Python files -> passed; formatting passed.
- Full fast suite after integration: `env/bin/python -m pytest -q -m "not slow"`
  -> passed; collection reports 191 fast tests, with one slow test skipped.
- Repository-wide `env/bin/python -m ruff check . && env/bin/python -m ruff format --check .`
  -> passed, 156 files already formatted.
- Original vs optimised LoCoMo CSV comparison: 12,012 rows, **zero differences**
  in every non-latency field.
- LoCoMo field audit: 462 load points completed (231 tasks x two windows).
- TaskWorld grid: no completed CSV; **pending, run by manager**.
- Corrected TaskWorld and LongMemEval field audits: **pending, run by manager**.
- Final handoff `env/bin/python -m ruff check evals/conditions/research/packing.py tests/evals/test_research_packing.py context/research/T-114-field-audit.py`
  -> passed.
- Final handoff `env/bin/python -m ruff format --check ...` -> passed,
  3 files already formatted.
- Final handoff `env/bin/python -m pytest -q tests/evals/test_research_packing.py`
  -> 29 passed.

## 7. Manager reproduction commands

Run from the repository root, with the public data in `evals/data/` and the
model cached. Use dev splits only. The conditions below are all 24 declared
variants plus `limbo` and `limbo_v2`; no new parameter values are added.

```bash
export HF_HUB_OFFLINE=1
export OUT="$TMPDIR/t114-manager"
mkdir -p "$OUT"

# TaskWorld grid. Use jobs=1 if memory is constrained.
env/bin/python -m evals.run --suite dev --embedder model2vec \
  --windows 4096,8192 --store memory --jobs 1 \
  --conditions limbo,limbo_v2,r_packing_render0,r_packing_render1,r_packing_render2,r_packing_mmr50,r_packing_mmr70,r_packing_mmr90,r_packing_coverage25,r_packing_coverage50,r_packing_coverage75,r_packing_density0,r_packing_density50,r_packing_density100,r_packing_dedup95,r_packing_dedup98,r_packing_dedup100,r_packing_pool_v1,r_packing_pool_v2,r_packing_pool_wide,r_packing_rrf20,r_packing_rrf60,r_packing_rrf100,r_packing_quota25,r_packing_quota50,r_packing_quota75 \
  --out-dir "$OUT" --tag taskworld

# Corrected field audits. Each appends JSONL to its fresh output path.
# The outputs contain public-benchmark text: do not commit them (R12).
env/bin/python context/research/T-114-field-audit.py \
  --suite dev --out "$OUT/field-taskworld.jsonl"
env/bin/python context/research/T-114-field-audit.py \
  --suite longmemeval --split dev --out "$OUT/field-longmemeval.jsonl"
```

For the full three-suite scorecard, use the new TaskWorld CSV plus the LoCoMo
and LongMemEval CSVs from the successful runs. They were left outside the repo
under this session's `$TMPDIR/t114/optimised/`; if those are unavailable, rerun
the two public suites with the same condition list, windows and store flags.

```bash
env/bin/python -m evals.multi_evidence \
  --runs "$OUT"/*dev-model2vec*.csv \
  --baseline limbo --score --label "T-114 packing, three dev suites" \
  --out evals/reports/$(date +%F)-$(git rev-parse --short HEAD)-research-packing.md
```

The field script derives budgets with `compute_budget` and uses
`render_stm(bt, step)` with the runner's `CharTokenCounter`. This is the same
counter that `frame_tokens(stm_text, counter)` applies in the runner for these
STM strings, so it reproduces the runner budgets. It reads store contents and
blinded tasks only, not gold, answers or world metadata. It appends records, so
use a fresh JSONL path for each complete audit.
