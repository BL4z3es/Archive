# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 2,
  "windows": [
    4096,
    8192
  ],
  "embedder": "fastembed:google/embeddinggemma-300m",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "21f15f0",
  "system": "limbo",
  "elapsed_s": 135.0,
  "rows": 462,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 462. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.821 [0.777, 0.864] | 0.026 [0.024, 0.028] | 0.050 [0.046, 0.054] | 0.771 [0.719, 0.823] | 0.008 [0.006, 0.009] | 1692 | 92.7 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.530 [0.422, 0.641] | 0.937 [0.873, 0.984] | 0.621 [0.394, 0.848] | 0.886 [0.829, 0.939] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.909 [0.879, 0.937] | 0.011 [0.011, 0.012] | 0.022 [0.021, 0.024] | 0.861 [0.818, 0.905] | 0.004 [0.004, 0.005] | 4737 | 95.8 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.703 [0.593, 0.806] | 0.984 [0.952, 1.000] | 0.697 [0.500, 0.864] | 0.965 [0.930, 0.991] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
