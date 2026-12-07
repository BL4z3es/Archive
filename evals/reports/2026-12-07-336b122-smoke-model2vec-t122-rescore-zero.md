# Eval report: smoke

## Config

```json
{
  "suite": "smoke",
  "split": null,
  "seeds": null,
  "limit": null,
  "windows": [
    4096,
    8192
  ],
  "embedder": "model2vec",
  "store": "memory",
  "conditions": [
    "r_learned_rescore"
  ],
  "set": {},
  "git": "336b122",
  "system": "limbo",
  "elapsed_s": 60.2,
  "rows": 40,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 6. Load rows: 40. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_learned_rescore | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 1633 | 499.0 |

### Recall by gold tag, window 4096

| condition | crosslingual | direct | multihop | semantic | skill |
|---|---|---|---|---|---|
| r_learned_rescore | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_learned_rescore | 0.911 [0.733, 1.000] | 0.012 [0.009, 0.014] | 0.024 [0.018, 0.027] | 0.889 [0.667, 1.000] | 0.019 [0.015, 0.023] | 4637 | 365.5 |

### Recall by gold tag, window 8192

| condition | crosslingual | direct | multihop | semantic | skill |
|---|---|---|---|---|---|
| r_learned_rescore | 0.800 [0.400, 1.000] | 1.000 [1.000, 1.000] | 0.833 [0.500, 1.000] | 0.833 [0.500, 1.000] | 0.833 [0.500, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
