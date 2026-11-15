---
id: T-107
title: Tune on dev, run held-out test suites, publish the results report
executor: manager
depends_on: [T-105, T-106]
status: todo
---
# T-107: Results

1. Tune `LimboConfig` on TaskWorld `dev` and the LongMemEval/LoCoMo `dev` splits only; freeze the config in `evals/configs/frozen.json`.
2. Run the held-out `test` suites with both embedders and the window sweep (`evals/README.md` §4).
3. Write `docs/RESULTS.md`: what was run, the generated report links, where Limbo wins and where it does not (paired CIs), ablation findings, threats to validity. Numbers are copied from the generated reports only (R9). No paper prose.
