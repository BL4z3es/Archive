"""T-021 probe: commit processing (accept to done) on a tenant loaded by scripts/bench_100k.py.

    env/bin/python scripts/bench_100k_commit.py <db_prefix> [--n 30]

Each outcome carries structured learnings about existing and new entities, so
entity resolution, functional supersession and embedding all run. One job is
processed at a time (`drain(limit=1)` right after the accept), so the timing is
the pipeline itself, without the worker's idle poll that the M1 HTTP numbers
include. This writes to the bench tenant.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archive.commit.jobs import drain  # noqa: E402
from archive.config import Settings  # noqa: E402
from archive.contracts import Learning, VerifiedOutcome  # noqa: E402
from archive.core import Archive  # noqa: E402
from archive.embed.fake import FakeEmbedder  # noqa: E402

PEOPLE = ["Ayla", "Deniz", "Ece", "Mert", "Selin", "Burak", "Zeynep", "Can", "Elif", "Emre"]
CITIES = ["İzmir", "Ankara", "İstanbul", "Bursa", "Antalya", "Eskişehir", "Konya", "Berlin"]


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix")
    ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    archive = await Archive.connect(
        Settings(db_prefix=a.prefix, workers=0), embedder=FakeEmbedder(384)
    )
    try:
        t = await archive.for_person("bench-person")
        await drain(t)  # nothing left over from earlier runs
        accept, processed = [], []
        stamp = datetime.now(UTC)
        for i in range(a.n):
            p, c = PEOPLE[i % len(PEOPLE)], CITIES[(i * 3) % len(CITIES)]
            outcome = VerifiedOutcome(
                outcome_id=f"bench-commit-{stamp.timestamp():.0f}-{i}",
                verified_by="user",
                occurred_at=stamp,
                summary=f"{p} confirmed the move to {c} and the new project (#{i}).",
                learnings=[
                    Learning(statement=f"{p} lives in {c}.", subject=p,
                             predicate="lives_in", object=c),
                    Learning(statement=f"{p} knows Kaan{i} from proje {i}.",
                             subject=p, predicate="knows", object=f"Kaan{i}"),
                    Learning(statement=f"{p} prefers tea in the morning (#{i})."),
                ],
            )  # fmt: skip
            s = time.perf_counter()
            acc = await t.commit(outcome)
            accept.append((time.perf_counter() - s) * 1000)
            await drain(t, limit=1)
            processed.append((time.perf_counter() - s) * 1000)
            status = await t.commit_status(acc.job_id)
            assert status.status == "done", status
        for name, xs in (("commit_accept", accept), ("commit_processed", processed)):
            p95 = statistics.quantiles(xs, n=100, method="inclusive")[94]
            print(f"{name}: n={len(xs)} p50={statistics.median(xs):.1f} p95={p95:.1f} "
                  f"max={max(xs):.1f} ms")  # fmt: skip
    finally:
        await archive.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
