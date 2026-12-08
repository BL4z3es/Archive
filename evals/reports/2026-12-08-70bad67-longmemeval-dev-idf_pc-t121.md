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
  "embedder": "idf:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 38.1,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.364 [0.285, 0.455] | 0.029 [0.022, 0.036] | 0.052 [0.040, 0.064] | 0.234 [0.149, 0.330] | - | 1675 | 20.0 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.500 [0.300, 0.667] | 0.270 [0.149, 0.401] | 0.227 [0.045, 0.500] | 0.000 [0.000, 0.000] | 0.308 [0.077, 0.538] | 0.575 [0.419, 0.732] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.478 [0.394, 0.577] | 0.018 [0.015, 0.022] | 0.035 [0.028, 0.042] | 0.340 [0.245, 0.447] | - | 4735 | 20.0 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.667 [0.533, 0.833] | 0.404 [0.257, 0.555] | 0.318 [0.091, 0.591] | 0.167 [0.000, 0.500] | 0.333 [0.103, 0.590] | 0.678 [0.519, 0.829] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.663 [0.585, 0.744] | 0.013 [0.011, 0.015] | 0.026 [0.022, 0.030] | 0.521 [0.426, 0.617] | - | 10858 | 22.0 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.800 [0.667, 0.933] | 0.627 [0.487, 0.755] | 0.485 [0.212, 0.788] | 0.333 [0.000, 0.667] | 0.641 [0.385, 0.872] | 0.800 [0.646, 0.923] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.772 [0.696, 0.845] | 0.009 [0.008, 0.011] | 0.018 [0.016, 0.021] | 0.670 [0.574, 0.766] | - | 20812 | 24.1 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.867 [0.767, 0.967] | 0.779 [0.644, 0.894] | 0.606 [0.333, 0.879] | 0.333 [0.000, 0.667] | 0.718 [0.462, 0.923] | 0.926 [0.859, 0.978] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
