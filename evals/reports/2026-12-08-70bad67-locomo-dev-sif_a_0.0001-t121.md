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
  "embedder": "sif:a=0.0001",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 8.2,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.730 [0.677, 0.780] | 0.027 [0.024, 0.030] | 0.051 [0.047, 0.056] | 0.684 [0.623, 0.740] | 0.008 [0.006, 0.010] | 1694 | 4.0 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.490 [0.362, 0.614] | 0.937 [0.873, 0.984] | 0.409 [0.227, 0.636] | 0.737 [0.658, 0.820] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.870 [0.830, 0.909] | 0.012 [0.011, 0.013] | 0.024 [0.022, 0.026] | 0.827 [0.775, 0.874] | 0.005 [0.004, 0.006] | 4741 | 5.0 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.777 [0.671, 0.870] | 0.968 [0.921, 1.000] | 0.697 [0.500, 0.879] | 0.868 [0.811, 0.930] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.952 [0.924, 0.976] | 0.006 [0.006, 0.007] | 0.012 [0.011, 0.013] | 0.931 [0.896, 0.961] | 0.004 [0.003, 0.004] | 10836 | 6.4 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.911 [0.843, 0.969] | 0.984 [0.952, 1.000] | 0.970 [0.909, 1.000] | 0.947 [0.904, 0.982] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.999 [0.996, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.996 [0.987, 1.000] | 0.003 [0.003, 0.003] | 20748 | 8.3 |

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
