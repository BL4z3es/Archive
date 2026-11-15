# Archive

A three-tier memory system for LLM agents, built as a research proof of concept (paper + TÜBİTAK 2204-A). See [ADR-0010](context/decisions/ADR-0010-research-poc.md).

| Tier | What it holds | In the context window |
|---|---|---|
| **Short-term memory** | The current task: instruction, plan, ordered to-dos, reasoning chain | Always, in full |
| **Limbo** | Skills, terms and memories relevant to the current task, preloaded from the long-term graph by embedding neighbourhood and graph relations; cleared on task change; sized by the model's context window | Always, within its budget |
| **Long-term memory** | Everything: a graph with word-labelled edges and one embedding per node, every chat, every node version, every time a node was read | Through search tools |

**The claim under test:** at the same token budget, Limbo puts more of the needed knowledge in front of the model, with less stale material, than a chat-history window, vector RAG, BM25, hybrid search, graph BFS or personalised PageRank. Evidence: public benchmarks (LongMemEval, LoCoMo) plus a controlled bilingual task-switching benchmark (TaskWorld), with bootstrap confidence intervals. See [`evals/README.md`](evals/README.md).

## Quick start

```bash
python3 -m venv env
env/bin/pip install -e ".[dev,embed]"
env/bin/python -m pytest
env/bin/python -m evals.run --suite smoke
```

Windows: `py -m venv env`, then `env\Scripts\pip ...` and `env\Scripts\python ...` with the same arguments.

## Read order

1. [`CLAUDE.md`](CLAUDE.md): how to work in this repo
2. [`context/RULES.md`](context/RULES.md)
3. [`context/CONTEXT.md`](context/CONTEXT.md): the three tiers and the research question
4. [`context/ARCHITECTURE.md`](context/ARCHITECTURE.md): modules and the exact Limbo algorithm
5. [`context/API.md`](context/API.md), [`context/DATA_MODEL.md`](context/DATA_MODEL.md): contracts
6. [`evals/README.md`](evals/README.md): how the claim is measured
7. [`tasks/BOARD.md`](tasks/BOARD.md): status
