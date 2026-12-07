"""T-123 guard metric: answer retention under query-focused compression.

For each public-dev question we rebuild the baseline `limbo_v4` packing decision
with the run's own embedder, without gold labels (R8). Gold is used only after
the baseline packing, to score retention; the condition itself never reads it.

Answer retention = share of questions where a *packed* gold node still contains
the answer string (case-insensitive) after compression whenever the uncompressed
node did. A packed node whose text lost the answer counts as a loss; a gold node
that was never packed by the baseline is excluded (it was not in context anyway).

For LongMemEval dev: answer = question's `answer` field; gold = `has_answer`
turns (the adapter's gold node set, including split #pN parts).
For LoCoMo dev: answer = QA `answer` field, but only questions where the answer
string occurs (case-insensitive) in an evidence dialog are scored, per the brief.

Outputs evals/reports/<date>-<sha>-t123-retention-{suite}.md and .csv.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from archive.casefold import fold
from archive.context.assembler import frame_tokens
from archive.context.budget import compute_budget, profile_for_window
from archive.embed import get_embedder
from archive.tokens import DEFAULT_COUNTER
from evals.bench.stm_text import render_stm
from evals.conditions.research.compress import GRID, compress_text, cond_name
from evals.run import blind, build_store
from evals.suites import load_worlds

WINDOWS = (4096, 8192, 16384, 32768)


def sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
    ).stdout.strip()


def gold_and_answer(world):
    """Per task: (answer string, gold node ids). Filter for LoCoMo per brief."""
    out = []
    for bt in world.tasks:
        answer = str(bt.meta.get("answer", "") or "")
        if not answer:
            continue
        gold = bt.gold
        if world.suite == "locomo":
            # Only score when the answer string occurs in the evidence dialog text.
            texts = {n.id: n.text for n in world.nodes if n.id in gold}
            if not any(fold(answer) in fold(t) for t in texts.values()):
                continue
        out.append((bt, answer, gold))
    return out


def run_suite(suite: str, embedder_name: str, windows, limit: int | None = None) -> list[dict]:
    embedder = get_embedder(embedder_name)
    counter = DEFAULT_COUNTER
    rows: list[dict] = []
    for world in load_worlds(suite, "dev", limit=limit):
        vectors = embedder.embed([n.embed_text() for n in world.nodes])
        store = build_store(world, embedder, vectors, "memory")
        from evals.conditions import make

        cond = make("limbo_v4")
        cond.setup(world, store, embedder, counter)
        for window in windows:
            profile = profile_for_window(window)
            for bt, answer, gold in gold_and_answer(world):
                given = blind(bt)
                stm_text = render_stm(bt, None)
                budget = compute_budget(profile, frame_tokens(stm_text, counter)).limbo_tokens
                res = cond.load(given, None, stm_text, budget)
                # gold ids actually packed by the baseline, in rendered form
                packed = [i for i in res.node_ids if i in gold]
                if not packed:
                    continue  # no gold in context: nothing to retain
                nodes = {i: store.get_node(i) for i in packed}
                raw_hit = [i for i in packed if fold(answer) in fold(nodes[i].text or "")]
                if not raw_hit:
                    continue  # uncompressed packed gold did not carry the answer
                q = f"{bt.task.title}\n{bt.task.instruction}".strip()
                for cm, cv, mc in GRID:
                    ok = 0
                    for i in raw_hit:
                        comp = compress_text(
                            nodes[i].text or "",
                            q,
                            embedder,
                            cap_mode=cm,
                            cap_value=cv,
                            min_chars=mc,
                        )
                        if fold(answer) in fold(comp):
                            ok += 1
                    rows.append(
                        {
                            "suite": suite,
                            "world": f"{world.suite}:{world.seed}",
                            "task": bt.task.id,
                            "window": window,
                            "condition": cond_name(cm, cv, mc),
                            "n_eligible": len(raw_hit),
                            "n_retained": ok,
                            "retained": float(ok > 0),
                        }
                    )
        store.close()
    return rows


def summarise(rows: list[dict], suite: str, embedder_name: str) -> str:
    by = defaultdict(list)
    for r in rows:
        by[(r["window"], r["condition"])].append(float(r["retained"]))
    conds = sorted({r["condition"] for r in rows})
    lines = [
        f"# T-123 answer retention guard: {suite} dev",
        "",
        f"Generated by `scripts/research/answer_retention.py` on {date.today()} at `{sha()}`.",
        f"Embedder: {embedder_name}. Questions scored: "
        f"{len({(r['world'], r['task']) for r in rows})} "
        "(only questions where an uncompressed packed gold node carried the answer string).",
        "Cell = share of questions where a packed gold node still contains the answer "
        "string after compression.",
        "",
        "| Window | Condition | Answer retention | n |",
        "|---|---|---|---|",
    ]
    for w in windows_in(rows):
        for c in conds:
            v = by.get((w, c), [])
            if not v:
                continue
            mean = float(np.mean(v))
            lines.append(f"| {w} | {c} | {mean:.3f} | {len(v)} |")
        lines.append("")
    return "\n".join(lines)


def windows_in(rows):
    return sorted({r["window"] for r in rows})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python scripts/research/answer_retention.py")
    ap.add_argument("--suite", required=True, choices=["longmemeval", "locomo"])
    ap.add_argument("--embedder", default="model2vec")
    ap.add_argument("--windows", default=",".join(map(str, WINDOWS)))
    ap.add_argument("--limit", type=int, default=None, help="debug: first N worlds")
    ap.add_argument("--out-dir", default="evals/reports")
    ap.add_argument("--tag", default="t123")
    a = ap.parse_args(argv)
    windows = [int(x) for x in a.windows.split(",")]
    rows = run_suite(a.suite, a.embedder, windows, a.limit)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{date.today()}-{sha()}-{a.suite}-retention-{a.tag}"
    csv_path, md_path = out / f"{stem}.csv", out / f"{stem}.md"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["suite"])
        w.writeheader()
        w.writerows(rows)
    md_path.write_text(summarise(rows, a.suite, a.embedder), encoding="utf-8")
    print(f"wrote {md_path} and {csv_path} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
