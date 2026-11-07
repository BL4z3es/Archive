"""`python -m evals.run --suite seed [--target fake|library] [--out PATH] [--compare PATH]`.

- `fake`: replays into FakeArchive (no database); checks the harness, not Archive.
- `library`: a fresh tenant `eval-<8 hex>` on the cluster the settings point at
  (the dev cluster: fictional data only, R18), commit jobs drained in-process,
  tenant dropped afterwards.
- `--compare BASELINE.md`: prints PASS or FAIL for the R11 gate; exit 1 on FAIL.
- Exit 2 when the library target cannot run yet (a facade method not built).
- `--repeat N`: N replays; exit 3 if a quality metric differs between them (the
  R11 gate is only meaningful if the same code gives the same numbers); p50
  and p95 are reported as the median over the replays. Build baselines with it.
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
import statistics
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from evals import gate, report
from evals.harness import SuiteResult, run_suite

ROOT = Path(__file__).resolve().parent
DATASETS = ROOT / "datasets"
REPORTS = ROOT / "reports"


def git_sha() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, check=True, cwd=ROOT).stdout.strip()  # fmt: skip
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "archive", "evals"],
                               capture_output=True, text=True, cwd=ROOT.parent).stdout  # fmt: skip
        dirty = "\n".join(ln for ln in dirty.splitlines() if "evals/reports/" not in ln).strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


async def run_fake(suite: Path, meta: dict) -> SuiteResult:
    from evals.fake import FakeArchive

    fake = FakeArchive()
    meta |= {"embedder_id": fake.embedder_id, "extractor": fake.extractor_id}
    return await run_suite(fake, suite, meta=meta)


async def run_library(suite: Path, meta: dict) -> SuiteResult:
    from archive import Archive
    from archive.commit.jobs import drain
    from archive.config import get_settings

    settings = get_settings()
    archive = await Archive.connect(settings)
    pid = f"eval-{secrets.token_hex(4)}"
    try:
        brain = await archive.for_person(pid)
        extractor = getattr(brain.extractor, "model_id", None)
        meta |= {
            "embedder_id": getattr(brain.embedder, "embedder_id", None),
            "extractor": f"structured (fallback {extractor})",
            "db_prefix": settings.db_prefix,
        }
        return await run_suite(brain, suite, drain=drain, meta=meta)
    finally:
        await archive.router.drop(pid)
        await archive.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run an Archive eval suite.")
    p.add_argument("--suite", default="seed")
    p.add_argument("--target", choices=["fake", "library"], default="library")
    p.add_argument("--out", type=Path)
    p.add_argument("--compare", type=Path, help="baseline report; prints the gate verdict")
    p.add_argument("--repeat", type=int, default=1,
                   help="run N times; exit 3 if quality metrics differ")  # fmt: skip
    args = p.parse_args(argv)
    suite = DATASETS / args.suite
    if not (suite / "timeline.jsonl").exists():
        print(f"no suite at {suite}", file=sys.stderr)
        return 2
    sha = git_sha()
    meta = {"git_sha": sha, "target": args.target, "date": datetime.now(UTC).isoformat()}
    runner = run_fake if args.target == "fake" else run_library
    try:
        runs = [asyncio.run(runner(suite, dict(meta))) for _ in range(max(args.repeat, 1))]
    except NotImplementedError as exc:
        print(f"target {args.target} cannot run yet: {exc} is not built", file=sys.stderr)
        return 2
    res = runs[0]
    if len(runs) > 1:  # latency is noisy run to run: report the median over the replays
        for key in ("p50_ms", "p95_ms"):
            res.metrics[key] = statistics.median(r.metrics[key] for r in runs)
        res.meta["latency"] = f"median of {len(runs)} replays"
    quality = ("recall@5", "recall@10", "mrr", "stale_rate", "isolation_violations")
    drift = [(k, [r.metrics[k] for r in runs]) for k in quality
             if len({round(r.metrics[k], 9) for r in runs}) > 1]  # fmt: skip
    failures = None
    if args.compare is not None:
        failures = gate.failures(res.metrics, gate.read_metrics(args.compare))
    out = args.out or REPORTS / f"{datetime.now(UTC):%Y-%m-%d}-{sha}-{args.suite}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.render(res, failures), encoding="utf-8")
    m = res.metrics
    print(f"wrote {out}")
    print(" ".join(f"{k}={m[k]:.3f}" for k in ("recall@5", "recall@10", "mrr", "stale_rate",
                                                  "isolation_violations", "p95_ms")))  # fmt: skip
    if res.replay_errors:
        print(f"{len(res.replay_errors)} replay errors (see report)", file=sys.stderr)
    if drift:
        print("NONDETERMINISTIC: " + "; ".join(f"{k} {v}" for k, v in drift), file=sys.stderr)
        return 3
    if failures is not None:
        print("GATE PASS" if not failures else "GATE FAIL\n" + "\n".join(failures))
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
