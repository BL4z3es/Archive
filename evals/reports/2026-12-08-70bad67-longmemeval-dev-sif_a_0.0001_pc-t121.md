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
  "embedder": "sif:a=0.0001:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 35.5,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.715 [0.631, 0.800] | 0.051 [0.044, 0.059] | 0.093 [0.080, 0.106] | 0.617 [0.521, 0.713] | - | 1673 | 17.0 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.900 [0.800, 1.000] | 0.633 [0.481, 0.776] | 0.970 [0.909, 1.000] | 0.667 [0.333, 1.000] | 0.615 [0.308, 0.846] | 0.635 [0.461, 0.799] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.861 [0.800, 0.921] | 0.030 [0.027, 0.035] | 0.058 [0.051, 0.066] | 0.787 [0.702, 0.862] | - | 4730 | 18.7 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.832 [0.708, 0.931] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.795 [0.564, 0.949] | 0.783 [0.648, 0.900] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.940 [0.898, 0.975] | 0.016 [0.014, 0.018] | 0.031 [0.027, 0.036] | 0.883 [0.819, 0.936] | - | 10845 | 22.4 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.942 [0.865, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.949 [0.846, 1.000] | 0.894 [0.790, 0.970] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.963 [0.926, 0.990] | 0.009 [0.008, 0.010] | 0.018 [0.016, 0.020] | 0.926 [0.872, 0.979] | - | 20786 | 25.9 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.962 [0.885, 1.000] | 1.000 [1.000, 1.000] | 0.917 [0.750, 1.000] | 0.949 [0.846, 1.000] | 0.942 [0.855, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
