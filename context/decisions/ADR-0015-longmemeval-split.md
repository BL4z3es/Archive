# ADR-0015: LongMemEval dev split stratified by question type

Status: Accepted (Unal, 2026-12-04)
Date: 2026-12-04

## Context

The LongMemEval dev split was the first 20% of `longmemeval_s_cleaned.json` by file order (ADR-0010). The file is grouped by question type, so those 100 questions held only two of the six types: 70 single-session-user and 30 multi-session. Tuning never saw temporal reasoning (133 test questions), knowledge updates (78), single-session-assistant (56) or single-session-preference (30). Found during T-117 when the dev answer run scored 61 of 62.

## Decision

Dev = 20% of each question type, drawn with a fixed seed (`evals/public/longmemeval.py: dev_ids`, seed `archive-lme-2026-12-04`): 101 questions (27 multi-session, 27 temporal reasoning, 16 knowledge update, 14 single-session-user, 11 single-session-assistant, 6 single-session-preference; 7 abstention). Test = the other 399. The id list is committed in `evals/configs/longmemeval_split.json`. The AMB dev and test files are written from the same list.

## Consequences

- Every LongMemEval test number reported before this ADR (docs/RESULTS.md, frozen v1/v2 selection) used the old split and is labelled "old split"; it is not comparable to new-split numbers. 22 of the new dev questions were in the old dev split; 79 were old test questions. Nothing was tuned on old-split LongMemEval answer runs (T-117 had only partial counts).
- The frozen v1 and v2 configs were selected on the old dev split. They stay as recorded; new tuning uses the new dev split.
