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
    8192
  ],
  "embedder": "model2vec",
  "rerank": "",
  "store": "sqlite",
  "text_rank": [
    "default",
    1.2,
    0.75
  ],
  "counter": "char",
  "audit_counter": "",
  "xr": "",
  "ctx_index": "",
  "conditions": [
    "limbo_v4",
    "limbo_v7",
    "bm25",
    "hybrid_rrf",
    "vector_rag"
  ],
  "set": {},
  "git": "b6c148a",
  "system": "limbo_v4",
  "elapsed_s": 20.1,
  "rows": 2310,
  "python": "3.13.18",
  "cpu_count": 4
}
```

Worlds: 2. Tasks: 231. Load rows: 2310. Cells: mean and 95% bootstrap CI over tasks.

## Window 4096 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.812 [0.764, 0.853] | 0.031 [0.029, 0.034] | 0.059 [0.055, 0.064] | 0.753 [0.697, 0.805] | 0.011 [0.009, 0.013] | 1695 | 7.8 |
| bm25 | 0.605 [0.547, 0.666] | 0.036 [0.033, 0.040] | 0.067 [0.061, 0.074] | 0.563 [0.498, 0.628] | 0.009 [0.006, 0.012] | 1688 | 4.9 |
| hybrid_rrf | 0.639 [0.587, 0.694] | 0.040 [0.036, 0.044] | 0.075 [0.068, 0.082] | 0.580 [0.519, 0.645] | 0.011 [0.008, 0.014] | 1688 | 5.5 |
| limbo_v7 | 0.809 [0.760, 0.852] | 0.031 [0.029, 0.034] | 0.059 [0.055, 0.064] | 0.753 [0.697, 0.805] | 0.011 [0.009, 0.013] | 1695 | 9.6 |
| vector_rag | 0.605 [0.545, 0.664] | 0.039 [0.035, 0.044] | 0.073 [0.066, 0.081] | 0.558 [0.494, 0.619] | 0.011 [0.008, 0.014] | 1689 | 4.2 |

### Recall by gold tag, window 4096

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.524 [0.405, 0.634] | 0.968 [0.921, 1.000] | 0.455 [0.227, 0.682] | 0.868 [0.811, 0.925] |
| bm25 | 0.228 [0.143, 0.323] | 0.841 [0.746, 0.921] | 0.364 [0.136, 0.636] | 0.640 [0.557, 0.728] |
| hybrid_rrf | 0.329 [0.233, 0.430] | 0.905 [0.825, 0.968] | 0.273 [0.091, 0.455] | 0.645 [0.561, 0.732] |
| limbo_v7 | 0.529 [0.409, 0.638] | 0.952 [0.889, 1.000] | 0.455 [0.227, 0.682] | 0.868 [0.811, 0.925] |
| vector_rag | 0.379 [0.260, 0.497] | 0.857 [0.778, 0.937] | 0.318 [0.091, 0.545] | 0.579 [0.491, 0.671] |

### Paired: limbo_v4 minus each condition, window 4096

| vs | Δ recall [CI] | p(Δ<=0) | Δ full_support [CI] | p(Δ<=0) |
|---|---|---|---|---|
| bm25 | +0.206 [+0.149, +0.262] | 0.000 | +0.190 [+0.130, +0.247] | 0.000 |
| hybrid_rrf | +0.173 [+0.122, +0.219] | 0.000 | +0.173 [+0.121, +0.225] | 0.000 |
| limbo_v7 | +0.003 [-0.003, +0.013] | 0.371 | +0.000 [-0.013, +0.013] | 0.668 |
| vector_rag | +0.207 [+0.155, +0.257] | 0.000 | +0.195 [+0.143, +0.247] | 0.000 |

## Window 8192 tokens

| condition | recall | precision | f1 | full_support | leak | tokens | ms |
|---|---|---|---|---|---|---|---|
| limbo_v4 | 0.887 [0.847, 0.921] | 0.013 [0.012, 0.014] | 0.025 [0.023, 0.027] | 0.840 [0.788, 0.883] | 0.006 [0.005, 0.007] | 4742 | 10.4 |
| bm25 | 0.701 [0.651, 0.759] | 0.016 [0.015, 0.017] | 0.031 [0.028, 0.034] | 0.645 [0.584, 0.710] | 0.005 [0.004, 0.006] | 4738 | 5.0 |
| hybrid_rrf | 0.779 [0.734, 0.823] | 0.018 [0.017, 0.020] | 0.035 [0.033, 0.038] | 0.710 [0.654, 0.762] | 0.006 [0.005, 0.007] | 4745 | 5.5 |
| limbo_v7 | 0.887 [0.847, 0.921] | 0.013 [0.012, 0.014] | 0.025 [0.023, 0.027] | 0.840 [0.788, 0.883] | 0.006 [0.005, 0.007] | 4741 | 12.8 |
| vector_rag | 0.742 [0.686, 0.794] | 0.018 [0.016, 0.019] | 0.034 [0.031, 0.038] | 0.688 [0.623, 0.749] | 0.006 [0.005, 0.007] | 4744 | 4.1 |

### Recall by gold tag, window 8192

| condition | cat1 | cat2 | cat3 | cat4 |
|---|---|---|---|---|
| limbo_v4 | 0.769 [0.667, 0.860] | 1.000 [1.000, 1.000] | 0.712 [0.515, 0.909] | 0.886 [0.833, 0.939] |
| bm25 | 0.369 [0.272, 0.477] | 0.952 [0.889, 1.000] | 0.364 [0.136, 0.636] | 0.719 [0.640, 0.798] |
| hybrid_rrf | 0.583 [0.479, 0.676] | 0.968 [0.921, 1.000] | 0.455 [0.182, 0.727] | 0.781 [0.706, 0.855] |
| limbo_v7 | 0.769 [0.667, 0.860] | 1.000 [1.000, 1.000] | 0.712 [0.515, 0.909] | 0.886 [0.833, 0.939] |
| vector_rag | 0.614 [0.495, 0.719] | 0.937 [0.873, 0.984] | 0.591 [0.364, 0.774] | 0.697 [0.610, 0.785] |

### Paired: limbo_v4 minus each condition, window 8192

| vs | Δ recall [CI] | p(Δ<=0) | Δ full_support [CI] | p(Δ<=0) |
|---|---|---|---|---|
| bm25 | +0.186 [+0.132, +0.245] | 0.000 | +0.195 [+0.134, +0.260] | 0.000 |
| hybrid_rrf | +0.108 [+0.064, +0.155] | 0.000 | +0.130 [+0.078, +0.186] | 0.000 |
| limbo_v7 | +0.000 [+0.000, +0.000] | 1.000 | +0.000 [+0.000, +0.000] | 1.000 |
| vector_rag | +0.145 [+0.096, +0.192] | 0.000 | +0.152 [+0.099, +0.203] | 0.000 |

## Threats to validity

- **TaskWorld is designed by the authors.** Its structure (skills shared across projects, facts two or more edges away) is the kind Limbo was built for. Treat it as a controlled probe of mechanisms; public benchmarks carry the headline claim.
- **Public benchmarks are scored at retrieval level.** A gold turn in the context is necessary, not sufficient, for a correct answer. No LLM answer accuracy is measured.
- **Public graphs are heuristic** (turn adjacency, session membership, capitalised-token co-mention), not LLM-extracted; a better graph may change the ranking of graph methods.
- **The hashing embedder has no semantics.** `hashing` results measure lexical structure only; `model2vec` results are the meaningful ones for `semantic` and `crosslingual`.
- **Token counts are estimated** (3.5 characters per token), the same way for every condition.
- **Parameters are tuned on dev splits only** and frozen before test runs; see the config.
