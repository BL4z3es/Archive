"""Render0 field/cost audit. Uses no gold, answers, or world metadata."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from archive.context.budget import compute_budget, profile_for_window
from archive.context.render import node_relations, render_node
from archive.embed import get_embedder
from archive.tokens import DEFAULT_COUNTER
from evals.bench.stm_text import render_stm
from evals.conditions import make
from evals.run import blind, build_store
from evals.suites import load_worlds

DATE = re.compile(r"(?:19|20)\d{2}-\d{2}-\d{2}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", required=True)
    ap.add_argument("--split", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    emb = get_embedder("model2vec")
    counter = DEFAULT_COUNTER
    for wi, world in enumerate(load_worlds(a.suite, a.split if a.suite != "dev" else None)):
        vectors = emb.embed([n.embed_text() for n in world.nodes])
        for window in (4096, 8192):
            store = build_store(world, emb, vectors)
            conditions = {name: make(name) for name in ("limbo", "r_packing_render0")}
            for condition in conditions.values():
                condition.setup(world, store, emb, counter)
            for bt0 in world.tasks:
                bt = blind(bt0)
                for step in (None, *bt.steps):
                    budget = compute_budget(
                        profile_for_window(window), counter.count(render_stm(bt, step))
                    ).limbo_tokens
                    results = {
                        name: condition.load(bt, step, "", budget)
                        for name, condition in conditions.items()
                    }
                    # Reconstruct Limbo's actual preferred set: kept candidates
                    # above min_score, excluding backfill, plus task refs.
                    lim = conditions["limbo"]
                    entries = lim.limbo.candidates(lim.stm, budget)
                    prefer = {e.node_id for e in entries if e.score >= lim.config.min_score}
                    rows = []
                    for name, result in results.items():
                        actual_blocks = lim.limbo._blocks if name == "limbo" else None
                        for nid in result.node_ids:
                            node = store.get_node(nid)
                            bare = render_node(node)
                            rels = node_relations(store, nid, 4, prefer)
                            block = render_node(node, rels)
                            if actual_blocks is not None:
                                block = actual_blocks[nid]
                            if name == "r_packing_render0":
                                block = bare
                                rels = []
                            rows.append(
                                {
                                    "condition": name,
                                    "id": nid,
                                    "tokens": counter.count(block + "\n"),
                                    "base_tokens": counter.count(bare + "\n"),
                                    "relations": len(rels),
                                    "relation_tokens": counter.count(block + "\n")
                                    - counter.count(bare + "\n"),
                                    "relation_texts": [";".join(r) for r in rels],
                                    "dates_in_label": len(DATE.findall(node.label)),
                                    "dates_in_text": len(DATE.findall(node.text)),
                                }
                            )
                    record = {
                        "suite": a.suite,
                        "world": wi,
                        "window": window,
                        "task": bt.task.id,
                        "step": step.id if step else "",
                        "budget": budget,
                        "base_nodes": list(results["limbo"].node_ids),
                        "render0_nodes": list(results["r_packing_render0"].node_ids),
                        "rows": rows,
                    }
                    with Path(a.out).open("a", encoding="utf-8") as f:
                        f.write(json.dumps(record) + "\n")
            store.close()
            print(a.suite, wi, window, "done", flush=True)


if __name__ == "__main__":
    main()
