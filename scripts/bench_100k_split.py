"""T-021 probe on a tenant loaded by scripts/bench_100k.py: time per retriever.

    env/bin/python <this> <db_prefix> [repeats, default 3]

Each retriever runs the 8 queries `repeats` times (T-023 runs 13: 104 calls,
enough for a p95). `graph_entities` adds the query's person as `entities`,
as bench_100k.py's recall_entity does. The last column is the result count.

The SQL strings are the queries as measured (kept verbatim, hence E501).
"""

# ruff: noqa: E501

import asyncio
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from archive.config import Settings
from archive.contracts import RecallQuery
from archive.core import Archive
from archive.embed.fake import FakeEmbedder
from archive.graph.casefold import fold
from archive.recall import service as rs
from archive.recall.params import DEFAULT as P

QS = [
    "Ayla İzmir için proje teslim tarihi",
    "Deniz mentioned the flight to Berlin",
    "Ece nerede yaşıyor?",
    "kod incelemesi toplantı notları",
    "Mert gym schedule Ankara",
    "Selin budget review",
    "Burak araba bakımı Bursa",
    "Zeynep kitap önerisi",
]


def pct95(xs):
    return statistics.quantiles(xs, n=100)[94] if len(xs) > 1 else xs[0]


async def main():
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    a = await Archive.connect(
        Settings(db_prefix=sys.argv[1], workers=0), embedder=FakeEmbedder(384)
    )
    t = await a.for_person("bench-person")
    res = {}

    async def tm(name, fn):
        xs = []
        for _ in range(repeats):
            for q in QS:
                s = time.perf_counter()
                out = await fn(q)
                xs.append((time.perf_counter() - s) * 1000)
        res[name] = (
            round(statistics.median(xs), 1),
            round(pct95(xs), 1),
            round(max(xs), 1),
            len(out) if isinstance(out, list) else None,
        )

    n = P.n_per_retriever
    await tm("vector", lambda q: rs.vector_retriever(t, RecallQuery(text=q), n, P))
    await tm("fulltext", lambda q: rs.fulltext_retriever(t, RecallQuery(text=q), n, fold(q), P))
    await tm("graph", lambda q: rs.graph_retriever(t, RecallQuery(text=q), n, fold(q), P))
    await tm(
        "graph_entities",
        lambda q: rs.graph_retriever(
            t, RecallQuery(text=q, entities=[q.split()[0]]), n, fold(q), P
        ),
    )

    # rehydrate runs one recall per kind: the kind filter is applied after the index scans
    for kind in ("semantic", "procedural"):

        def kq(q, kind=kind):
            return RecallQuery(text=q, kinds=[kind])

        await tm(f"vector[{kind}]", lambda q: rs.vector_retriever(t, kq(q), n, P))
        await tm(f"fulltext[{kind}]", lambda q: rs.fulltext_retriever(t, kq(q), n, fold(q), P))
        await tm(f"graph[{kind}]", lambda q: rs.graph_retriever(t, kq(q), n, fold(q), P))
        await tm(f"recall_total[{kind}]", lambda q: t.recall(kq(q)))

    async def link(q):
        async with t.pool.connection() as c:
            return await rs.link_entities(c, RecallQuery(text=q), fold(q), P.entity_link_threshold)

    await tm("link_entities", link)
    await tm("recall_total", lambda q: t.recall(RecallQuery(text=q, k=10)))
    for k, v in res.items():
        print(k, "median/p95/max ms, n:", v)
    await rs.drain_background()
    await a.close()


asyncio.run(main())
