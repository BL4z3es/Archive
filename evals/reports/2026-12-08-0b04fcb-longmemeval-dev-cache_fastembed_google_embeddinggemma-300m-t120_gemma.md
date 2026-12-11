# Eval report: longmemeval (dev)

## Config

```json
{
  "suite": "longmemeval",
  "split": "dev",
  "seeds": null,
  "limit": null,
  "windows": [
    4096,
    8192,
    16384,
    32768
  ],
  "embedder": "cache:fastembed:google/embeddinggemma-300m",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "0b04fcb",
  "system": "limbo",
  "elapsed_s": 20740.9,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.838 [0.778, 0.894] | 0.073 [0.065, 0.081] | 0.132 [0.118, 0.145] | 0.723 [0.628, 0.809] | - | 1677 | 76.0 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.900 [0.800, 1.000] | 0.749 [0.621, 0.855] | 1.000 [1.000, 1.000] | 0.917 [0.750, 1.000] | 0.795 [0.564, 0.949] | 0.825 [0.706, 0.935] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.925 [0.880, 0.963] | 0.040 [0.036, 0.045] | 0.076 [0.069, 0.084] | 0.862 [0.787, 0.926] | - | 4737 | 18.0 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.888 [0.788, 0.974] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.897 [0.718, 1.000] | 0.880 [0.777, 0.964] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.968 [0.936, 0.990] | 0.019 [0.017, 0.022] | 0.037 [0.033, 0.042] | 0.926 [0.872, 0.968] | - | 10854 | 20.8 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.955 [0.885, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.897 [0.718, 1.000] | 0.977 [0.939, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.995 [0.986, 1.000] | 0.010 [0.009, 0.012] | 0.020 [0.018, 0.023] | 0.979 [0.947, 1.000] | - | 20795 | 25.4 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.923, 1.000] | 0.993 [0.978, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
