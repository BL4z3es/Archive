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
  "embedder": "idf",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 7.8,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.556 [0.496, 0.618] | 0.021 [0.019, 0.024] | 0.041 [0.036, 0.045] | 0.515 [0.450, 0.580] | 0.007 [0.005, 0.009] | 1695 | 4.0 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.264 [0.177, 0.357] | 0.667 [0.540, 0.778] | 0.273 [0.045, 0.500] | 0.632 [0.544, 0.719] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.707 [0.655, 0.757] | 0.011 [0.010, 0.012] | 0.022 [0.020, 0.024] | 0.636 [0.576, 0.693] | 0.005 [0.004, 0.006] | 4745 | 4.9 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.471 [0.376, 0.566] | 0.810 [0.698, 0.905] | 0.500 [0.272, 0.727] | 0.759 [0.675, 0.829] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.846 [0.801, 0.886] | 0.006 [0.005, 0.006] | 0.012 [0.011, 0.013] | 0.797 [0.745, 0.848] | 0.004 [0.004, 0.005] | 10844 | 6.3 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.733 [0.628, 0.828] | 0.889 [0.809, 0.952] | 0.758 [0.591, 0.909] | 0.873 [0.807, 0.930] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.970 [0.948, 0.987] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.965 [0.944, 0.987] | 0.003 [0.003, 0.003] | 20753 | 8.5 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.953 [0.895, 1.000] | 0.968 [0.921, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.939, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
