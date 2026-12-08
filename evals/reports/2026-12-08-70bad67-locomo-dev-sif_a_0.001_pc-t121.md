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
  "embedder": "sif:a=0.001:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 10.1,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.750 [0.694, 0.801] | 0.028 [0.025, 0.030] | 0.053 [0.048, 0.058] | 0.701 [0.641, 0.758] | 0.009 [0.007, 0.011] | 1694 | 5.6 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.482 [0.367, 0.607] | 0.921 [0.857, 0.984] | 0.409 [0.227, 0.636] | 0.789 [0.715, 0.864] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.875 [0.836, 0.913] | 0.013 [0.012, 0.014] | 0.025 [0.023, 0.027] | 0.835 [0.784, 0.883] | 0.005 [0.004, 0.006] | 4741 | 6.0 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.762 [0.649, 0.860] | 0.968 [0.921, 1.000] | 0.667 [0.485, 0.864] | 0.886 [0.829, 0.939] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.959 [0.935, 0.980] | 0.006 [0.006, 0.007] | 0.012 [0.011, 0.013] | 0.935 [0.905, 0.965] | 0.004 [0.003, 0.004] | 10837 | 7.4 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.915 [0.847, 0.971] | 0.984 [0.952, 1.000] | 0.924 [0.818, 1.000] | 0.965 [0.930, 0.991] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 1.000 [1.000, 1.000] | 0.003 [0.003, 0.003] | 20748 | 9.0 |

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
