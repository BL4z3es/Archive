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
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "b00c669",
  "system": "limbo",
  "elapsed_s": 580.4,
  "rows": 924,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.742 [0.691, 0.790] | 0.027 [0.024, 0.029] | 0.051 [0.047, 0.056] | 0.688 [0.623, 0.745] | 0.009 [0.007, 0.011] | 1694 | 47.0 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.486 [0.369, 0.605] | 0.905 [0.825, 0.968] | 0.409 [0.227, 0.636] | 0.781 [0.706, 0.855] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.866 [0.827, 0.906] | 0.012 [0.011, 0.013] | 0.024 [0.022, 0.026] | 0.823 [0.771, 0.870] | 0.005 [0.004, 0.006] | 4741 | 58.6 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.751 [0.645, 0.852] | 0.968 [0.921, 1.000] | 0.667 [0.485, 0.864] | 0.873 [0.811, 0.930] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.947 [0.921, 0.970] | 0.006 [0.006, 0.007] | 0.012 [0.011, 0.013] | 0.922 [0.887, 0.957] | 0.004 [0.003, 0.004] | 10836 | 67.4 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.884 [0.802, 0.959] | 0.984 [0.952, 1.000] | 0.879 [0.758, 1.000] | 0.956 [0.912, 0.991] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.999 [0.996, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.996 [0.987, 1.000] | 0.003 [0.003, 0.003] | 20748 | 84.6 |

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
