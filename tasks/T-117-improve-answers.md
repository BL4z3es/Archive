---
id: T-117
title: Raise AMB answer accuracy (dev-only diagnosis and fixes)
executor: manager
depends_on: [T-116]
status: in_progress
---
# T-117: Raise answer accuracy

## Why
Archive v3 scores 0.843 on held-out LoCoMo (AMB, Kimi K3.1 Pro answers, Mistral Large 4 judges, low thinking, 8k window). Unal's goal: top 3. Leaderboard #2/#3 report 0.90-0.92 (different models). Improve Archive first; a leaderboard-model (Gemini) run comes after.

## Rules
Diagnosis and tuning on dev only (R8): LoCoMo conv-26 and conv-30, LongMemEval dev, TaskWorld dev. Held-out LoCoMo/LongMemEval are re-measured once per frozen version, never inspected for failure patterns.

## Owns
`evals/conditions/research/render.py`, `tasks/T-117-improve-answers.md`, AMB dev outputs and reports.

## Work
1. AMB dev run of v3 (conv-26, conv-30); classify wrong answers: evidence missing from context vs present but misread.
2. Budget efficiency: compact block headers (`r_render_noid`, `r_render_bare`) on all three dev suites at 4k/8k.
3. Next candidates depend on 1: larger window, conversation context around hits, ordering.

