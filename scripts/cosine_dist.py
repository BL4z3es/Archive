"""T-120: cosine distribution of query-to-node similarity over Limbo candidates.

Tests the manager's hypothesis: Limbo's weights were tuned to model2vec's cosine
scale; e5's compressed cosine range (high mean, small spread) may make
w_sim*sim vs w_graph*act behave differently.

For 2 LoCoMo dev questions (one cat1 multi-evidence, one cat4 single) and each
embedder: embed all nodes of the conversation, take the Limbo query
(task title + instruction), compute cosine to every node, then report mean/std
over (a) all nodes, (b) the top-20 candidates Limbo would seed from, and the
gap between the best node and the median.

Usage: env/bin/python -I scripts/cosine_dist.py <embedder-name> ...
"""

from __future__ import annotations

import json
import sys

sys.path.insert(0, ".")

import numpy as np

from archive.embed import get_embedder
from evals.bench.world import World
from evals.suites import load_worlds

# Two LoCoMo dev questions: the first multi-evidence (cat 1) and a single-hop
# (cat 4) question of conv-26.
PICK = {"cat1": 1, "cat4": 4}


def pick_tasks(worlds: list[World]) -> dict[str, object]:
    out = {}
    for w in worlds:
        for bt in w.tasks:
            tags = set().union(*bt.gold_tags.values()) if bt.gold_tags else set()
            for tag, cat in PICK.items():
                if out.get(tag) is None and f"cat{cat}" in tags:
                    out[tag] = bt
    return out


def main(names: list[str]) -> None:
    worlds = list(load_worlds("locomo", "dev", 1, None))
    w = worlds[0]
    picked = pick_tasks(worlds)
    rows = []
    for name in names:
        emb = get_embedder(name)
        texts = [n.embed_text() for n in w.nodes]
        vecs = emb.embed(texts)
        qtexts = {}
        for tag, bt in picked.items():
            task = bt.task
            qtexts[tag] = f"{task.title}\n{task.instruction}".strip()
        if hasattr(emb, "embed_query"):
            qvecs = emb.embed_query(list(qtexts.values()))
        else:
            qvecs = emb.embed(list(qtexts.values()))
        for (tag, _qtext), qv in zip(qtexts.items(), qvecs, strict=True):
            sims = vecs @ qv
            order = np.argsort(-sims, kind="stable")
            top20 = sims[order[:20]]
            gold = [sims[i] for i, n in enumerate(w.nodes) if n.id in picked[tag].gold]
            gold_ranks = [
                int(np.where(order == i)[0][0]) + 1
                for i in range(len(w.nodes))
                if w.nodes[i].id in picked[tag].gold
            ]
            rows.append(
                {
                    "embedder": name,
                    "tag": tag,
                    "all_mean": float(sims.mean()),
                    "all_std": float(sims.std()),
                    "top20_mean": float(top20.mean()),
                    "top20_std": float(top20.std()),
                    "top1": float(sims[order[0]]),
                    "median_all": float(np.median(sims)),
                    "top1_minus_median": float(sims[order[0]] - np.median(sims)),
                    "gold_mean": float(np.mean(gold)),
                    "gold_min": float(np.min(gold)),
                    "gold_rank_median": float(np.median(gold_ranks)),
                }
            )
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:] or ["model2vec"])
