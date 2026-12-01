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
