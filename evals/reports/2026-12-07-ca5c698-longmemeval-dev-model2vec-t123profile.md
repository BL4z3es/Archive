# Eval report: longmemeval (dev)

## Config

```json
{
  "suite": "longmemeval",
  "split": "dev",
  "seeds": null,
  "limit": 1,
  "windows": [
    4096
  ],
  "embedder": "model2vec",
  "store": "memory",
  "conditions": [
    "limbo_v4",
    "c_s2_m300"
  ],
  "set": {},
  "git": "ca5c698",
  "system": "limbo",
  "elapsed_s": 55.3,
  "rows": 2,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 1. Load rows: 2. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| c_s2_m300 | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | - | 1677 | 269.8 |
| limbo_v4 | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | - | 1677 | 85.9 |

### Recall by gold tag, window 4096

| condition | single-session-user |
|---|---|
| c_s2_m300 | 0.000 [0.000, 0.000] |
| limbo_v4 | 0.000 [0.000, 0.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
