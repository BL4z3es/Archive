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
  "embedder": "model2vec",
  "rerank": "cache:gemma",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "01acc38",
  "system": "limbo",
  "elapsed_s": 146.9,
  "rows": 376,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 94. Tasks: 94. Load rows: 376. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.883 [0.832, 0.931] | 0.117 [0.104, 0.132] | 0.199 [0.179, 0.222] | 0.819 [0.745, 0.894] | - | 1679 | 51.6 |

### Recall by gold tag, window 4096

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 0.967 [0.900, 1.000] | 0.811 [0.679, 0.923] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.897 [0.718, 1.000] | 0.816 [0.681, 0.936] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.956 [0.928, 0.981] | 0.055 [0.049, 0.062] | 0.101 [0.091, 0.113] | 0.904 [0.851, 0.957] | - | 4741 | 60.0 |

### Recall by gold tag, window 8192

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.936 [0.849, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.923, 1.000] | 0.906 [0.823, 0.971] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.981 [0.965, 0.995] | 0.026 [0.022, 0.030] | 0.049 [0.043, 0.057] | 0.936 [0.893, 0.979] | - | 10863 | 83.8 |

### Recall by gold tag, window 16384

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.965 [0.913, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.923, 1.000] | 0.978 [0.942, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.992 [0.983, 1.000] | 0.013 [0.011, 0.015] | 0.025 [0.021, 0.029] | 0.968 [0.936, 1.000] | - | 20809 | 99.8 |

### Recall by gold tag, window 32768

| condition | knowledge-update | multi-session | single-session-assistant | single-session-preference | single-session-user | temporal-reasoning |
|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.990 [0.971, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.974 [0.923, 1.000] | 0.993 [0.978, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
