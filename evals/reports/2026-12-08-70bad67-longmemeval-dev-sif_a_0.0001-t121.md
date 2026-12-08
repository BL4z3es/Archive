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
  "embedder": "sif:a=0.0001",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 34.3,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.744 [0.666, 0.827] | 0.053 [0.045, 0.061] | 0.096 [0.082, 0.110] | 0.649 [0.553, 0.745] | - | 1672 | 18.6 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.900 [0.800, 1.000] | 0.633 [0.481, 0.776] | 0.970 [0.909, 1.000] | 0.833 [0.500, 1.000] | 0.692 [0.462, 0.923] | 0.664 [0.490, 0.825] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.866 [0.804, 0.923] | 0.031 [0.027, 0.036] | 0.059 [0.052, 0.067] | 0.787 [0.702, 0.862] | - | 4730 | 18.7 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.848 [0.728, 0.939] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.795 [0.564, 0.949] | 0.783 [0.648, 0.900] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.939 [0.896, 0.973] | 0.016 [0.014, 0.018] | 0.031 [0.027, 0.035] | 0.883 [0.819, 0.936] | - | 10844 | 23.2 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.942 [0.865, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.949 [0.846, 1.000] | 0.887 [0.783, 0.962] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.967 [0.934, 0.993] | 0.009 [0.008, 0.010] | 0.018 [0.016, 0.021] | 0.947 [0.904, 0.989] | - | 20786 | 28.6 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.971 [0.913, 1.000] | 1.000 [1.000, 1.000] | 0.917 [0.750, 1.000] | 0.949 [0.846, 1.000] | 0.949 [0.862, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
