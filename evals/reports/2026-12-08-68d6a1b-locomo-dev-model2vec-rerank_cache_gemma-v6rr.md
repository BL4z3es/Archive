# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": null,
  "windows": [
    4096,
    8192,
    16384,
    32768
  ],
  "embedder": "model2vec",
  "rerank": "cache:gemma",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "68d6a1b",
  "system": "limbo",
  "elapsed_s": 29.7,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.843 [0.802, 0.884] | 0.037 [0.035, 0.040] | 0.070 [0.066, 0.075] | 0.792 [0.740, 0.844] | 0.009 [0.007, 0.011] | 1698 | 13.1 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.682 [0.575, 0.785] | 0.984 [0.952, 1.000] | 0.667 [0.485, 0.864] | 0.842 [0.781, 0.904] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.925 [0.894, 0.956] | 0.015 [0.014, 0.016] | 0.029 [0.027, 0.031] | 0.892 [0.853, 0.935] | 0.005 [0.004, 0.006] | 4747 | 17.0 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.873 [0.791, 0.939] | 1.000 [1.000, 1.000] | 0.924 [0.818, 1.000] | 0.904 [0.851, 0.952] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.980 [0.962, 0.995] | 0.007 [0.006, 0.007] | 0.013 [0.012, 0.014] | 0.970 [0.944, 0.991] | 0.004 [0.003, 0.004] | 10842 | 20.3 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.981 [0.950, 1.000] | 1.000 [1.000, 1.000] | 0.924 [0.818, 1.000] | 0.974 [0.939, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.999 [0.996, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.996 [0.987, 1.000] | 0.003 [0.003, 0.003] | 20751 | 24.1 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.970 [0.909, 1.000] | 1.000 [1.000, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
