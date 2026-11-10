"""Hybrid recall (ARCHITECTURE §5, ADR-0007): vector + full-text + graph, RRF, ranking.

    score(m) = RRF(m) x (1 + w_imp * importance) x decay(age, half_life[kind])
               x confidence x feedback_mult

- The three retrievers run concurrently, each on its own connection.
- Full-text and trigram matching use folded text only (R15).
- Validity: current only by default; `as_of` applies the as-of rule;
  `include_superseded` drops the current-only filter (still no retracted rows).
- Every result's `why` holds each retriever's rank and every multiplier.
- Access stats are bumped by a background task that never delays the response.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg import AsyncConnection, sql

from archive.contracts import RecalledMemory, RecallQuery, RecallResult, TokenCounter
from archive.embed import registry
from archive.graph import traverse
from archive.graph.casefold import fold
from archive.graph.traverse import MAX_DEPTH, valid_clause
from archive.recall.params import DEFAULT, RankParams

if TYPE_CHECKING:
    from archive.core import TenantArchive

log = logging.getLogger(__name__)
WORD = re.compile(r"\w+", re.UNICODE)
STOPWORDS = frozenset(
    "a an the is are was were be been do does did of in on at to for and or with what which "
    "who whom whose where when how why does it its this that these those i you he she we they "
    "my your his her our their me him us them from by as about into than then there here "
    "bir ve ile mi mı mu mü ne neyi neler nerede nereye ne zaman kim kimi kimin hangi nasıl "
    "neden niçin bu şu o da de ki için gibi daha en çok var yok ise ama".split()
)
HNSW_MAX_EF = 1000  # pgvector's ceiling for hnsw.ef_search
_background: set[asyncio.Task[Any]] = set()


@dataclass
class Candidate:
    id: UUID
    ranks: dict[str, int] = field(default_factory=dict)


@dataclass
class Row:
    id: UUID
    kind: str
    text: str
    text_folded: str
    importance: float
    confidence: float
    feedback_mult: float
    valid_from: datetime
    valid_to: datetime | None
    entity_ids: list[UUID]


def query_terms(folded: str) -> list[str]:
    terms = [w for w in WORD.findall(folded) if w not in STOPWORDS]
    return list(dict.fromkeys(terms))  # unique, in order


def memory_filter(q: RecallQuery, alias: str = "m") -> tuple[sql.Composable, list[Any]]:
    """WHERE fragment for validity, kinds; returns (sql, params)."""
    p = f"{alias}."
    params: list[Any] = []
    if q.as_of is not None:
        parts = [f"{p}status <> 'retracted'", f"{p}recorded_at <= %s"]
        params.append(q.as_of)
        if not q.include_superseded:
            parts += [f"{p}valid_from <= %s", f"({p}valid_to IS NULL OR {p}valid_to > %s)"]
            params += [q.as_of, q.as_of]
    elif q.include_superseded:
        parts = [f"{p}status <> 'retracted'"]
    else:
        parts = [f"{p}status = 'active'", f"{p}valid_to IS NULL"]
    if q.kinds:
        parts.append(f"{p}kind = ANY(%s)")
        params.append(list(q.kinds))
    return sql.SQL(" AND ".join(parts)), params


# -------------------------------------------------------------- retrievers ---


async def vector_retriever(
    tenant: TenantArchive, q: RecallQuery, n: int, params: RankParams
) -> list[UUID]:
    """Nearest `n` memories. The inner query orders by distance only so pgvector uses the HNSW
    index (extra ORDER BY columns defeat it); the outer query sorts ties by content, which
    keeps replays deterministic. The WHERE filter runs after the index scan, so the inner query
    over-fetches and widens (4x, 16x, 64x n, to pgvector's ef_search ceiling); if the filter
    still leaves fewer than `n`, the exact scan answers instead."""
    if tenant.embedder is None:
        return []
    async with tenant.pool.connection() as conn:
        record = await registry.active(conn)
        if record is None:
            return []
        registry.require_match(record, tenant.embedder)
        qvec = list(map(float, await tenant.embedder.embed_query(q.text)))
        where, wparams = memory_filter(q)
        table = sql.Identifier(record.table_name)
        approx = sql.SQL(
            "SELECT id FROM (SELECT m.id, e.vec <=> %s::vector AS d, m.text_folded, m.valid_from "
            "FROM {} e JOIN memories m ON m.id = e.memory_id WHERE {} "
            "ORDER BY e.vec <=> %s::vector LIMIT %s) s ORDER BY d, text_folded, valid_from LIMIT %s"
        ).format(table, where)
        async with conn.transaction():
            # A selective filter (kinds=["procedural"] is about 10% of a tenant) needs a wider
            # scan: escalate the inner limit (and ef_search with it) before the exact scan.
            inner = max(n, n * params.vector_overfetch)
            while True:
                limit = min(inner, HNSW_MAX_EF)
                ef = min(max(int(params.hnsw_ef_search), limit), HNSW_MAX_EF)
                await conn.execute(f"SET LOCAL hnsw.ef_search = {ef}")
                cur = await conn.execute(approx, [qvec, *wparams, qvec, limit, n])
                ids = [r[0] for r in await cur.fetchall()]
                if len(ids) >= n:
                    return ids
                if limit >= HNSW_MAX_EF:
                    break
                inner *= 4
            exact = sql.SQL(
                "SELECT m.id FROM {} e JOIN memories m ON m.id = e.memory_id WHERE {} "
                "ORDER BY e.vec <=> %s::vector, m.text_folded, m.valid_from LIMIT %s"
            ).format(table, where)
            cur = await conn.execute(exact, [*wparams, qvec, n])
            return [r[0] for r in await cur.fetchall()]


async def fulltext_retriever(
    tenant: TenantArchive, q: RecallQuery, n: int, folded: str, params: RankParams = DEFAULT
) -> list[UUID]:
    """Rank a capped candidate set, never every match of a common term (H-20).

    Candidates come from the existing GIN indexes, without ranking them first: the rare terms of
    the query (document frequency <= `fulltext_rare_df`; a common word adds little rank anyway)
    and the trigram matches, each capped. Only those rows are ranked, with the full query, so a
    candidate's score is the one the uncapped query gave it. Too few candidates widen the
    tsquery side to every term, still capped. Ties break on content, never on uuids."""
    terms = query_terms(folded)
    if not terms:
        return []
    tsq = " | ".join(terms)
    where, wparams = memory_filter(q)
    cap = params.fulltext_cap
    async with tenant.pool.connection() as conn:
        cur = await conn.execute(
            "SELECT t, (SELECT count(*) FROM (SELECT 1 FROM memories "
            "WHERE tsv @@ to_tsquery('simple', t) LIMIT %s) x) FROM unnest(%s::text[]) t",
            [params.fulltext_rare_df + 1, terms],
        )
        df = dict(await cur.fetchall())
        rare = [t for t in terms if df[t] <= params.fulltext_rare_df]
        # all terms common: the conjunction is the most specific thing the index can give
        picks = [" | ".join(rare) if rare else " & ".join(terms)]
        if picks[0] != tsq:
            picks.append(tsq)  # too few candidates: widen to every term, still capped
        # The trigram side reads long posting lists (about 300 ms for common trigrams), so it
        # joins only when the tsquery side alone cannot fill `n`.
        ids: list[UUID] = []
        for pick, fuzzy in [*((p, False) for p in picks), (tsq, True)]:
            ids = await _ranked_candidates(conn, where, wparams, pick, tsq, folded, cap, n, fuzzy)
            if len(ids) >= n:
                break
        return ids


async def _ranked_candidates(
    conn: AsyncConnection, where: sql.Composable, wparams: list[Any], pick: str, tsq: str,
    folded: str, cap: int, n: int, fuzzy: bool,
) -> list[UUID]:  # fmt: skip
    """Rank the (capped) rows matching tsquery `pick`, plus the trigram matches when `fuzzy`,
    scored by `tsq`."""
    trigram = sql.SQL(
        " UNION (SELECT m.id FROM memories m WHERE {w} AND %s <%% m.text_folded LIMIT %s)"
    ).format(w=where)
    query = sql.SQL(
        "WITH tq AS (SELECT to_tsquery('simple', %s) AS q, to_tsquery('simple', %s) AS p), c AS ("
        "(SELECT m.id FROM memories m, tq WHERE {w} AND m.tsv @@ tq.p LIMIT %s){t}) "
        "SELECT m.id FROM memories m JOIN c USING (id), tq "
        "ORDER BY ts_rank_cd(m.tsv, tq.q) + 0.5 * word_similarity(%s, m.text_folded) DESC, "
        "m.text_folded, m.valid_from, m.id LIMIT %s"
    ).format(w=where, t=trigram if fuzzy else sql.SQL(""))
    args = [tsq, pick, *wparams, cap, *([*wparams, folded, cap] if fuzzy else []), folded, n]
    cur = await conn.execute(query, args)
    return [r[0] for r in await cur.fetchall()]


async def link_entities(
    conn: AsyncConnection, q: RecallQuery, folded: str, threshold: float
) -> list[UUID]:
    """Entities named in the query (folded word similarity) plus `q.entities` (names or ids)."""
    linked: list[UUID] = []
    for ref in q.entities:
        eid = await traverse.find_entity(conn, ref)
        if eid is not None:
            linked.append(eid)
    cur = await conn.execute(
        "SELECT id FROM entities WHERE merged_into IS NULL AND kind <> 'self' "
        "AND (word_similarity(name_folded, %s) >= %s OR EXISTS ("
        "  SELECT 1 FROM unnest(aliases_folded) a WHERE word_similarity(a, %s) >= %s)) "
        "ORDER BY word_similarity(name_folded, %s) DESC LIMIT 10",
        (folded, threshold, folded, threshold, folded),
    )
    for (eid,) in await cur.fetchall():
        if eid not in linked:
            linked.append(eid)
    return linked


async def _next_hop(
    conn: AsyncConnection, frontier: list[UUID], known: list[UUID], as_of: Any, cap: int
) -> list[UUID]:
    """Entities one fact away from `frontier` and not yet `known`: the `cap` most important
    first (name, then id, break ties), so a hub entity cannot fan out into the whole graph."""
    clause, cparams = valid_clause(as_of)
    cur = await conn.execute(
        "SELECT e.id FROM entities e WHERE e.id <> ALL(%s) AND e.id IN ("
        f"  SELECT subject_id FROM facts WHERE object_id = ANY(%s) AND {clause} UNION "
        f"  SELECT object_id FROM facts WHERE subject_id = ANY(%s) AND {clause}) "
        "ORDER BY e.importance DESC, e.name_folded, e.id LIMIT %s",
        [known, frontier, *cparams, frontier, *cparams, cap],
    )
    return [r[0] for r in await cur.fetchall()]


async def _graph_rows(
    conn: AsyncConnection, q: RecallQuery, folded: str, hops: dict[UUID, int], n: int
) -> list[UUID]:
    """Memories touching `hops`, ranked and limited in SQL: nearest hop first; within a hop,
    closest to the query; content-stable ties."""
    where, wparams = memory_filter(q)
    query = sql.SQL(
        "SELECT m.id FROM memories m WHERE {} AND m.entity_ids && %s::uuid[] "
        "ORDER BY (SELECT min(h.hop) FROM unnest(m.entity_ids) eid "
        "          JOIN unnest(%s::uuid[], %s::int[]) h(id, hop) ON h.id = eid), "
        "round(word_similarity(%s, m.text_folded)::numeric, 6) DESC, m.kind <> 'semantic', "
        "m.importance DESC, m.text_folded, m.valid_from LIMIT %s"
    ).format(where)
    cur = await conn.execute(
        query, [*wparams, list(hops), list(hops), list(hops.values()), folded, n]
    )
    return [r[0] for r in await cur.fetchall()]


async def graph_retriever(
    tenant: TenantArchive, q: RecallQuery, n: int, folded: str, params: RankParams
) -> list[UUID]:
    """Seeds, then at most `graph_fanout` entities per hop, ranked and limited in SQL.
    Depth 2 is only expanded when depth 1 yields fewer than `n` memories (nearest hop sorts
    first, so a full depth-1 answer is the answer depth 2 would give)."""
    async with tenant.pool.connection() as conn:
        seeds = await link_entities(conn, q, folded, params.entity_link_threshold)
        if not seeds:
            return []
        hops = {s: 0 for s in seeds}
        frontier = list(hops)
        ids: list[UUID] = []
        ranked = False
        for depth in range(1, min(params.graph_depth, MAX_DEPTH) + 1):
            new = await _next_hop(conn, frontier, list(hops), q.as_of, params.graph_fanout)
            if not new:
                break
            hops.update({e: depth for e in new})
            ids, ranked = await _graph_rows(conn, q, folded, hops, n), True
            if len(ids) >= n:
                return ids
            frontier = new
        return ids if ranked else await _graph_rows(conn, q, folded, hops, n)


# ------------------------------------------------------------------ ranking ---


def fuse(ranked: dict[str, Sequence[UUID]], k: int) -> dict[UUID, Candidate]:
    out: dict[UUID, Candidate] = {}
    for name, ids in ranked.items():
        for rank, mid in enumerate(ids, start=1):
            out.setdefault(mid, Candidate(mid)).ranks[name] = rank
    return out


def rrf(c: Candidate, k: int) -> float:
    return sum(1.0 / (k + r) for r in c.ranks.values())


def decay(kind: str, valid_from: datetime, now: datetime, params: RankParams) -> float:
    half_life = params.half_life_days.get(kind)
    if not half_life:
        return 1.0
    age_days = max((now - valid_from).total_seconds() / 86400.0, 0.0)
    return math.pow(0.5, age_days / half_life)


def score(c: Candidate, row: Row, now: datetime, params: RankParams) -> tuple[float, dict]:
    base = rrf(c, params.rrf_k)
    imp = 1.0 + params.w_imp * row.importance
    dec = decay(row.kind, row.valid_from, now, params)
    why: dict[str, float] = {f"{name}_rank": float(r) for name, r in c.ranks.items()}
    why.update(
        rrf=base, importance_mult=imp, decay=dec, confidence=row.confidence,
        feedback=row.feedback_mult,
    )  # fmt: skip
    total = base * imp * dec * row.confidence * row.feedback_mult
    why["score"] = total
    return total, why


async def load_rows(tenant: TenantArchive, ids: list[UUID]) -> dict[UUID, Row]:
    if not ids:
        return {}
    async with tenant.pool.connection() as conn:
        cur = await conn.execute(
            "SELECT id, kind, text, text_folded, importance, confidence, feedback_mult, "
            "valid_from, valid_to, entity_ids FROM memories WHERE id = ANY(%s)",
            (ids,),
        )
        return {r[0]: Row(*r) for r in await cur.fetchall()}


def count_tokens(counter: TokenCounter | None, text: str) -> int:
    if counter is not None:
        return counter.count(text)
    return math.ceil(len(text) / 3.5)


def _bump_access(tenant: TenantArchive, ids: list[UUID]) -> None:
    async def run() -> None:
        try:
            async with tenant.pool.connection() as conn:
                await conn.execute(
                    "UPDATE memories SET access_count = access_count + 1, "
                    "last_accessed_at = now() WHERE id = ANY(%s)",
                    (ids,),
                )
        except Exception as exc:  # never surfaces to the caller
            log.debug("access stats not updated: %s", type(exc).__name__)

    task = asyncio.get_running_loop().create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)


async def drain_background() -> None:
    """Wait for this event loop's pending access-stat updates (tests, shutdown).

    Tasks of another (closed) loop never finish; they are dropped, not awaited,
    or this would spin forever.
    """
    loop = asyncio.get_running_loop()
    while True:
        for task in list(_background):
            if task.done() or task.get_loop() is not loop:
                _background.discard(task)
        mine = [task for task in _background if task.get_loop() is loop]
        if not mine:
            return
        await asyncio.gather(*mine, return_exceptions=True)


async def recall(
    tenant: TenantArchive, q: RecallQuery, params: RankParams = DEFAULT, *, bump_access: bool = True
) -> RecallResult:
    start = time.perf_counter()
    folded = fold(q.text)
    n = max(params.n_per_retriever, q.k)
    vector, fulltext, graph = await asyncio.gather(
        vector_retriever(tenant, q, n, params),
        fulltext_retriever(tenant, q, n, folded, params),
        graph_retriever(tenant, q, n, folded, params),
    )
    candidates = fuse({"vector": vector, "fulltext": fulltext, "graph": graph}, params.rrf_k)
    rows = await load_rows(tenant, list(candidates))
    now = q.as_of or datetime.now(UTC)
    scored = []
    for mid, c in candidates.items():
        row = rows.get(mid)
        if row is None:
            continue
        s, why = score(c, row, now, params)
        scored.append((s, row, why))
    # ties break on content, never on random uuids: the eval gate needs repeatable runs
    scored.sort(key=lambda t: (-round(t[0], 12), t[1].text_folded, t[1].valid_from))

    seen_text: set[str] = set()
    memories: list[RecalledMemory] = []
    tokens = 0
    for s, row, why in scored:
        if len(memories) >= q.k:
            break
        if row.text_folded in seen_text:  # dedupe identical texts
            continue
        cost = count_tokens(tenant.counter, row.text)
        if q.token_budget is not None and tokens + cost > q.token_budget:
            continue
        seen_text.add(row.text_folded)
        tokens += cost
        memories.append(
            RecalledMemory(
                id=row.id, kind=row.kind, text=row.text, score=s, valid_from=row.valid_from,
                valid_to=row.valid_to, entity_ids=list(row.entity_ids), why=why,
            )
        )  # fmt: skip
    if memories and bump_access:
        _bump_access(tenant, [m.id for m in memories])
    result = RecallResult(memories=memories, tokens=tokens, latency_ms=0.0)
    if q.task_id is not None:  # T-013 hook: place the results in the task's working set
        from archive.stm.service import add_recalled

        await add_recalled(tenant, q.task_id, result)
    result.latency_ms = (time.perf_counter() - start) * 1000
    return result
