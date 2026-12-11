# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": 1,
  "windows": [
    16384,
    32768
  ],
  "embedder": "fastembed:intfloat/multilingual-e5-base",
  "store": "memory",
  "conditions": [
    "r_embed_qp"
  ],
  "set": {},
  "git": "21f15f0",
  "system": "limbo",
  "elapsed_s": 104.7,
  "rows": 300,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 1. Tasks: 150. Load rows: 300. Cells: mean and 95% bootstrap CI over tasks.

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.799 [0.737, 0.853] | 0.008 [0.007, 0.008] | 0.015 [0.014, 0.017] | 0.740 [0.667, 0.813] | 0.004 [0.003, 0.004] | 10824 | 136.4 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.518 [0.388, 0.641] | 0.811 [0.676, 0.919] | 0.667 [0.394, 0.909] | 0.943 [0.886, 0.986] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.825 [0.772, 0.874] | 0.006 [0.005, 0.006] | 0.011 [0.010, 0.012] | 0.753 [0.687, 0.820] | 0.004 [0.004, 0.005] | 17331 | 116.8 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.576 [0.458, 0.693] | 0.811 [0.676, 0.919] | 0.758 [0.515, 1.000] | 0.957 [0.900, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
