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
  "embedder": "idf",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "70bad67",
  "system": "limbo",
  "elapsed_s": 32.7,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.349 [0.270, 0.442] | 0.026 [0.020, 0.033] | 0.048 [0.036, 0.060] | 0.223 [0.149, 0.309] | - | 1675 | 17.3 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.500 [0.300, 0.667] | 0.270 [0.148, 0.401] | 0.227 [0.045, 0.500] | 0.000 [0.000, 0.000] | 0.308 [0.077, 0.538] | 0.514 [0.348, 0.674] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.501 [0.417, 0.590] | 0.018 [0.015, 0.022] | 0.035 [0.028, 0.042] | 0.351 [0.255, 0.457] | - | 4734 | 19.0 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.633 [0.500, 0.767] | 0.456 [0.312, 0.594] | 0.394 [0.152, 0.667] | 0.167 [0.000, 0.500] | 0.410 [0.154, 0.692] | 0.655 [0.494, 0.813] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.671 [0.593, 0.752] | 0.013 [0.011, 0.015] | 0.026 [0.022, 0.030] | 0.532 [0.436, 0.638] | - | 10856 | 19.5 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.733 [0.600, 0.867] | 0.654 [0.513, 0.782] | 0.515 [0.242, 0.818] | 0.333 [0.000, 0.667] | 0.641 [0.385, 0.872] | 0.830 [0.690, 0.942] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.773 [0.700, 0.846] | 0.009 [0.008, 0.010] | 0.018 [0.015, 0.020] | 0.681 [0.585, 0.777] | - | 20810 | 23.4 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.867 [0.767, 0.967] | 0.779 [0.644, 0.894] | 0.636 [0.364, 0.909] | 0.333 [0.000, 0.667] | 0.718 [0.462, 0.923] | 0.917 [0.845, 0.978] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
