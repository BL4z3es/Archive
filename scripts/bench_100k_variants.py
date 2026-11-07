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
from psycopg import sql

from archive.config import Settings
from archive.contracts import RecallQuery
from archive.core import Archive
from archive.embed import registry
from archive.embed.fake import FakeEmbedder
from archive.graph import traverse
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
    async with t.pool.connection() as c:
        rec = await registry.active(c)

        async def tm(label, build):
            xs = []
            for q in QS * 2:
                query, params = await build(q)
                s = time.perf_counter()
                cur = await c.execute(query, params)
                rows = await cur.fetchall()
                xs.append((time.perf_counter() - s) * 1000)
            print(
                f"{label:55s} median {statistics.median(xs):7.1f}  max {max(xs):7.1f} ms  rows {len(rows)}"
            )

        def W(q):
            return rs.memory_filter(RecallQuery(text=q))

        async def vec_ship(q):
            w, wp = W(q)
            v = list(map(float, await t.embedder.embed_query(q)))
            return sql.SQL(
                "SELECT m.id FROM {} e JOIN memories m ON m.id=e.memory_id WHERE {} ORDER BY e.vec <=> %s::vector, m.text_folded, m.valid_from LIMIT 50"
            ).format(sql.Identifier(rec.table_name), w), [*wp, v]

        async def vec_sub(q):
            w, wp = W(q)
            v = list(map(float, await t.embedder.embed_query(q)))
            return sql.SQL(
                "SELECT id FROM (SELECT m.id, e.vec <=> %s::vector AS d, m.text_folded, m.valid_from FROM {} e JOIN memories m ON m.id=e.memory_id WHERE {} ORDER BY e.vec <=> %s::vector LIMIT 50) s ORDER BY d, text_folded, valid_from"
            ).format(sql.Identifier(rec.table_name), w), [v, *wp, v]

        await tm("vector: as shipped", vec_ship)
        await tm("vector: HNSW subquery, ties sorted outside", vec_sub)

        async def ft_ship(q):
            f = fold(q)
            w, wp = W(q)
            return sql.SQL(
                "SELECT m.id FROM memories m, to_tsquery('simple', %s) tq WHERE {} AND (m.tsv @@ tq OR %s <%% m.text_folded) ORDER BY ts_rank_cd(m.tsv, tq) + 0.5 * word_similarity(%s, m.text_folded) DESC, m.text_folded, m.valid_from, m.id LIMIT 50"
            ).format(w), [" | ".join(rs.query_terms(f)), *wp, f, f]

        async def ft_union(q):
            f = fold(q)
            w, wp = W(q)
            # two index-backed candidate sets of 200, ranked together
            return sql.SQL(
                "WITH tq AS (SELECT to_tsquery('simple', %s) q), c AS ("
                "(SELECT m.id FROM memories m, tq WHERE {} AND m.tsv @@ tq.q ORDER BY ts_rank_cd(m.tsv, tq.q) DESC LIMIT 200) UNION "
                "(SELECT m.id FROM memories m WHERE {} AND %s <%% m.text_folded LIMIT 200)) "
                "SELECT m.id FROM memories m JOIN c USING (id), tq ORDER BY ts_rank_cd(m.tsv, tq.q) + 0.5 * word_similarity(%s, m.text_folded) DESC, m.text_folded, m.valid_from, m.id LIMIT 50"
            ).format(w, w), [" | ".join(rs.query_terms(f)), *wp, *wp, f, f]

        await tm("fulltext: as shipped", ft_ship)
        await tm("fulltext: UNION of two capped candidate sets", ft_union)

        async def g_ship(q):
            f = fold(q)
            w, wp = W(q)
            rq = RecallQuery(text=q)
            seeds = await rs.link_entities(c, rq, f, P.entity_link_threshold)
            hops = await traverse.expand(c, seeds, 2, None)
            return sql.SQL(
                "SELECT m.id, m.entity_ids, m.kind, m.importance, word_similarity(%s, m.text_folded) AS sim, m.text_folded FROM memories m WHERE {} AND m.entity_ids && %s::uuid[]"
            ).format(w), [f, *wp, list(hops) or [rs.UUID(int=0)]]

        async def g_d1(q):
            f = fold(q)
            w, wp = W(q)
            rq = RecallQuery(text=q)
            seeds = await rs.link_entities(c, rq, f, P.entity_link_threshold)
            hops = await traverse.expand(c, seeds, 1, None)
            return sql.SQL(
                "SELECT m.id FROM memories m WHERE {} AND m.entity_ids && %s::uuid[] ORDER BY word_similarity(%s, m.text_folded) DESC, m.text_folded LIMIT 50"
            ).format(w), [*wp, list(hops) or [rs.UUID(int=0)], f]

        await tm("graph: as shipped (depth 2, all rows to Python)", g_ship)
        await tm("graph: depth 1, ranked + LIMIT in SQL", g_d1)
    await a.close()


asyncio.run(main())
