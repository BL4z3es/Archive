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
  "embedder": "idf:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 10.9,
  "rows": 924,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.559 [0.498, 0.621] | 0.022 [0.020, 0.025] | 0.042 [0.038, 0.047] | 0.524 [0.459, 0.585] | 0.008 [0.005, 0.010] | 1696 | 5.1 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.283 [0.182, 0.385] | 0.667 [0.555, 0.778] | 0.273 [0.045, 0.500] | 0.632 [0.544, 0.719] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.712 [0.656, 0.762] | 0.011 [0.010, 0.012] | 0.022 [0.020, 0.024] | 0.654 [0.589, 0.714] | 0.005 [0.004, 0.006] | 4746 | 5.8 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.492 [0.384, 0.601] | 0.825 [0.714, 0.905] | 0.530 [0.303, 0.758] | 0.750 [0.662, 0.825] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.851 [0.808, 0.891] | 0.006 [0.006, 0.007] | 0.012 [0.011, 0.013] | 0.801 [0.749, 0.853] | 0.004 [0.003, 0.004] | 10846 | 7.9 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.709 [0.605, 0.810] | 0.889 [0.809, 0.952] | 0.879 [0.742, 1.000] | 0.882 [0.820, 0.934] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.968 [0.946, 0.987] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.008] | 0.961 [0.935, 0.987] | 0.003 [0.003, 0.003] | 20755 | 10.0 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.919 [0.837, 0.988] | 0.968 [0.921, 1.000] | 1.000 [1.000, 1.000] | 0.982 [0.956, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
