# T-114: selection and packing for multi-evidence recall

Status: **PARTIAL**. The complete LoCoMo dev grid and the TaskWorld budget
diagnostic are measured. Full three-suite method runs did not finish before the
job time limit under severe host memory pressure. All tuning and reported
comparisons use dev splits only, with model2vec, in-memory stores and windows
4096 and 8192. No condition reads gold, benchmark answers or benchmark metadata.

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

TaskWorld results are measured; LongMemEval diagnostics are incomplete. Method
results below are complete for LoCoMo only.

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

**Results.** LoCoMo multi recall / full support, 4k then 8k: baseline
0.447/0.222, 0.631/0.426; `render0` 0.489/0.259, 0.743/0.556; `render1`
0.481/0.259, 0.681/0.463; `render2` 0.466/0.241, 0.655/0.444. All-task
recall for `render0` is 0.725/0.853 versus baseline 0.685/0.810. Paired
95% CIs for its all-task recall gain are +0.040 [+0.018,+0.064] at 4k and
+0.044 [+0.019,+0.071] at 8k. Load latency is 52.2/32.2 ms versus baseline
32.4/19.1 ms in the shared-host run. A separate rendered-block cost comparison
for the three variants was not completed; the baseline cost is measured above.

**Verdict.** **Keep for manager combination**, with LoCoMo-only evidence. It
has the largest gain, improves all-task recall, needs no additional model and
has much lower latency than the quadratic selectors. Cross-suite validation is
still required; relation lines may carry information useful to an answering
model that this retrieval-level metric cannot assess.

### 3.2 Maximal Marginal Relevance

**Idea.** Greedily maximise lambda times normalised Limbo relevance minus
(1-lambda) times maximum similarity to an already selected node. Source:
Carbonell and Goldstein (1998), [The Use of MMR, Diversity-Based Reranking for
Reordering Documents and Producing Summaries](https://ir.webis.de/anthology/publications/rec+conf+sigir+CarbonellG98).

**Implementation.** Min-max normalise the scores within the v2 pool. Cosine
similarity uses only vectors already stored by the run's embedder; negative
similarity is clipped at zero. Ties use node id. Lambda is 0.50, 0.70 or 0.90.
Selection order changes; text and candidate membership do not.

**Results.** Pending. **Verdict.** Pending.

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

**Results.** Pending. **Verdict.** Pending.

### 3.4 Value-density packing

**Idea.** Favour evidence that contributes more score per rendered token. The
classical value/weight greedy idea comes from Dantzig (1957),
[Discrete-Variable Extremum Problems](https://econpapers.repec.org/RePEc:inm:oropre:v:5:y:1957:i:2:p:266-288).
This implementation is a greedy heuristic, not an exact 0/1 knapsack optimum.

**Implementation.** Render each v2 candidate once to get its token cost. Sort
by a mix of min-max normalised Limbo score and nonnegative score divided by
cost, then first-fit pack. Density is 0, 0.50 or 1.00. The zero variant is the
normalised-score control; it differs from raw Limbo order only by ties.

**Results.** Pending. **Verdict.** Pending.

### 3.5 Near-duplicate removal

**Idea.** Do not let duplicate or almost duplicate evidence consume the budget.
Source: Broder (1997), [On the Resemblance and Containment of Documents](https://www.cs.princeton.edu/courses/archive/spring13/cos598C/broder97resemblance.pdf).
The vector-threshold instantiation is ours, not Broder's shingle resemblance
algorithm.

**Implementation.** Walk the v2 pool in Limbo order. Drop exact matches of the
full folded node text (or label when text is empty), then candidates whose
cosine similarity to any retained candidate is at least 0.95, 0.98 or 1.00.
Retained order is otherwise unchanged.

**Results.** Pending. **Verdict.** Pending.

### 3.6 Pool size versus order

**Idea.** Separate missing evidence caused by candidate generation from missing
evidence caused by packing. This uses the existing v1 and v2 designs, not a new
retrieval model.

**Implementation.** Three controls: v1, v2, and wide v2 with doubled seed and
backfill sizes and no score threshold. All use Limbo's order and four relation
lines. The diagnostic above already shows that v2 repairs pool membership much
more than packed recall on LoCoMo.

**Results.** Pending. **Verdict.** Pending.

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

**Results.** Pending. **Verdict.** Pending.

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

**Results.** Pending. **Verdict.** Pending.

## 4. Cross-suite scorecard and ranked shortlist

The complete LoCoMo scorecard is
`evals/reports/2026-11-24-0ba7113-research-packing.md`, generated with
`python -m evals.multi_evidence --score` from the full 12,012-row CSV. It
includes all 24 research parameterisations plus `limbo` and `limbo_v2`,
paired bootstrap CIs, latency and summed score. **It is LoCoMo-only, not the
required three-suite acceptance report.** No test split was run.

| Rank | Manager action | LoCoMo multi recall + full support score | Evidence and limitation |
|---|---|---:|---|
| 1 | **Keep `r_packing_render0`** | **2.047** vs limbo 1.726, limbo_v2 1.731 | Best target and all-task score; test on all three dev suites before production |
| 2 | **Consider `r_packing_mmr90` on render0 only** | 1.757 | Smaller, window-dependent gain; about 400 ms/load, needs optimisation and validation |
| 3 | **Optional `r_packing_rrf100` sensitivity run** | 1.786 | No all-task improvement and uncertain multi gain; lower priority than MMR |
| 4 | **Keep v2 pool as the base** | 1.731 | Pool absence drops sharply on LoCoMo; wide pool hurts 4k all-task recall |

The other families should not be combined on current evidence: coverage is
slow and only helps 4k; pure density significantly hurts; dedup is mostly a
no-op and expensive; quotas are mostly a no-op.

### Incomplete runs and resource limitation

Full TaskWorld dev and LongMemEval dev grids were launched with all methods,
then TaskWorld seed 0 and reduced LongMemEval recovery grids were attempted.
They exceeded the two-hour job limit without writing CSVs. The original
O(n^2) Python loops are a real scalability problem on large candidate pools.
The host also reached 5.8 GiB RAM with nearly all 9 GiB swap used, with other
research sessions' workers active. Those runs are not evidence for or against
a method and no numbers are inferred from them.

An optimisation attempt (matrix MMR, lazy coverage, batched dedup and a
render-skip bound) was reverted before committing because the host was too
loaded to complete its equivalence check or smoke tests. The committed module
is the original, previously tested version used for the LoCoMo CSV. A rerun
should first validate an output-equivalent lazy-greedy/vectorised selector and
cache backfill vectors/text scores, then run per-world CSVs to avoid losing a
whole grid to a timeout. Latency here is from a shared, resource-constrained
host, not an isolated benchmark.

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
