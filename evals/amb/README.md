# Archive on AMB (Agent Memory Benchmark)

[AMB](https://agentmemorybenchmark.ai) ([repo](https://github.com/vectorize-io/agent-memory-benchmark)) scores memory providers end to end: ingest a dataset, retrieve context per question, an answer model replies, a judge model grades. This folder plugs Archive in as provider `archive`. AMB is an external harness in its own environment, never an Archive dependency ([ADR-0012](../../context/decisions/ADR-0012-amb-external-harness.md)).

| File | Role | Imports AMB |
|---|---|---|
| `graph.py` | AMB documents -> the public-benchmark graph (`evals/public/common.py`) | no |
| `provider.py` | `ArchiveMemoryProvider`: one SQLite store per isolation unit, Limbo preload per question | yes |
| `run.py` | launcher: registers `archive` and temperature-0 LLMs `openrouter`, `nvidia`; stubs AMB's uninstalled optional providers | yes |
| `report.py` | markdown report from AMB result files (R9) | no |

## What the provider does

| Step | Behaviour |
|---|---|
| `ingest` | Groups documents by `user_id` (AMB's isolation unit: a LoCoMo conversation, a LongMemEval question). Turns become `MEMORY` nodes, sessions `ENTITY` nodes, with `in session`, `next` and heuristic `mentions` edges, embedded in one batch, stored in SQLite |
| `retrieve` (RAG mode) | The question becomes a task (`archive_tasks=False`, so questions never change each other's graph). Limbo is cleared and preloaded with the budget for `ARCHIVE_AMB_WINDOW`. Returns Limbo's rendered slot verbatim as one document, so the answer model gets exactly what the budget counted |
| `retrieve` (retrieval mode, `k` given) | The loaded turns as separate documents, best first |
| raw response | Always `None`: AMB's LoCoMo and LongMemEval prompts send `json.dumps(raw)` to the answer model instead of the context whenever raw is set. Per-query stats go to `<store>/archive/retrieve-log.jsonl` |
| threading | AMB calls providers from several threads; all Archive work runs on one dedicated thread (SQLite and Limbo are single-threaded), answer and judge calls stay concurrent |

| Setting | Default | Meaning |
|---|---|---|
| `ARCHIVE_AMB_WINDOW` | `8192` | model window the Limbo budget is derived from (8192 -> ~4,790 tokens) |
| `ARCHIVE_AMB_CONFIG` | `v1` | frozen dev config; `v2` adds `seed_tokens=250, backfill_k=200` (ADR-0011) |
| `ARCHIVE_AMB_EMBEDDER` | `model2vec` | Archive's embedder (R7) |

## Setup (separate environment)

```bash
git clone https://github.com/vectorize-io/agent-memory-benchmark amb
python3 -m venv amb-env
amb-env/bin/pip install --no-deps -e amb
amb-env/bin/pip install typer rich rank-bm25 python-dotenv httpx tiktoken scipy openai google-genai groq
amb-env/bin/pip install -e "<path-to-Archive>[embed]"
```

For the `claude` LLM, also `amb-env/bin/pip install claude-agent-sdk`. For AMB's `qdrant` (hybrid search) baseline: `torch` (CPU wheel), `sentence-transformers`, `qdrant-client`, `fastembed`.

`--no-deps` skips AMB's heavy optional providers (torch, qdrant, cognee, mem0, hindsight). `run.py` stubs those imports; AMB's `bm25` and `vanilla` baselines work.

## Run

Leaderboard models (needs OpenRouter credit; the leaderboard answers with Gemini 3.1 Pro, judges with Gemini 2.5 Flash-Lite):

```bash
export OMB_ANSWER_LLM=openrouter OMB_ANSWER_MODEL=google/gemini-3.1-pro-preview
export OMB_JUDGE_LLM=openrouter OMB_JUDGE_MODEL=google/gemini-2.5-flash-lite
export HF_HUB_OFFLINE=1   # after model2vec is cached once
amb-env/bin/python -m evals.amb.run run --dataset locomo --split locomo10 --category conv-41 --memory archive
amb-env/bin/python -m evals.amb.run run --dataset locomo --split locomo10 --category conv-41 --memory bm25
```

Claude via the Claude Agent SDK (T-115). Authenticate once with `claude login` (your Claude subscription) or set `ANTHROPIC_API_KEY`; the adapter reads no key itself:

```bash
export OMB_ANSWER_LLM=claude OMB_ANSWER_MODEL=claude-opus-5-5
export OMB_JUDGE_LLM=claude OMB_JUDGE_MODEL=claude-haiku-5-5
export OMB_CLAUDE_EFFORT=medium OMB_CLAUDE_LOG=claude-calls.jsonl   # optional
amb-env/bin/python -m evals.amb.run run --dataset locomo --split locomo10 \
  --category conv-41,conv-42,conv-43,conv-44,conv-47,conv-48,conv-49,conv-50 --memory archive
# LongMemEval held-out: point AMB at items 100-499 of longmemeval_s_cleaned.json
LONGMEMEVAL_DATA_PATH=longmemeval_s_test.json amb-env/bin/python -m evals.amb.run run \
  --dataset longmemeval --split s --memory archive
```

Each call is one isolated query: no tools, no settings files, empty working directory, structured JSON output. On Windows ARM64, `claude-agent-sdk` bundles the Claude Code CLI; check that it starts (`claude --version`) before a long run.

Report (published leaderboard files are in the AMB clone under `outputs/`):

```bash
env/bin/python -m evals.amb.report --conversation conv-41 \
  --runs outputs/locomo/archive/rag/locomo10.json outputs/locomo/bm25/rag/locomo10.json \
  --published amb/outputs/locomo/*/rag/locomo10.json.gz --out evals/reports/<name>.md
```

## Rules for reported numbers

| Rule | Why |
|---|---|
| Use held-out questions: never LoCoMo `conv-26` or `conv-30` | they are Archive's LoCoMo dev split (R8) |
| Compare paired only under the same answer and judge model | model choice moves AMB accuracy by more than most provider differences |
| Report abstentions judged correct | AMB's LoCoMo judge prompt accepts "not mentioned" answers when the gold says the fact is absent, and over-applies it |
| State the window | at 32k+ the Limbo budget exceeds a whole LoCoMo conversation (~11k to 22k tokens), so retrieval is not tested |

## History of adapter choices

| When | Change | Reason |
|---|---|---|
| before any scored run | window 8192, frozen v1 config, model2vec, held-out `conv-41` | v1 is the dev-selected config and beats v2 at 8k on both public test splits (docs/RESULTS.md §6.2); 8k is the smallest window where Limbo still chooses |
| after a 3-question smoke test, before the scored run | RAG mode returns Limbo's rendered slot instead of reformatted turn text | the reformatted text dropped relation lines and ids, so the model received about half the budgeted tokens (2.3k vs ~5k for `bm25`); not an accuracy-driven change |
