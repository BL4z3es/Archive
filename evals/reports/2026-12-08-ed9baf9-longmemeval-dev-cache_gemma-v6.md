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
  "embedder": "cache:gemma",
  "rerank": "",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "ed9baf9",
  "system": "limbo",
  "elapsed_s": 149.5,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.840 [0.776, 0.895] | 0.094 [0.083, 0.106] | 0.164 [0.147, 0.182] | 0.745 [0.659, 0.830] | - | 1679 | 326.2 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.900 [0.800, 1.000] | 0.749 [0.620, 0.865] | 1.000 [1.000, 1.000] | 0.917 [0.750, 1.000] | 0.897 [0.718, 1.000] | 0.772 [0.630, 0.915] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.926 [0.881, 0.963] | 0.051 [0.046, 0.057] | 0.095 [0.086, 0.105] | 0.872 [0.809, 0.936] | - | 4742 | 77.3 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.875 [0.763, 0.971] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.897 [0.718, 1.000] | 0.899 [0.812, 0.968] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.966 [0.936, 0.990] | 0.027 [0.024, 0.030] | 0.051 [0.046, 0.058] | 0.926 [0.872, 0.968] | - | 10868 | 87.3 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.949 [0.875, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.897 [0.718, 1.000] | 0.977 [0.942, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.989 [0.977, 1.000] | 0.014 [0.012, 0.016] | 0.027 [0.024, 0.031] | 0.968 [0.936, 1.000] | - | 20820 | 100.2 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.981 [0.942, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.923, 1.000] | 0.993 [0.978, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
