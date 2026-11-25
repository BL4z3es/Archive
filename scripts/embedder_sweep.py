"""T-111 embedder sweep. Runs in its own environment (pip install fastembed), never as an
Archive dependency (R3); see context/research/embedder-sweep.md.

Dev-only (LoCoMo conv-26, conv-30): rank of multi-evidence (category 1) gold turns under
local embedders, with each model card's query/passage prefixes. Prints one line per model.
Usage (from the repo root): <env>/bin/python scripts/embedder_sweep.py <cache_dir> [model ...]"""

import json
import re
import shutil
import sys
import time

import numpy as np
from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

R = "Represent this sentence for searching relevant passages: "
# model -> (query prefix, passage prefix, languages per model card)
SPEC = {
    "minishlab/potion-base-8M": ("", "", "en"),
    "minishlab/potion-retrieval-32M": ("", "", "en"),
    "minishlab/potion-multilingual-128M": ("", "", "multi"),
    "sentence-transformers/all-MiniLM-L6-v2": ("", "", "en"),
    "BAAI/bge-small-en-v1.5": (R, "", "en"),
    "BAAI/bge-base-en-v1.5": (R, "", "en"),
    "BAAI/bge-large-en-v1.5": (R, "", "en"),
    "snowflake/snowflake-arctic-embed-xs": (R, "", "en"),
    "snowflake/snowflake-arctic-embed-s": (R, "", "en"),
    "snowflake/snowflake-arctic-embed-m": (R, "", "en"),
    "snowflake/snowflake-arctic-embed-l": (R, "", "en"),
    "mixedbread-ai/mxbai-embed-large-v1": (R, "", "en"),
    "thenlper/gte-base": ("", "", "en"),
    "thenlper/gte-large": ("", "", "en"),
    "jinaai/jina-embeddings-v2-small-en": ("", "", "en"),
    "jinaai/jina-embeddings-v2-base-en": ("", "", "en"),
    "nomic-ai/nomic-embed-text-v1.5": ("search_query: ", "search_document: ", "en"),
    "ibm-granite/granite-embedding-small-english-r2": ("", "", "en"),
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": ("", "", "multi"),
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": ("", "", "multi"),
    "intfloat/multilingual-e5-large": ("query: ", "passage: ", "multi"),
    "custom/multilingual-e5-small": ("query: ", "passage: ", "multi"),
    "custom/multilingual-e5-base": ("query: ", "passage: ", "multi"),
    "custom/bge-m3": ("", "", "multi"),
    "jinaai/jina-embeddings-v3": ("", "", "multi"),  # task ids handled by fastembed
    "google/embeddinggemma-300m": (
        "task: search result | query: ",
        "title: none | text: ",
        "multi",
    ),
    "Qwen/Qwen3-Embedding-0.6B": (
        "Instruct: Given a question about a conversation, "
        "retrieve the messages that answer it\nQuery:",
        "",
        "multi",
    ),
}
CUSTOM = {
    "custom/multilingual-e5-small": (
        "intfloat/multilingual-e5-small",
        PoolingType.MEAN,
        384,
        "onnx/model.onnx",
        None,
    ),
    "custom/multilingual-e5-base": (
        "intfloat/multilingual-e5-base",
        PoolingType.MEAN,
        768,
        "onnx/model.onnx",
        None,
    ),
    "custom/bge-m3": (
        "BAAI/bge-m3",
        PoolingType.CLS,
        1024,
        "onnx/model.onnx",
        ["onnx/model.onnx_data"],
    ),
}
for name, (hf, pool, dim, f, extra) in CUSTOM.items():
    TextEmbedding.add_custom_model(
        name,
        pooling=pool,
        normalization=True,
        sources=ModelSource(hf=hf),
        dim=dim,
        model_file=f,
        additional_files=extra,
    )

with open("evals/data/locomo10.json", encoding="utf-8") as fh:
    src = {c["sample_id"]: c for c in json.load(fh)}
cache = sys.argv[1]
for name in sys.argv[2:] or list(SPEC):
    qp, dp, lang = SPEC[name]
    try:
        m = TextEmbedding(name, cache_dir=cache, threads=4)
        multitask = hasattr(m.model, "QUERY_TASK")
        ranks, t_ing, n_docs = [], 0.0, 0
        for cid in ("conv-26", "conv-30"):
            conv = src[cid]["conversation"]
            turns = {
                t["dia_id"]: f"{t['speaker']}: {t['text']}"
                for k, v in conv.items()
                if re.fullmatch(r"session_\d+", k)
                for t in v
            }
            ids = list(turns)
            t0 = time.perf_counter()
            D = np.array(list(m.passage_embed([dp + turns[i] for i in ids])), dtype=np.float32)
            t_ing += time.perf_counter() - t0
            n_docs += len(ids)
            D /= np.linalg.norm(D, axis=1, keepdims=True)
            qs = [q for q in src[cid]["qa"] if q["category"] == 1]
            Q = np.array(list(m.query_embed([qp + q["question"] for q in qs])), dtype=np.float32)
            Q /= np.linalg.norm(Q, axis=1, keepdims=True)
            for j, q in enumerate(qs):
                order = {
                    ids[i]: r + 1 for r, i in enumerate(np.argsort(-(D @ Q[j]), kind="stable"))
                }
                ranks += [
                    order[e.strip()]
                    for e in q["evidence"]
                    for e in e.split(";")
                    if e.strip() in turns
                ]
        lat = []
        for _ in range(20):
            t0 = time.perf_counter()
            list(m.query_embed([qp + "What activities does Melanie partake in?"]))
            lat.append(time.perf_counter() - t0)
        r = np.array(ranks)
        print(
            f"| {name} | {lang} | {len(r)} | {int(np.median(r))} | {np.mean(r <= 30):.0%} | "
            f"{np.mean(r <= 60):.0%} | {np.mean(r <= 120):.0%} | {np.median(lat[5:]) * 1000:.1f} | "
            f"{t_ing / n_docs * 1000:.1f} |",
            flush=True,
        )
    except Exception as exc:
        print(f"| {name} | {lang} | FAILED: {type(exc).__name__}: {str(exc)[:150]} |", flush=True)
    finally:
        m = None
        shutil.rmtree(cache, ignore_errors=True)
