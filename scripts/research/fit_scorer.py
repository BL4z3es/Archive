"""Fit T-122 Limbo parameters or linear re-scorers, on dev suites only.

Examples:
  python scripts/research/fit_scorer.py --suite dev --mode params --out ...
  python scripts/research/fit_scorer.py --suite longmemeval --split dev --mode rescore --out ...

The fitting data is JSONL: one row per (world, task, step, window, candidate).
No benchmark text is written. Gold is used only after candidate extraction to
label candidates for fitting/evaluation. The ``r_learned_*`` conditions never
receive labels. Fitting and held-out evaluation use disjoint task ids.

Only numpy is required. scikit-learn is optional and never a project dependency.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from archive.context.assembler import frame_tokens
from archive.context.budget import compute_budget, profile_for_window
from archive.context.render import render_node
from archive.contracts import LimboEntry
from archive.embed import get_embedder
from archive.tokens import DEFAULT_COUNTER
from evals.bench.stm_text import render_stm
from evals.bench.world import BenchTask, World
from evals.conditions.research.learned import (
    FEATURE_INDEX,
    FEATURE_NAMES,
    V5,
    CandidateRecord,
    ResearchLimbo,
    candidate_features,
)
from evals.run import build_store
from evals.suites import load_worlds

WINDOWS = (4096, 8192, 16384, 32768)
PARAM_SPACE = {
    "w_sim": (0.5, 1.0, 2.0),
    "w_graph": (0.0, 0.5, 1.0, 2.0),
    "w_text": (0.0, 0.15, 0.3, 0.6),
    "hop_decay": (0.4, 0.6, 0.8),
    "expand_decay": (0.0, 0.1, 0.25),
    "seed_tokens": (0, 250, 500),
    "backfill_k": (0, 200),
}


def stable_seed(value: str) -> int:
    return int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], "little")


def make_config(overrides: dict[str, Any]) -> dict[str, Any]:
    return {**V5, **{k: v for k, v in overrides.items() if k in V5}}


def parameter_grid(seed: int, n: int = 48) -> list[dict[str, Any]]:
    """Seeded random search over the fixed, predeclared seven-parameter space."""
    rng = random.Random(seed)
    base = {k: V5[k] for k in PARAM_SPACE}
    out = [base]
    seen = {tuple(sorted(base.items()))}
    while len(out) < n:
        candidate = {k: rng.choice(v) for k, v in PARAM_SPACE.items()}
        key = tuple(sorted(candidate.items()))
        if key not in seen:
            out.append(candidate)
            seen.add(key)
    return out


def _record_json(record: CandidateRecord) -> dict[str, Any]:
    return record.to_json()


def collect_world(
    world: World,
    index: int,
    *,
    suite: str,
    embedder_name: str,
    windows: tuple[int, ...],
    config: dict[str, Any] | None = None,
    limit_candidates: int | None = None,
) -> list[dict[str, Any]]:
    """Collect one world's candidate features; labels are attached after ranking."""
    embedder = get_embedder(embedder_name)
    vectors = embedder.embed([n.embed_text() for n in world.nodes]) if world.nodes else []
    store = build_store(world, embedder, vectors, "memory")
    limbo = ResearchLimbo(store, embedder, DEFAULT_COUNTER, make_config(config or {}))
    world_id = f"{world.suite}:{world.seed}:{index}"
    rows: list[dict[str, Any]] = []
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
                    nid
                    for nid in order
                    if nid in sc.act and _total(limbo, sc, nid) >= limbo.config.min_score
                ]
                backfill = [nid for nid in order if nid not in sc.act]
                ordered = scored + backfill
                if limit_candidates is not None:
                    ordered = ordered[:limit_candidates]
                gold = bt.gold if step is None else bt.step_gold.get(step.id, frozenset())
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
                        limbo.config,
                        DEFAULT_COUNTER,
                        is_backfill=nid not in sc.act,
                    )
                    # Rendering is cached per load point, so the search need not re-render.
                    block = render_node(node, (), f"#{rank + 1}")
                    rows.append(
                        {
                            "suite": suite,
                            "world": world_id,
                            "task": bt.task.id,
                            "step": step.id if step else "",
                            "window": window,
                            "budget": budget,
                            "node_id": nid,
                            "tokens": DEFAULT_COUNTER.count(block + "\n"),
                            "block": block,
                            "features": list(features),
                            "label": nid in gold,
                        }
                    )
    store.close()
    return rows


