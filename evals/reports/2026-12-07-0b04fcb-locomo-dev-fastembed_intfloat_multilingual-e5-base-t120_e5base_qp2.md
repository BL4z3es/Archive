# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 1,
  "windows": [
    4096,
    8192
  ],
  "embedder": "fastembed:intfloat/multilingual-e5-base",
  "store": "memory",
  "conditions": [
    "r_embed_qp"
  ],
  "set": {},
  "git": "0b04fcb",
  "system": "limbo",
  "elapsed_s": 79.5,
  "rows": 300,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 150. Load rows: 300. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.578 [0.503, 0.653] | 0.031 [0.026, 0.035] | 0.058 [0.050, 0.066] | 0.533 [0.453, 0.620] | 0.011 [0.007, 0.014] | 1690 | 87.0 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.242 [0.141, 0.349] | 0.514 [0.351, 0.676] | 0.364 [0.136, 0.636] | 0.800 [0.700, 0.886] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.667 [0.594, 0.732] | 0.013 [0.012, 0.014] | 0.026 [0.023, 0.028] | 0.620 [0.540, 0.693] | 0.005 [0.004, 0.007] | 4745 | 79.3 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.299 [0.182, 0.422] | 0.649 [0.486, 0.784] | 0.500 [0.227, 0.773] | 0.871 [0.786, 0.943] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
