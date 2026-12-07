# Eval report: locomo (dev)

## Config

```json
{
  "suite": "locomo",
  "split": "dev",
  "seeds": null,
  "limit": null,
  "windows": [
    4096,
    8192,
    16384,
    32768
  ],
  "embedder": "fastembed:intfloat/multilingual-e5-base",
  "store": "memory",
  "conditions": [
    "r_embed_qp"
  ],
  "set": {},
  "git": "fa9ee6a",
  "system": "limbo",
  "elapsed_s": 356.9,
  "rows": 924,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.615 [0.557, 0.676] | 0.032 [0.029, 0.035] | 0.060 [0.054, 0.066] | 0.567 [0.502, 0.636] | 0.009 [0.007, 0.012] | 1689 | 145.3 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.245 [0.161, 0.340] | 0.651 [0.524, 0.762] | 0.364 [0.136, 0.636] | 0.759 [0.684, 0.833] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.704 [0.648, 0.762] | 0.013 [0.012, 0.015] | 0.026 [0.024, 0.029] | 0.658 [0.602, 0.719] | 0.006 [0.005, 0.007] | 4743 | 127.1 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.338 [0.236, 0.450] | 0.762 [0.651, 0.857] | 0.500 [0.227, 0.773] | 0.829 [0.763, 0.895] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.826 [0.779, 0.870] | 0.008 [0.007, 0.008] | 0.015 [0.014, 0.017] | 0.775 [0.723, 0.827] | 0.004 [0.004, 0.005] | 10808 | 161.2 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.570 [0.457, 0.674] | 0.889 [0.810, 0.952] | 0.667 [0.394, 0.909] | 0.904 [0.851, 0.956] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.845 [0.799, 0.885] | 0.006 [0.005, 0.006] | 0.012 [0.011, 0.012] | 0.788 [0.736, 0.835] | 0.004 [0.004, 0.005] | 16127 | 203.0 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.624 [0.525, 0.721] | 0.889 [0.810, 0.952] | 0.758 [0.515, 1.000] | 0.912 [0.860, 0.965] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
