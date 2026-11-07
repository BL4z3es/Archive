"""T-021 probe on a tenant loaded by scripts/bench_100k.py.

    env/bin/python <this> <db_prefix>

The SQL strings are the queries as measured (kept verbatim, hence E501).
"""

# ruff: noqa: E501

import asyncio
import sys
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


async def main():
    a = await Archive.connect(
        Settings(db_prefix=sys.argv[1], workers=0), embedder=FakeEmbedder(384)
    )
    t = await a.for_person("bench-person")
    q = RecallQuery(text="Ayla İzmir için proje teslim tarihi")
    f = fold(q.text)
    where, wp = rs.memory_filter(q)
    async with t.pool.connection() as c:
        rec = await registry.active(c)
        qv = list(map(float, await t.embedder.embed_query(q.text)))

        async def ex(label, query, params):
            cur = await c.execute(sql.SQL("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) ") + query, params)
            print("=====", label)
            print("\n".join(r[0] for r in await cur.fetchall()))

        await ex(
            "vector (as shipped)",
            sql.SQL(
                "SELECT m.id FROM {} e JOIN memories m ON m.id = e.memory_id WHERE {} ORDER BY e.vec <=> %s::vector, m.text_folded, m.valid_from LIMIT %s"
            ).format(sql.Identifier(rec.table_name), where),
            [*wp, qv, 50],
        )
        await ex(
            "vector (distance-only ORDER BY)",
            sql.SQL(
                "SELECT m.id FROM {} e JOIN memories m ON m.id = e.memory_id WHERE {} ORDER BY e.vec <=> %s::vector LIMIT %s"
            ).format(sql.Identifier(rec.table_name), where),
            [*wp, qv, 50],
        )
        terms = rs.query_terms(f)
        await ex(
            "fulltext",
            sql.SQL(
                "SELECT m.id FROM memories m, to_tsquery('simple', %s) tq WHERE {} AND (m.tsv @@ tq OR %s <%% m.text_folded) ORDER BY ts_rank_cd(m.tsv, tq) + 0.5 * word_similarity(%s, m.text_folded) DESC, m.text_folded, m.valid_from, m.id LIMIT %s"
            ).format(where),
            [" | ".join(terms), *wp, f, f, 50],
        )
        seeds = await rs.link_entities(c, q, f, P.entity_link_threshold)
        hops = await traverse.expand(c, seeds, P.graph_depth, None)
        print("===== graph: seeds", len(seeds), "hop entities", len(hops))
        await ex(
            "graph",
            sql.SQL(
                "SELECT m.id, m.entity_ids, m.kind, m.importance, word_similarity(%s, m.text_folded) AS sim, m.text_folded FROM memories m WHERE {} AND m.entity_ids && %s::uuid[]"
            ).format(where),
            [f, *wp, list(hops)],
        )
    await a.close()


asyncio.run(main())
