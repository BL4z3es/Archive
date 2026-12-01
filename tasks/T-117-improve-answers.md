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
