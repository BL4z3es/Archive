"""T-122 fitting: cached per-candidate features, streamed per load point to disk.

Usage:
  python scripts/research/fit_scorer.py collect --suite dev --out cache.jsonl
  python scripts/research/fit_scorer.py fit --cache cache.jsonl --mode params --out fit.json
  python scripts/research/fit_scorer.py fit --cache cache.jsonl --mode rescore --out fit.json
  python scripts/research/fit_scorer.py loso --cache all.jsonl --mode rescore --out loso.json

The cache JSONL has one row per (world, task, step, window, candidate).
No benchmark text is written; gold labels are attached only for fitting.

Design notes (honest about the cache):
- Candidate features (sim/act/txt/ref/hops/reasons/kind/size/ranks/backfill) are
  collected once with the frozen v5 config and reused for all fits.
- The parameter search optimises the three score weights (w_sim/w_graph/w_text)
  on the cached pool. hop_decay / expand_decay / seed_tokens / backfill_k change
  the pool itself, so they CANNOT be fitted from one cached pool; those are
  swept with real Limbo eval runs (see T-122 report), not from this cache.
- The re-scorer (ridge, standardised features) is fitted from the same cache
  and ranks scored + backfill candidates together.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from archive.context.assembler import frame_tokens
from archive.context.budget import compute_budget, profile_for_window
from archive.context.render import render_node
from archive.contracts import LimboConfig, LimboEntry, StepStatus, Task
from archive.embed import get_embedder
from archive.stm import ShortTermMemory
from archive.tokens import DEFAULT_COUNTER
from evals.bench.stm_text import render_stm
from evals.bench.world import BenchTask, World
from evals.conditions.research.learned import (
    FEATURE_INDEX,
    FEATURE_NAMES,
    V5,
    BackfillFeatures,
    ResearchLimbo,
    all_rank_features,
    candidate_features,
)
from evals.run import build_store
from evals.suites import load_worlds

WINDOWS = (4096, 8192, 16384, 32768)
# Only the three linear score weights are fitted from the cached pool.
# Pool-shape knobs (hop_decay, expand_decay, seed_tokens, backfill_k) need real runs.
PARAM_SPACE = {
    "w_sim": (0.5, 1.0, 2.0),
    "w_graph": (0.0, 0.5, 1.0, 2.0),
    "w_text": (0.0, 0.15, 0.3, 0.6),
}


def _total(cfg: LimboConfig, sc, nid: str) -> float:
    return (
        cfg.w_sim * sc.sim.get(nid, 0.0)
        + cfg.w_graph * sc.act.get(nid, 0.0)
        + cfg.w_text * sc.txt.get(nid, 0.0)
        + float(nid in sc.ref)
    )


def _stm_for(bt: BenchTask, step) -> ShortTermMemory:
    stm = ShortTermMemory()
    stm.start(
        Task(bt.task.id, bt.task.title, bt.task.instruction, bt.task.refs),
        [replace(s) for s in bt.steps],
    )
    if step is not None:
        for s in bt.steps:
            if s.id == step.id:
                break
            stm.set_status(s.id, StepStatus.DONE)
        stm.focus(step.id)
    return stm


def world_load_rows(
    world: World,
    index: int,
    *,
    suite: str,
    embedder,
    windows: tuple[int, ...],
    config: dict[str, Any] | None = None,
    max_candidates: int = 400,
):
    """Yield (load_key, row_dict) per candidate, streaming per load point."""
    vectors = embedder.embed([n.embed_text() for n in world.nodes]) if world.nodes else []
    store = build_store(world, embedder, vectors, "memory")
    cfg = LimboConfig(**{**V5, **(config or {})})
    limbo = ResearchLimbo(store, embedder, DEFAULT_COUNTER, cfg)
    world_id = f"{world.suite}:{world.seed}:{index}"
    for window in windows:
        profile = profile_for_window(window)
        for bt in world.tasks:
            for step in (None, *bt.steps):
                stm_text = render_stm(bt, step)
                budget = compute_budget(
                    profile, frame_tokens(stm_text, DEFAULT_COUNTER)
                ).limbo_tokens
                stm = _stm_for(bt, step)
                sc, order, nodes = limbo.feature_pool(stm, budget)
                scored = [
                    nid for nid in order if nid in sc.act and _total(cfg, sc, nid) >= cfg.min_score
                ]
                backfill = [nid for nid in order if nid not in sc.act]
                ordered = (scored + backfill)[:max_candidates]
                gold = bt.gold if step is None else bt.step_gold.get(step.id, frozenset())
                ranks = all_rank_features(sc, cfg)
                queries = limbo._queries(stm)
                qv = embedder.embed([q[1] for q in queries])
                bf = BackfillFeatures(store, queries, qv, cfg.backfill_k or 200)
                load_key = (world_id, bt.task.id, step.id if step else "", window)
                for rank, nid in enumerate(ordered):
                    node = nodes.get(nid)
                    if node is None:
                        continue
                    entry = LimboEntry(
                        nid, 0.0, 0, tuple(sc.reasons.get(nid, ())), sc.hops.get(nid, 0)
                    )
                    features = candidate_features(
                        entry,
                        sc,
                        node,
                        cfg,
                        DEFAULT_COUNTER,
                        is_backfill=nid not in sc.act,
                        rank_maps=ranks,
                        bf=bf,
                    )
                    block = render_node(node, (), f"#{rank + 1}")
                    row = {
                        "suite": suite,
                        "world": world_id,
                        "task": bt.task.id,
                        "step": step.id if step else "",
                        "window": window,
                        "budget": budget,
                        "node_id": nid,
                        "tokens": DEFAULT_COUNTER.count(block + "\n"),
                        "features": list(features),
                        "label": nid in gold,
                    }
                    yield load_key, row
    store.close()


def collect_stream(suite, split, embedder_name, windows, out, limit, max_candidates) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    embedder = get_embedder(embedder_name)
    n_rows = 0
    with out.open("w", encoding="utf-8") as f:
        for i, world in enumerate(load_worlds(suite, split, limit)):
            w0 = time.perf_counter()
            before = n_rows
            for _key, row in world_load_rows(
                world,
                i,
                suite=suite,
                embedder=embedder,
                windows=windows,
                max_candidates=max_candidates,
            ):
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
                n_rows += 1
            if i % 10 == 0:
                print(
                    f"world {i}: +{n_rows - before} rows, total={n_rows}, "
                    f"world={time.perf_counter() - w0:.1f}s, tot={time.perf_counter() - t0:.0f}s",
                    flush=True,
                )
    print(f"wrote {out}: {n_rows} rows, {time.perf_counter() - t0:.0f}s")


def load_rows(paths: list[Path]) -> list[dict[str, Any]]:
    out = []
    for path in paths:
        with path.open(encoding="utf-8") as f:
            out.extend(json.loads(line) for line in f if line.strip())
    return out


def _pack_cached(rows, scores: dict[str, float] | None = None) -> tuple[set[str], int]:
    if not rows:
        return set(), 0
    budget = int(rows[0]["budget"])
    order = sorted(
        rows,
        key=lambda r: (
            -(scores or {}).get(r["node_id"], r["features"][FEATURE_INDEX["rank_total"]]),
            r["node_id"],
        ),
    )
    used = 0
    loaded: set[str] = set()
    for row in order:
        tokens = int(row["tokens"])
        if used + tokens <= budget:
            used += tokens
            loaded.add(row["node_id"])
    return loaded, used


def score_rows(rows, weights: np.ndarray | None = None) -> dict[str, float]:
    by_load: dict[tuple, list[dict[str, Any]]] = {}
    for row in rows:
        by_load.setdefault((row["world"], row["task"], row["step"], row["window"]), []).append(row)
    per_task: dict[tuple, list[float]] = {}
    for (world, task, _step, window), group in by_load.items():
        scores = None
        if weights is not None:
            scores = {
                r["node_id"]: float(np.asarray(r["features"], dtype=float) @ weights) for r in group
            }
        loaded, _ = _pack_cached(group, scores)
        gold = {r["node_id"] for r in group if r["label"]}
        recall = len(loaded & gold) / len(gold) if gold else 0.0
        full = float(gold <= loaded) if gold else 0.0
        per_task.setdefault((world, task, window), []).append(recall + full)
    values = [sum(v) / len(v) for v in per_task.values()]
    return {"score": float(np.mean(values)) if values else 0.0, "tasks": len(values)}


def _score_with_values(rows, values: np.ndarray) -> dict[str, float]:
    by_load: dict[tuple, list[tuple[dict[str, Any], float]]] = {}
    for row, value in zip(rows, values, strict=True):
        by_load.setdefault((row["world"], row["task"], row["step"], row["window"]), []).append(
            (row, float(value))
        )
    per_task: dict[tuple, list[float]] = {}
    for (world, task, _step, window), pairs in by_load.items():
        scores = {r["node_id"]: value for r, value in pairs}
        loaded, _ = _pack_cached([r for r, _ in pairs], scores)
        gold = {r["node_id"] for r, _ in pairs if r["label"]}
        recall = len(loaded & gold) / len(gold) if gold else 0.0
        full = float(gold <= loaded) if gold else 0.0
        per_task.setdefault((world, task, window), []).append(recall + full)
    vals = [sum(v) / len(v) for v in per_task.values()]
    return {"score": float(np.mean(vals)) if vals else 0.0, "tasks": len(vals)}


def parameter_grid(seed: int, n: int = 48) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    defaults = LimboConfig()  # v5 keeps LimboConfig's score weights (1.0 / 1.0 / 0.3)
    base = {k: V5.get(k, getattr(defaults, k)) for k in PARAM_SPACE}
    out = [base]
    seen = {tuple(sorted(base.items()))}
    while len(out) < n:
        candidate = {k: rng.choice(v) for k, v in PARAM_SPACE.items()}
        key = tuple(sorted(candidate.items()))
        if key not in seen:
            out.append(candidate)
            seen.add(key)
    return out


def params_scores(rows, params) -> np.ndarray:
    x = np.asarray([r["features"] for r in rows], dtype=float)
    return (
        params["w_sim"] * x[:, FEATURE_INDEX["sim"]]
        + params["w_graph"] * x[:, FEATURE_INDEX["act"]]
        + params["w_text"] * x[:, FEATURE_INDEX["txt"]]
        + x[:, FEATURE_INDEX["ref"]]
    )


def fit_params(rows, *, seed: int = 0, n: int = 48) -> dict[str, Any]:
    grid = parameter_grid(seed, n)
    x = np.asarray([r["features"] for r in rows], dtype=float)
    scored = []
    for params in grid:
        scores = (
            params["w_sim"] * x[:, FEATURE_INDEX["sim"]]
            + params["w_graph"] * x[:, FEATURE_INDEX["act"]]
            + params["w_text"] * x[:, FEATURE_INDEX["txt"]]
            + x[:, FEATURE_INDEX["ref"]]
        )
        metric = _score_with_values(rows, scores)
        scored.append({"params": params, **metric})
    best = max(scored, key=lambda r: r["score"])
    return {"mode": "params", "seed": seed, "grid": grid, "trials": scored, "best": best}


def fit_linear(rows, *, l2: float = 1.0) -> dict[str, Any]:
    """Ridge ranker on standardised features; compact weights, no model file."""
    x = np.asarray([r["features"] for r in rows], dtype=float)
    y = np.asarray([float(r["label"]) for r in rows], dtype=float)
    groups: dict[tuple, list[int]] = {}
    for i, row in enumerate(rows):
        groups.setdefault((row["world"], row["task"], row["step"], row["window"]), []).append(i)
    sample = np.ones(len(rows), dtype=float)
    for idx in groups.values():
        sample[idx] = 1.0 / len(idx)
    center = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-9] = 1.0
    xz = (x - center) / scale
    sw = np.sqrt(sample)
    xw = xz * sw[:, None]
    yw = y * sw
    # no intercept: a ranker only orders candidates within a load point, and an
    # unregularised column 0 makes the system singular when that feature is constant
    reg = l2 * np.eye(x.shape[1], dtype=float)
    weights = np.linalg.solve(xw.T @ xw + reg, xw.T @ yw)
    return {
        "mode": "rescore",
        "l2": l2,
        "rescorer": {
            "features": list(FEATURE_NAMES),
            "weights": weights.tolist(),
            "center": center.tolist(),
            "scale": scale.tolist(),
        },
        "n_rows": len(rows),
        "n_tasks": len(groups),
    }


def leave_one_suite_out(rows, *, seed: int = 0, mode: str = "rescore") -> dict[str, Any]:
    suites = sorted({r["suite"] for r in rows})
    out = []
    for held in suites:
        train = [r for r in rows if r["suite"] != held]
        test = [r for r in rows if r["suite"] == held]
        fit = fit_params(train, seed=seed) if mode == "params" else fit_linear(train)
        if mode == "params":  # score the held-out part, not the training fit
            score = _score_with_values(test, params_scores(test, fit["best"]["params"]))["score"]
            base = fit["grid"][0]
            fit = {
                "best_params": fit["best"]["params"],
                "train_score": fit["best"]["score"],
                "test_score_v5_weights": _score_with_values(test, params_scores(test, base))[
                    "score"
                ],
            }
        else:
            weights = np.asarray(fit["rescorer"]["weights"], dtype=float)
            score = score_rows(test, weights)["score"]
        out.append({"held_out": held, "fit": fit, "test_score": score})
    return {"mode": mode, "seed": seed, "folds": out}


def kfold(rows, *, k: int = 5, seed: int = 0, mode: str = "rescore") -> dict[str, Any]:
    questions = sorted({(r["world"], r["task"]) for r in rows})
    rng = random.Random(seed)
    rng.shuffle(questions)
    folds = [questions[i::k] for i in range(k)]
    out = []
    for i, test_qs in enumerate(folds):
        test_set = set(test_qs)
        train = [r for r in rows if (r["world"], r["task"]) not in test_set]
        test = [r for r in rows if (r["world"], r["task"]) in test_set]
        fit = fit_params(train, seed=seed) if mode == "params" else fit_linear(train)
        if mode == "params":  # score the held-out part, not the training fit
            score = _score_with_values(test, params_scores(test, fit["best"]["params"]))["score"]
            base = fit["grid"][0]
            fit = {
                "best_params": fit["best"]["params"],
                "train_score": fit["best"]["score"],
                "test_score_v5_weights": _score_with_values(test, params_scores(test, base))[
                    "score"
                ],
            }
        else:
            weights = np.asarray(fit["rescorer"]["weights"], dtype=float)
            score = score_rows(test, weights)["score"]
        out.append({"fold": i, "fit": fit, "test_score": score})
    return {"mode": mode, "seed": seed, "folds": out}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--suite", required=True)
    c.add_argument("--split", default=None)
    c.add_argument("--embedder", default="model2vec")
    c.add_argument("--windows", default=",".join(map(str, WINDOWS)))
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--limit", type=int, default=None)
    c.add_argument("--max-candidates", type=int, default=400)
    f = sub.add_parser("fit")
    f.add_argument("--cache", nargs="+", type=Path, required=True)
    f.add_argument("--mode", choices=["params", "rescore"], required=True)
    f.add_argument("--seed", type=int, default=0)
    f.add_argument("--out", type=Path, required=True)
    loso = sub.add_parser("loso")
    loso.add_argument("--cache", nargs="+", type=Path, required=True)
    loso.add_argument("--mode", choices=["params", "rescore"], required=True)
    loso.add_argument("--seed", type=int, default=0)
    loso.add_argument("--out", type=Path, required=True)
    k = sub.add_parser("kfold")
    k.add_argument("--cache", nargs="+", type=Path, required=True)
    k.add_argument("--mode", choices=["params", "rescore"], required=True)
    k.add_argument("--seed", type=int, default=0)
    k.add_argument("--k", type=int, default=5)
    k.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "collect":
        windows = tuple(int(x) for x in args.windows.split(","))
        collect_stream(
            args.suite,
            args.split,
            args.embedder,
            windows,
            args.out,
            args.limit,
            args.max_candidates,
        )
        return 0
    rows = load_rows(args.cache)
    print(f"loaded {len(rows)} rows", flush=True)
    if args.cmd == "fit":
        result = fit_params(rows, seed=args.seed) if args.mode == "params" else fit_linear(rows)
    elif args.cmd == "loso":
        result = leave_one_suite_out(rows, seed=args.seed, mode=args.mode)
    else:
        result = kfold(rows, k=args.k, seed=args.seed, mode=args.mode)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
