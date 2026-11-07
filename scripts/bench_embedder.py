"""Benchmark embedding candidates (T-008): load time, size on disk, query latency, seed eval.

    env/bin/python scripts/bench_embedder.py                       latency + size, all candidates
    env/bin/python scripts/bench_embedder.py --eval                also the seed eval (dev cluster)
    py scripts/bench_embedder.py                                   Windows ARM64 (Unal's laptop)

Prints one markdown table row per candidate. Query texts are the seed suite's
questions (Turkish and English). Latency is measured on this machine's CPU,
one query at a time, after a warm-up. Models are cached in HF_HOME (default
data/models).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CANDIDATES = [
    "fastembed:intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3:384",
    "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    "@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384",
]


def model_size_mb(spec: str) -> float:
    """Size of this model's pinned snapshot (symlinks resolved), 0 for non-fastembed specs."""
    if not spec.startswith("fastembed:") or "@" not in spec:
        return 0.0
    revision = spec.rsplit("@", 1)[1].rsplit(":", 1)[0]
    root = Path(os.environ["HF_HOME"]) / "fastembed"
    total = 0
    for snap in root.glob(f"models--*/snapshots/{revision}"):
        total += sum(f.resolve().stat().st_size for f in snap.rglob("*") if f.is_file())
    return total / 1e6


async def latency(spec: str, texts: list[str]) -> dict[str, float]:
    from archive.embed import from_spec

    t0 = time.perf_counter()
    emb = from_spec(spec)
    await emb.embed_query("warm up")  # loads (and on first use downloads) the model
    load_s = time.perf_counter() - t0
    for t in texts[:5]:
        await emb.embed_query(t)
    times = []
    for t in texts:
        start = time.perf_counter()
        await emb.embed_query(t)
        times.append((time.perf_counter() - start) * 1000)
    return {
        "load_s": load_s,
        "p50_ms": statistics.median(times),
        "p95_ms": statistics.quantiles(times, n=100)[94],
        "n": len(times),
    }


def run_eval(spec: str) -> dict[str, float] | None:
    env = {**os.environ, "ARCHIVE_EMBEDDER": spec}
    out = ROOT / "data" / f"bench-{abs(hash(spec)) % 10**8}.md"
    proc = subprocess.run(
        [sys.executable, "-m", "evals.run", "--suite", "seed", "--target", "library",
         "--out", str(out)],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )  # fmt: skip
    if proc.returncode != 0:
        print(proc.stderr[-2000:], file=sys.stderr)
        return None
    text = out.read_text(encoding="utf-8")
    data = json.loads(text.split("```json\n")[1].split("\n```")[0])
    m = data["metrics"] | {
        f"cross_lingual_{k}": v for k, v in data["by_category"]["cross_lingual"].items()
    }
    return m


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--eval", action="store_true", help="also run the seed eval per candidate")
    p.add_argument("specs", nargs="*", default=CANDIDATES)
    args = p.parse_args()
    os.environ.setdefault("HF_HOME", str(ROOT / "data" / "models"))
    questions = [
        json.loads(line)["query"]["text"]
        for line in (ROOT / "evals/datasets/seed/questions.jsonl").read_text("utf-8").splitlines()
    ]
    print(f"machine: {platform.system()} {platform.machine()}, python {platform.python_version()}")
    print("| spec | load s | query p50 ms | query p95 ms | cache MB "
          "| recall@10 | xl recall@10 | mrr |")  # fmt: skip
    print("|---|---|---|---|---|---|---|---|")
    for spec in args.specs:
        lat = asyncio.run(latency(spec, questions))
        size = model_size_mb(spec)
        ev = run_eval(spec) if args.eval else None
        cells = [f"{lat['load_s']:.1f}", f"{lat['p50_ms']:.1f}", f"{lat['p95_ms']:.1f}",
                 f"{size:.0f}"]  # fmt: skip
        if ev:
            cells += [f"{ev['recall@10']:.3f}", f"{ev['cross_lingual_recall@10']:.3f}",
                      f"{ev['mrr']:.3f}"]  # fmt: skip
        else:
            cells += ["", "", ""]
        print(f"| {spec} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
