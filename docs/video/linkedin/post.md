# LinkedIn post text (draft)

The first two lines show before "see more": they are the second hook. Every number is from docs/RESULTS.md §10.

---

An AI agent's memory grows with every chat. Its context window does not.

I built Archive, a memory system for LLM agents, around one idea: give each task its own working memory.

How it works:
- Short-term memory holds the task and its plan.
- Long-term memory holds everything, as a graph. Nothing is deleted.
- Limbo sits between them. When a task starts, it preloads what that task needs. When the task changes, it clears. There is no language model call, and the same input always gives the same result.

Results so far (Agent Memory Benchmark, held-out questions, 16k window):
- 91.3% correct on LoCoMo and 95.0% on LongMemEval, with a median context of about 10k tokens.
- With the same models and the same 8k window, the benchmark's BM25 baseline scores 65.7% on LoCoMo. Archive v3 scores 84.3%.

Still weak: questions about time (85.3% on LoCoMo). That is the target of the next version.

Archive is a TÜBİTAK 2204-A research project, and I am now preparing a paper. If you work on agent memory or retrieval, I would value your feedback, especially on the baselines you would expect to see.

#LLM #AIAgents #MachineLearning
