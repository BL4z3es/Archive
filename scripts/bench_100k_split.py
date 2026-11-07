"""T-021 probe on a tenant loaded by scripts/bench_100k.py.

    env/bin/python <this> <db_prefix>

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


async def main():
    a = await Archive.connect(
        Settings(db_prefix=sys.argv[1], workers=0), embedder=FakeEmbedder(384)
    )
    t = await a.for_person("bench-person")
    res = {}

    async def tm(name, fn):
        xs = []
        for _ in range(3):
            for q in QS:
                s = time.perf_counter()
                out = await fn(q)
                xs.append((time.perf_counter() - s) * 1000)
        res[name] = (
            round(statistics.median(xs), 1),
            round(max(xs), 1),
            len(out) if isinstance(out, list) else None,
        )

    n = P.n_per_retriever
    await tm("vector", lambda q: rs.vector_retriever(t, RecallQuery(text=q), n, P))
    await tm("fulltext", lambda q: rs.fulltext_retriever(t, RecallQuery(text=q), n, fold(q)))
    await tm("graph", lambda q: rs.graph_retriever(t, RecallQuery(text=q), n, fold(q), P))

    async def link(q):
        async with t.pool.connection() as c:
            return await rs.link_entities(c, RecallQuery(text=q), fold(q), P.entity_link_threshold)

    await tm("link_entities", link)
    await tm("recall_total", lambda q: t.recall(RecallQuery(text=q, k=10)))
    for k, v in res.items():
        print(k, "median/max ms, n:", v)
    await rs.drain_background()
    await a.close()


asyncio.run(main())
