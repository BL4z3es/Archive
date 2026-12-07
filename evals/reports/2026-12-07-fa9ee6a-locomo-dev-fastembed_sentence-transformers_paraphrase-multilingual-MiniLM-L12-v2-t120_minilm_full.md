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
  "embedder": "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
  "store": "memory",
  "conditions": [
    "limbo_v4"
  ],
  "set": {},
  "git": "fa9ee6a",
  "system": "limbo",
  "elapsed_s": 120.3,
  "rows": 924,
  "python": "3.12.3",
  "cpu_count": 6
}
```

Worlds: 2. Tasks: 231. Load rows: 924. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.788 [0.738, 0.834] | 0.027 [0.025, 0.029] | 0.052 [0.047, 0.056] | 0.736 [0.680, 0.792] | 0.008 [0.006, 0.010] | 1693 | 59.9 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.488 [0.372, 0.593] | 0.873 [0.794, 0.952] | 0.500 [0.272, 0.773] | 0.882 [0.825, 0.939] |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.902 [0.867, 0.933] | 0.012 [0.011, 0.013] | 0.023 [0.022, 0.025] | 0.857 [0.810, 0.896] | 0.005 [0.004, 0.005] | 4739 | 83.2 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.703 [0.597, 0.806] | 0.984 [0.952, 1.000] | 0.636 [0.409, 0.864] | 0.956 [0.917, 0.987] |

## Window 16384 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.965 [0.946, 0.982] | 0.006 [0.006, 0.006] | 0.012 [0.011, 0.013] | 0.935 [0.905, 0.965] | 0.004 [0.003, 0.004] | 10834 | 79.5 |

### Recall by gold tag, window 16384

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.891 [0.822, 0.955] | 0.984 [0.952, 1.000] | 0.970 [0.909, 1.000] | 0.982 [0.956, 1.000] |

## Window 32768 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.996 [0.987, 1.000] | 0.004 [0.003, 0.004] | 0.007 [0.007, 0.007] | 0.996 [0.987, 1.000] | 0.003 [0.003, 0.003] | 20746 | 89.3 |

### Recall by gold tag, window 32768

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.991 [0.974, 1.000] |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
