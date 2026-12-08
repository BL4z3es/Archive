# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 1,
  "windows": [
    4096,
    8192
  ],
  "embedder": "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "91be1da",
  "system": "limbo",
  "elapsed_s": 59.2,
  "rows": 300,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 150. Load rows: 300. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.769 [0.706, 0.827] | 0.027 [0.024, 0.030] | 0.052 [0.047, 0.057] | 0.707 [0.627, 0.773] | 0.008 [0.006, 0.010] | 1693 | 86.1 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.466 [0.344, 0.594] | 0.838 [0.703, 0.946] | 0.500 [0.272, 0.773] | 0.914 [0.843, 0.971] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.892 [0.849, 0.932] | 0.012 [0.011, 0.013] | 0.024 [0.022, 0.026] | 0.840 [0.780, 0.893] | 0.005 [0.004, 0.006] | 4739 | 105.2 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.680 [0.549, 0.800] | 1.000 [1.000, 1.000] | 0.636 [0.409, 0.864] | 0.971 [0.929, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
