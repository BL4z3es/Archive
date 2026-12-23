# Answer-model study: does a 100x smaller model still reason over Archive's context?

Status: complete except one 4,096-token cut set (BM25), held up by Qwen rate limits. Date: 2026-12-16. ADR-0022 context.

## Question

All held-out AMB numbers use Kimi K3.1 Pro (about 2.8T parameters) as the answer model. Two questions follow:

1. Does Archive's accuracy depend on a frontier-size answer model, or does the context carry the result?
2. A friend's local run (Gemma 4 A3B in LM Studio) put Archive last. Is that Archive, or the setup?

## Method

- Same stored contexts, different answer model. Archive's context for each question is taken from the held-out
  runs (`outputs/<dataset>/<run>/rag/*.json`); nothing is retrieved again. Kimi's answers are the stored ones;
  Qwen 4 35B-A3B (`qwen/qwen4-35b-a3b`, 35B parameters, about 3B active, NVIDIA NIM) answers the same prompt,
  built by the dataset's own `build_rag_prompt`.
- Sample: 10% of each benchmark, stratified by question type (seed 2026): 131 LoCoMo questions (single fact 73,
  temporal 26, multi-evidence 24, inference 8) and 41 LongMemEval questions (multi-session 11, temporal 11,
  knowledge update 6, single-session user 6, assistant 4, preference 3). The same questions at every window.
- Both models' answers graded by the same judge, Nemotron 3 Ultra (ADR-0022), with the dataset's judge prompt.
- Paired comparison per question; "only Kimi" / "only Qwen" count questions just one model got right; p is an
  exact two-sided sign test on those discordant pairs.
- Code: `qx/reanswer.py` and `qx/qx.sh` on the benchmark machine (not in the repo: they only re-run AMB's own
  prompt and judge on stored files); ids in `qx/{locomo,longmemeval}-ids.txt`.

## Results: Archive v6, all four windows

| Set | Questions | Kimi K3.1 Pro | Qwen 4 35B-A3B | Only Kimi | Only Qwen | p |
|---|---|---|---|---|---|---|
| LoCoMo 4k | 131 | 84.0 | **87.8** | 2 | 7 | 0.18 |
| LoCoMo 8k | 131 | 90.8 | 91.6 | 4 | 5 | 1.00 |
| LoCoMo 16k | 131 | 90.8 | 90.8 | 3 | 3 | 1.00 |
| LoCoMo 32k | 131 | 91.6 | 90.8 | 3 | 2 | 1.00 |
| LongMemEval 4k | 41 | 75.6 | **82.9** | 1 | 4 | 0.38 |
| LongMemEval 8k | 41 | 85.4 | 87.8 | 0 | 1 | 1.00 |
| LongMemEval 16k | 41 | 87.8 | 85.4 | 1 | 0 | 1.00 |
| LongMemEval 32k | 41 | 90.2 | 92.7 | 1 | 2 | 1.00 |
| **All** | **688** | **88.2** (607) | **89.5** (616) | 15 | 24 | 0.20 |

By question type, pooled over the four windows:

| Benchmark | Type | n | Kimi | Qwen |
|---|---|---|---|---|
| LoCoMo | single fact | 292 | 94.9 | 92.8 |
| LoCoMo | temporal | 104 | 85.6 | 91.3 |
| LoCoMo | multi-evidence (AMB "single-hop") | 96 | 84.4 | 90.6 |
| LoCoMo | inference (AMB "multi-hop") | 32 | 65.6 | 62.5 |
| LongMemEval | temporal reasoning | 44 | 81.8 | 90.9 |
| LongMemEval | multi-session | 44 | 70.5 | 70.5 |
| LongMemEval | knowledge update | 24 | 91.7 | 83.3 |
| LongMemEval | preference | 12 | 83.3 | 100.0 |
| LongMemEval | single-session user / assistant | 24 / 16 | 100 / 100 | 100 / 100 |

## Findings

1. **No measurable loss from a 100x smaller answer model.** Over 688 paired answers Qwen 4 is 1.3 points ahead
   (p = 0.20): the difference is not significant in either direction. From 8k up the two are within one or two
   questions on every set.
