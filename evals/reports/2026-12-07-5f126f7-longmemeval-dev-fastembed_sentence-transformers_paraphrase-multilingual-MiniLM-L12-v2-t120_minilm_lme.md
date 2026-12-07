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
  "embedder": "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "5f126f7",
  "system": "limbo",
  "elapsed_s": 2537.4,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.671 [0.589, 0.747] | 0.070 [0.059, 0.082] | 0.123 [0.105, 0.142] | 0.553 [0.447, 0.649] | - | 1679 | 212.0 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.833 [0.667, 0.967] | 0.496 [0.359, 0.638] | 1.000 [1.000, 1.000] | 0.583 [0.250, 0.917] | 0.821 [0.615, 0.975] | 0.543 [0.370, 0.717] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.799 [0.731, 0.868] | 0.043 [0.038, 0.048] | 0.080 [0.071, 0.090] | 0.723 [0.628, 0.809] | - | 4742 | 203.2 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.967 [0.900, 1.000] | 0.788 [0.667, 0.891] | 1.000 [1.000, 1.000] | 0.667 [0.333, 1.000] | 0.821 [0.615, 0.975] | 0.628 [0.448, 0.804] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.896 [0.838, 0.946] | 0.025 [0.022, 0.028] | 0.047 [0.042, 0.053] | 0.840 [0.766, 0.915] | - | 10871 | 209.4 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.897 [0.782, 0.981] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.897 [0.718, 1.000] | 0.791 [0.646, 0.919] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.923 [0.866, 0.970] | 0.014 [0.012, 0.015] | 0.027 [0.023, 0.030] | 0.883 [0.809, 0.947] | - | 20824 | 213.6 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.939 [0.843, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.897 [0.718, 1.000] | 0.855 [0.717, 0.978] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
