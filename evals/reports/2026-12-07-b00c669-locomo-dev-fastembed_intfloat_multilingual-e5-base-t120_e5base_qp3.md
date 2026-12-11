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
  "git": "b00c669",
  "system": "limbo",
  "elapsed_s": 750.5,
  "rows": 924,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.653 [0.597, 0.712] | 0.018 [0.016, 0.020] | 0.035 [0.032, 0.039] | 0.606 [0.550, 0.671] | 0.007 [0.005, 0.008] | 1690 | 545.7 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.276 [0.184, 0.390] | 0.683 [0.571, 0.794] | 0.409 [0.182, 0.682] | 0.803 [0.732, 0.877] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.810 [0.768, 0.857] | 0.009 [0.008, 0.010] | 0.018 [0.017, 0.020] | 0.749 [0.701, 0.801] | 0.004 [0.004, 0.005] | 4732 | 554.7 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.547 [0.450, 0.645] | 0.921 [0.857, 0.984] | 0.606 [0.333, 0.879] | 0.868 [0.803, 0.930] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.946 [0.921, 0.969] | 0.005 [0.005, 0.006] | 0.010 [0.010, 0.011] | 0.918 [0.883, 0.952] | 0.003 [0.003, 0.003] | 10824 | 577.9 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.820 [0.733, 0.915] | 1.000 [1.000, 1.000] | 0.788 [0.545, 1.000] | 0.978 [0.952, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| r_embed_qp | 0.994 [0.983, 1.000] | 0.003 [0.003, 0.004] | 0.007 [0.006, 0.007] | 0.991 [0.978, 1.000] | 0.003 [0.003, 0.003] | 20738 | 612.4 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| r_embed_qp | 0.965 [0.907, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
