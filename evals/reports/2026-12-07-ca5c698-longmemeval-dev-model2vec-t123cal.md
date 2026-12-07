# Eval report: longmemeval (dev)

## Config

```json
{
  "suite": "longmemeval",
  "split": "dev",
  "seeds": null,
  "limit": 5,
  "windows": [
    4096,
    8192
  ],
  "embedder": "model2vec",
  "store": "memory",
  "conditions": [
    "limbo_v4",
    "c_s2_m300",
    "c_f03_m300"
  ],
  "set": {},
  "git": "ca5c698",
  "system": "limbo",
  "elapsed_s": 215.8,
  "rows": 30,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 5. Tasks: 5. Load rows: 30. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| c_f03_m300 | 0.400 [0.000, 0.800] | 0.009 [0.000, 0.020] | 0.019 [0.000, 0.039] | 0.400 [0.000, 0.800] | - | 1677 | 547.9 |
| c_s2_m300 | 0.400 [0.000, 0.800] | 0.008 [0.000, 0.016] | 0.016 [0.000, 0.031] | 0.400 [0.000, 0.800] | - | 1677 | 756.4 |
| limbo_v4 | 0.400 [0.000, 0.800] | 0.013 [0.000, 0.028] | 0.025 [0.000, 0.055] | 0.400 [0.000, 0.800] | - | 1680 | 123.2 |

### Recall by gold tag, window 4096

| condition | single-session-user |
|---|---|
| c_f03_m300 | 0.400 [0.000, 0.800] |
| c_s2_m300 | 0.400 [0.000, 0.800] |
| limbo_v4 | 0.400 [0.000, 0.800] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| c_f03_m300 | 0.467 [0.067, 0.867] | 0.006 [0.002, 0.010] | 0.012 [0.004, 0.020] | 0.400 [0.000, 0.800] | - | 4728 | 510.5 |
| c_s2_m300 | 0.467 [0.067, 0.867] | 0.005 [0.002, 0.009] | 0.011 [0.003, 0.018] | 0.400 [0.000, 0.800] | - | 4724 | 1777.2 |
| limbo_v4 | 0.467 [0.067, 0.867] | 0.007 [0.002, 0.012] | 0.014 [0.004, 0.023] | 0.400 [0.000, 0.800] | - | 4731 | 79.8 |

### Recall by gold tag, window 8192

| condition | single-session-user |
|---|---|
| c_f03_m300 | 0.467 [0.067, 0.867] |
| c_s2_m300 | 0.467 [0.067, 0.867] |
| limbo_v4 | 0.467 [0.067, 0.867] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
