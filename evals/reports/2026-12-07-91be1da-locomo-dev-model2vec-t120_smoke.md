# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 1,
  "windows": [
    4096
  ],
  "embedder": "model2vec",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "91be1da",
  "system": "limbo",
  "elapsed_s": 970.9,
  "rows": 150,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 150. Load rows: 150. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.745 [0.682, 0.804] | 0.027 [0.024, 0.030] | 0.052 [0.047, 0.057] | 0.687 [0.613, 0.760] | 0.009 [0.006, 0.011] | 1693 | 17.1 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.477 [0.328, 0.612] | 0.892 [0.784, 0.973] | 0.409 [0.227, 0.636] | 0.843 [0.757, 0.929] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
