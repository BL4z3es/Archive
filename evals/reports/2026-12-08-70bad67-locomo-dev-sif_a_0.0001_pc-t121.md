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
  "embedder": "sif:a=0.0001:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 10.0,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.742 [0.689, 0.792] | 0.028 [0.025, 0.030] | 0.053 [0.048, 0.058] | 0.693 [0.632, 0.749] | 0.009 [0.007, 0.011] | 1694 | 6.2 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.484 [0.364, 0.607] | 0.952 [0.889, 1.000] | 0.409 [0.227, 0.636] | 0.754 [0.675, 0.833] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.874 [0.834, 0.912] | 0.012 [0.011, 0.014] | 0.024 [0.023, 0.027] | 0.831 [0.784, 0.879] | 0.005 [0.004, 0.006] | 4741 | 6.4 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.771 [0.667, 0.864] | 0.968 [0.921, 1.000] | 0.697 [0.500, 0.879] | 0.877 [0.820, 0.934] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.949 [0.923, 0.974] | 0.006 [0.006, 0.007] | 0.012 [0.011, 0.013] | 0.922 [0.887, 0.957] | 0.004 [0.003, 0.004] | 10837 | 8.0 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.899 [0.833, 0.959] | 0.984 [0.952, 1.000] | 0.970 [0.909, 1.000] | 0.947 [0.904, 0.982] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 1.000 [1.000, 1.000] | 0.003 [0.003, 0.003] | 20748 | 9.4 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