## Findings (dev only)
- Compact headers (`r_render_noid`): all-question recall up on every dev suite, no loss. Unal chose short references: **v4** (ADR-0014). v4 vs v3 all-question recall: LoCoMo 4k 0.725 → 0.742, 8k 0.853 → 0.866; LongMemEval 4k 0.633 → 0.659, 8k 0.816 → 0.826; TaskWorld 4k 0.993 → 0.995, 8k 0.999 → 1.000.
- AMB dev, v3 8k, conv-26: 135/152 correct (0.888). Of 17 wrong: 5 evidence missing, 4 partial, 8 all evidence present (3-4 of these look like strict judging: "around July 1-2" for "two weekends before 17 July").
- Next: v4 at 8k and 32k on AMB dev (conv-26, conv-30); then chronological ordering of loaded memories.
- Budget rule (Unal: compare "fill until relevance drops" with "fill everything"): `relevance_floor` 0.3/0.5/0.7 loses to fill-everything at every token cost on all three dev suites (e.g. LongMemEval: floor 0.3 needs 37k tokens for 0.987 all-question recall, fill-everything 21k for 0.982; TaskWorld: floor 0.81-0.84 vs 1.00). Limbo's scores are not calibrated for a relative cutoff. **Floor dropped.**
- Fill-everything overspends where little is needed: TaskWorld reaches recall 1.00 with 4.6k tokens but spends 89k at a 128k window. Recall knee: LoCoMo 16k window 0.947 / 32k 0.999; LongMemEval 16k 0.940 / 32k 0.982. Candidate rule: a memory-token cap near the knee (~20k), decided after the AMB dev answer runs (v4 8k vs 32k).
- AMB dev answers (LoCoMo conv-26 + conv-30, 233 questions, Kimi K3.1 Pro / Mistral Large 4, low thinking): v3 8k 210 (0.901, 4.9k ctx); v4 8k 212 (0.910, 4.5k); **v4 32k 220 (0.944, 19k)**; hindsight's published run on the same questions 217 (0.931, 32k ctx, Gemini models, not paired). v4 32k vs v4 8k paired +0.034 [+0.009, +0.064]. Single-hop 35/43 -> 40/43. Bigger budget is the main lever; short ids alone are within noise at answer level.
- Positioning (Unal, 2026-12-02): "both, adjustable". Archive's memory budget is a deployment setting, reported as a curve: light (8k window, ~4.5k memory tokens), balanced (16k, ~11k), max (32k, ~20k). On LoCoMo, 32k loads ~60% of a conversation (recall 0.999), so it mostly measures the reader; LongMemEval (histories ~115k) is where selection is tested at every budget. Dev curve runs queued: LoCoMo 16k; LongMemEval dev (first 20%) at 8k/16k/32k.
- LoCoMo dev answer curve, v4 (233 questions, same models): 4k 206 (0.884, 1.6k ctx); 8k 212 (0.910, 4.5k); 16k 220 (0.944, 10.2k); 32k 220 (0.944, 19.2k). Hindsight's published run on the same questions: 0.931 at 31.9k (Gemini). The curve flattens at ~10k memory tokens on LoCoMo.
- LongMemEval dev answer curve (ADR-0015 split, 101 questions, all 6 types), v4: 4k 81 (0.802, 1.4k ctx); 8k 87 (0.861, 3.8k); 16k 89 (0.881, 8.6k); 32k 91 (0.901, 16.4k). Paired: 16k-4k +0.079 [+0.030, +0.139]; 16k-8k and 32k-16k each +0.020 [-0.020, +0.059]. Gains come from multi-session (4k->8k) and temporal reasoning (8k->32k). Offline recall on the same split: v4 beats hybrid search at 4k/8k/16k (all-question recall 0.751/0.840/0.945 vs 0.593/0.733/0.921), level at 32k (0.960 vs 0.968).
- **Locked for held-out (Unal, 2026-12-04): Archive v4** (ADR-0013 + ADR-0014: frozen v2 config, relations="auto", ids="short") at windows 4k, 8k, 16k and 32k. Held-out: LoCoMo conversations 3-10 (1,307 AMB questions) and the ADR-0015 LongMemEval test split (399). Same models as dev (Kimi K3.1 Pro answers, Mistral Large 4 judges, low reasoning effort, NVIDIA NIM). Baselines under the same models: hybrid search (qdrant, LoCoMo only: CPU embedding of LongMemEval is too slow here) and BM25 (both). No tuning after this point; any change is a new version.
- v4 held-out paused (Unal) before any LongMemEval held-out result; **v5** built (ADR-0016: long turns split, not truncated).
- LongMemEval dev answers, **v5** vs v4 (101 questions, same models, low thinking; fixed/broken = paired flips): 4k 80 (0.792) vs 0.802, 4/5; 8k 87 (0.861) vs 0.861, 1/1; **16k 92 (0.911) vs 0.881, 4/1; 32k 93 (0.921) vs 0.901, 4/2**. v5 helps where the budget has room for parts; level at 4k/8k. Single-session-assistant at 32k 0.818 -> 1.000; multi-session 0.852 -> 0.926.
- v5 16k with full answer-model thinking: 90 (0.891), fixed 0, broke 2 vs low thinking, ~40% slower. **Keep low thinking** (Unal).
- Remaining misses (v5 16k/32k) are mostly coverage: "list/order all N events" and "A and B" questions where one item never reaches the context at any budget (e.g. 5K run/triathlon, sculpting tools). Temporal reasoning is the weakest type (0.81-0.89). One airline miss is a reader slip (Delta present 49x).
- `part_decay` (rank further parts of a split turn down, config v6): offline all-question recall 4k 0.737 -> 0.728, multi-session unchanged. **Shelved** (code kept, default off). At 4k the v5-v4 difference is ranking noise from the changed entity graph, not parts crowding the budget.
- Noise floor: one question = ~1 point on 101; 4 broken / 1 fixed has p ~0.4. Rule from here: screen ideas on offline evidence recall (free, all dev budgets), spend answer runs only on clear offline wins.
- **Not locked** (Unal, 2026-12-04): keep improving before held-out. Next candidates (LLM-free): relative-date windows from the question ("four weeks ago") boosting turns in range; conjunction sub-queries ("A and B" -> two seed queries); session-diverse seeds.
- v7 (date-aware seeds from relative time phrases) and v8 (+ one query per item of "A and B" questions): offline dev recall +1.3 to +1.9 points at every budget, but answers level with v5 (LongMemEval dev 16k: v5 92, v7 92, v8 91 of 101; v8 32k 89 vs v5 88 on 95 questions). Bugs found on the way: the AMB adapter dropped query_timestamp; a reformat left v8 graphs unsplit (run discarded).
- **Rolled back to v5** (Unal, 2026-12-07): the v6, v7 and v8 commits are reverted; code equals f233531 (v5). Next work starts from v5.