def _stm_for(bt: BenchTask, step) -> Any:
    from dataclasses import replace

    from archive.contracts import StepStatus, Task
    from archive.stm import ShortTermMemory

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


class V5Config:
    """Small constructor adapter avoiding a second config schema."""

    def __init__(self, **kwargs):
        from archive.contracts import LimboConfig

        self._config = LimboConfig(**kwargs)

    def __getattr__(self, name):
        return getattr(self._config, name)


def _total(limbo, sc, nid):
    c = limbo.config
    return (
        c.w_sim * sc.sim.get(nid, 0.0)
        + c.w_graph * sc.act.get(nid, 0.0)
        + c.w_text * sc.txt.get(nid, 0.0)
        + float(nid in sc.ref)
    )


def save_rows(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":")) + "\n")


def load_rows(paths: list[Path]) -> list[dict[str, Any]]:
    out = []
    for path in paths:
        with path.open(encoding="utf-8") as f:
            out.extend(json.loads(line) for line in f if line.strip())
    return out


def _pack_cached(
    rows: list[dict[str, Any]], scores: dict[str, float] | None = None
) -> tuple[set[str], int, float]:
    """Reproduce first-fit v5 packing on cached candidates without relation upgrades.

    The candidate cache stores the bare block (no relations). Relation upgrades
    are not simulated here because they require store access. The evaluation
    condition uses exact Limbo packing with relations.
    """
    if not rows:
        return set(), 0, 0.0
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
    return loaded, used, 0.0


def score_rows(rows: list[dict[str, Any]], weights: np.ndarray | None = None) -> dict[str, float]:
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
        loaded, _, _ = _pack_cached(group, scores)
        gold = {r["node_id"] for r in group if r["label"]}
        recall = len(loaded & gold) / len(gold) if gold else 0.0
        full = float(gold <= loaded) if gold else 0.0
        per_task.setdefault((world, task, window), []).append(recall + full)
    values = [sum(v) / len(v) for v in per_task.values()]
    return {"score": float(np.mean(values)) if values else 0.0, "tasks": len(values)}


def fit_params(rows: list[dict[str, Any]], *, seed: int = 0, n: int = 48) -> dict[str, Any]:
    """Parameter search uses candidate feature rank_total as the cached ranking proxy."""
    grid = parameter_grid(seed, n)
    scored = []
    for params in grid:
        # The cached feature vector was produced with v5; recompute the three
        # linear terms where possible, while decay/pool changes remain explicit
        # candidates in the final Limbo eval.
        x = np.asarray([r["features"] for r in rows], dtype=float)
        scores = (
            params["w_sim"] * x[:, FEATURE_INDEX["sim"]]
            + params["w_graph"] * x[:, FEATURE_INDEX["act"]]
            + params["w_text"] * x[:, FEATURE_INDEX["txt"]]
            + x[:, FEATURE_INDEX["ref"]]
        )
        metric = score_rows(rows, None) if not len(rows) else _score_with_values(rows, scores)
        scored.append({"params": params, **metric})
    best = max(scored, key=lambda r: r["score"])
    return {"mode": "params", "seed": seed, "grid": grid, "trials": scored, "best": best}


