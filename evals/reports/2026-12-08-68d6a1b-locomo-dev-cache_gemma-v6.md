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
  "embedder": "cache:gemma",
  "rerank": "",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "68d6a1b",
  "system": "limbo",
  "elapsed_s": 51.4,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.869 [0.832, 0.907] | 0.034 [0.032, 0.037] | 0.065 [0.061, 0.069] | 0.818 [0.775, 0.866] | 0.010 [0.008, 0.012] | 1697 | 175.5 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.659 [0.554, 0.770] | 0.968 [0.921, 1.000] | 0.667 [0.485, 0.864] | 0.912 [0.860, 0.956] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.957 [0.934, 0.978] | 0.015 [0.014, 0.016] | 0.029 [0.027, 0.031] | 0.926 [0.892, 0.957] | 0.006 [0.005, 0.007] | 4746 | 8.7 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.891 [0.814, 0.952] | 1.000 [1.000, 1.000] | 0.833 [0.652, 1.000] | 0.969 [0.934, 0.996] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.992 [0.981, 0.999] | 0.007 [0.006, 0.007] | 0.013 [0.012, 0.014] | 0.983 [0.965, 0.996] | 0.004 [0.003, 0.004] | 10842 | 11.0 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.986 [0.965, 1.000] | 1.000 [1.000, 1.000] | 0.970 [0.909, 1.000] | 0.991 [0.974, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.999 [0.996, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.996 [0.987, 1.000] | 0.003 [0.003, 0.003] | 20750 | 13.5 |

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