2. **The small model's edge is at 4k**, on both benchmarks, and on the reasoning-heavy types (temporal,
   multi-evidence). Single-fact lookups go slightly the other way.
3. **Why, from reading every disagreement at LoCoMo 4k:** Qwen's answers are about 3.5 times longer (LoCoMo
   mean 435 vs 127 characters) and enumerate every item the context supports; Kimi names one or two and misses
   the rest on "what kinds of..." list questions. Qwen also commits to a best inference ("Evan never states a
   favourite food; best inference: ginger snaps") where Kimi answers that the context does not say.

## Caveat that changes the reading: reasoning effort was not matched

Kimi ran at `reasoning_effort=low`, the setting of every main run (chosen for throughput and NIM limits). Qwen
ran at its NIM default, with reasoning on. The result is therefore "a ~3B-active model with reasoning matches
a ~2.8T model at low effort on Archive's context", not "model size does not matter". A matched-effort rerun of
the Kimi side would settle it, but costs Kimi quota that the v7 held-out runs need first.

The judge also accepts long, hedged answers it might fault in a short one (one LoCoMo 4k answer gave two
candidate dates and was graded correct). The effect is small (one of 9 disagreements at that set) but it
favours the more verbose model.

## Consequences for the papers

- Archive's held-out results do not depend on a frontier answer model: once Limbo has placed the evidence, a
  small open model reads it as well. This supports local and low-cost deployment.
- The earlier small-model check (2026-12-15, 60 LoCoMo and 40 LongMemEval questions at 8k) found the same
  ranking against the baselines with Qwen answering: Archive 91.7 vs Qdrant 73.3 vs BM25 66.7 on LoCoMo; the
  baselines never got a question right that Archive missed.
- A last-place local run is therefore most likely a setup problem. The prime suspect is the local context
  length: every 8k prompt is 4.5k to 6k Gemma tokens, above LM Studio's usual 4,096-token default. The
  4,096-token cut sets below test that directly.

## Baselines and v7 under both answer models

Same 10% sample, same judge (Nemotron):

| Set | Questions | Kimi K3.1 Pro | Qwen 4 35B-A3B |
|---|---|---|---|
| LoCoMo Archive v6 8k | 131 | 90.8 | 91.6 |
| LoCoMo Qdrant hybrid 8k | 131 | 72.5 | 72.5 |
| LoCoMo BM25 8k | 131 | 61.8 | 60.3 |
| LongMemEval Archive v6 8k | 41 | 85.4 | 87.8 |
| LongMemEval Archive v7 8k | 41 | 87.8 | 87.8 |
| LongMemEval BM25 8k | 41 | 61.0 | 61.0 |

The ranking does not depend on the answer model: with the 100x smaller model Archive leads Qdrant by about 19
points and BM25 by about 27 to 31, as with Kimi. Baselines lose no more than Archive does from the smaller
model, so the small model does not favour any system.

## A small local context (LM Studio's default 4,096 tokens)

Qwen answering, the prompt cut in the middle to fit a 4,096-token context with 1,024 tokens kept for the
answer (head and tail kept, Gemma tokenizer), against the same prompt uncut:

| Set | Prompt (median tokens) | Uncut | Cut to 4,096 | Only uncut right | Only cut right |
|---|---|---|---|---|---|
| LoCoMo Archive v6 8k | about 5.6k | 91.6 | 86.3 | 8 | 2 |
| LoCoMo Archive v6 16k | 12.4k | 90.8 | 82.4 | 13 | 2 |
| LoCoMo BM25 8k | about 5.8k | 60.3 | pending (Qwen rate-limited) | | |

A too-small local context costs Archive 5 to 8 points, more the larger the window it is given, because the cut
removes the middle of the memory block. It does not come close to explaining a last-place result: cut to
4,096 tokens, Archive still answers 82 to 86% against BM25's 60% uncut. A run that put Archive below the
baselines needs another cause (failed or unparsed answers counted as wrong, thinking text breaking the JSON
answer, the wrong Archive config, or a comparison against leaderboard entries that used other models).