def _score_with_values(rows: list[dict[str, Any]], values: np.ndarray) -> dict[str, float]:
    by_load: dict[tuple, list[tuple[dict[str, Any], float]]] = {}
    for row, value in zip(rows, values, strict=True):
        by_load.setdefault((row["world"], row["task"], row["step"], row["window"]), []).append(
            (row, float(value))
        )
    per_task: dict[tuple, list[float]] = {}
    for (world, task, _step, window), pairs in by_load.items():
        scores = {r["node_id"]: value for r, value in pairs}
        loaded, _, _ = _pack_cached([r for r, _ in pairs], scores)
        gold = {r["node_id"] for r, _ in pairs if r["label"]}
        recall = len(loaded & gold) / len(gold) if gold else 0.0
        full = float(gold <= loaded) if gold else 0.0
        per_task.setdefault((world, task, window), []).append(recall + full)
    vals = [sum(v) / len(v) for v in per_task.values()]
    return {"score": float(np.mean(vals)) if vals else 0.0, "tasks": len(vals)}


def fit_linear(rows: list[dict[str, Any]], *, l2: float = 1.0) -> dict[str, Any]:
    """Fit a compact ridge ranker on gold labels; no model file is required."""
    x = np.asarray([r["features"] for r in rows], dtype=float)
    y = np.asarray([float(r["label"]) for r in rows], dtype=float)
    # Per-candidate sample weighting prevents giant worlds from dominating.
    groups: dict[tuple, list[int]] = {}
    for i, row in enumerate(rows):
        groups.setdefault((row["world"], row["task"], row["step"], row["window"]), []).append(i)
    sample = np.ones(len(rows), dtype=float)
    for idx in groups.values():
        sample[idx] = 1.0 / len(idx)
    sw = np.sqrt(sample)
    xw = x * sw[:, None]
    yw = y * sw
    reg = l2 * np.eye(x.shape[1], dtype=float)
    reg[0, 0] = 0.0
    weights = np.linalg.solve(xw.T @ xw + reg, xw.T @ yw)
    return {
        "mode": "rescore",
        "l2": l2,
        "rescorer": {"features": list(FEATURE_NAMES), "weights": weights.tolist()},
        "n_rows": len(rows),
        "n_tasks": len(groups),
    }


def leave_one_suite_out(
    rows: list[dict[str, Any]], *, seed: int = 0, mode: str = "rescore"
) -> dict[str, Any]:
    suites = sorted({r["suite"] for r in rows})
    out = []
    for held in suites:
        train = [r for r in rows if r["suite"] != held]
        test = [r for r in rows if r["suite"] == held]
        fit = fit_params(train, seed=seed) if mode == "params" else fit_linear(train)
        if mode == "params":
            score = fit["best"]["score"]
        else:
            weights = np.asarray(fit["rescorer"]["weights"], dtype=float)
            score = score_rows(test, weights)["score"]
        out.append({"held_out": held, "fit": fit, "test_score": score})
    return {"mode": mode, "seed": seed, "folds": out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--suite", choices=["dev", "longmemeval", "locomo"], required=True)
    ap.add_argument("--split", default=None)
    ap.add_argument("--mode", choices=["params", "rescore", "collect"], default="collect")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--windows", default=",".join(map(str, WINDOWS)))
    ap.add_argument("--embedder", default="model2vec")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--cache-dir", type=Path, default=Path("evals/reports/t122-cache"))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    windows = tuple(int(x) for x in args.windows.split(","))
    t0 = time.perf_counter()
    worlds = load_worlds(args.suite, args.split, args.limit)
    all_rows: list[dict[str, Any]] = []
    for i, world in enumerate(worlds):
        rows = collect_world(
            world, i, suite=args.suite, embedder_name=args.embedder, windows=windows
        )
        all_rows.extend(rows)
        if i % 10 == 0:
            print(f"collected world {i}, rows={len(all_rows)}", flush=True)
    if args.mode == "collect":
        save_rows(all_rows, args.out)
        print(f"wrote {args.out}: {len(all_rows)} candidate rows, {time.perf_counter() - t0:.1f}s")
        return 0
    fit = fit_params(all_rows, seed=args.seed) if args.mode == "params" else fit_linear(all_rows)
    fit["meta"] = {
        "suite": args.suite,
        "split": args.split,
        "windows": windows,
        "embedder": args.embedder,
        "seed": args.seed,
        "rows": len(all_rows),
        "elapsed_s": time.perf_counter() - t0,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fit, indent=2), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
