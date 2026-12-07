# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 2,
  "windows": [
    16384,
    32768
  ],
  "embedder": "fastembed:google/embeddinggemma-300m",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "b00c669",
  "system": "limbo",
  "elapsed_s": 761.1,
  "rows": 462,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 462. Cells: mean and 95% bootstrap CI over tasks.

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.988 [0.975, 0.998] | 0.006 [0.006, 0.006] | 0.012 [0.011, 0.013] | 0.978 [0.957, 0.996] | 0.003 [0.003, 0.004] | 10831 | 708.6 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.953 [0.884, 1.000] | 1.000 [1.000, 1.000] | 0.924 [0.818, 1.000] | 1.000 [1.000, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 0.003 [0.003, 0.004] | 0.007 [0.006, 0.007] | 1.000 [1.000, 1.000] | 0.003 [0.003, 0.003] | 20742 | 603.1 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
