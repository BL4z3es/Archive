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
  "embedder": "sif:a=0.001:pc",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 41.8,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.744 [0.668, 0.822] | 0.054 [0.046, 0.062] | 0.097 [0.084, 0.112] | 0.660 [0.564, 0.755] | - | 1672 | 17.9 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.933 [0.833, 1.000] | 0.704 [0.563, 0.827] | 0.970 [0.909, 1.000] | 0.667 [0.333, 1.000] | 0.564 [0.308, 0.821] | 0.678 [0.512, 0.839] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.843 [0.780, 0.906] | 0.030 [0.026, 0.035] | 0.057 [0.049, 0.066] | 0.777 [0.691, 0.851] | - | 4730 | 19.1 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.845 [0.718, 0.941] | 1.000 [1.000, 1.000] | 0.667 [0.333, 1.000] | 0.718 [0.462, 0.923] | 0.781 [0.638, 0.901] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.939 [0.894, 0.974] | 0.016 [0.014, 0.018] | 0.031 [0.027, 0.035] | 0.883 [0.819, 0.936] | - | 10844 | 23.3 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.942 [0.865, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.949 [0.846, 1.000] | 0.887 [0.781, 0.971] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.954 [0.913, 0.986] | 0.009 [0.008, 0.010] | 0.018 [0.016, 0.020] | 0.915 [0.862, 0.968] | - | 20787 | 27.0 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.962 [0.885, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.949 [0.846, 1.000] | 0.928 [0.841, 0.993] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
