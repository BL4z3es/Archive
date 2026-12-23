# ADR-0022: New judge model after Mistral Large 4's retirement; Archive v7 frozen for held-out

Status: Accepted (Unal, 2026-12-15)
Number: this is ADR-0018 on branch `2204a` and in its commit messages. On `main`, ADR-0018 was already the plugin core.

## Context

Every AMB result so far (v6 at 4k/8k/16k/32k, Qdrant and bm25 baselines, the dev checks) was graded by `mistralai/mistral-large-4-1t-a52b` on NVIDIA NIM. NVIDIA retired that model on 2026-12-15 at 09:00 UTC (HTTP 410, "end of life"). New runs cannot use it, and a v7 result graded by another judge would not be comparable with v6's numbers: judges differ in strictness by a few points, the size of the effects we measure.

## Decision

1. **Judge:** `nvidia/nemotron-3-ultra-550b-a55b` (low reasoning effort). It is the largest general model NVIDIA still serves and a different family from the answer model (Kimi K3.1 Pro), so no model grades its own answers.
2. **Re-grade everything stored:** `evals/amb/rejudge.py` grades each stored answer again with the new judge, using the dataset's own judge prompt, and writes a parallel file under `outputs-nemo/` with the old verdicts kept (`correct_prev`, `judge_reason_prev`). Answers are not regenerated.
3. **Both judges are reported:** results tables give the new judge's accuracy as the primary number and the Mistral number beside it, with the per-question agreement rate. All comparisons (v6 vs v7 vs baselines) use one judge.
4. **Archive v7 is frozen** as defined in `evals/amb/provider.py` (`v7` = v6 + `cost_alpha` 0.75 + `resolve_dates` + `order="time"`), designed and tuned on dev only (T-125). It runs on held-out once, at 8k and 4k first (where v6 is weakest: LongMemEval multi-session 61.3% at 4k, 74.5% at 8k vs 91.5% at 16k), then 16k and 32k.

## Consequences

- Every reported number in `docs/RESULTS.md` and on the 2204-A line gets a second value; the Mistral-judged numbers stay in the record.
- Order of work: re-grade the 8k results, run v7 at 8k, re-grade 4k, run v7 at 4k, then re-grade the rest.
- The judge change is itself a finding: agreement between two independent judges bounds how much of any difference is grading noise.
