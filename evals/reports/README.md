# Eval reports

| File | Meaning |
|---|---|
| `BASELINE.md` | The current reference for the R11 gate. Replaced only when a change is accepted. |
| `<YYYY-MM-DD>-<shortsha>-<suite>.md` | One run: header (git sha, target, embedder, extractor, dataset sha256), metrics, per-category table, the 10 worst queries with `why`, and a fenced json block that `--compare` reads. |

Compare a change against the baseline:

```bash
env/bin/python -m evals.run --suite seed --target library --compare evals/reports/BASELINE.md
```

`GATE FAIL` (exit 1) blocks merge unless an ADR accepts the regression (RULES R11).
