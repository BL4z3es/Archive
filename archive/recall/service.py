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
    if tenant.embedder is None:
        return []
    async with tenant.pool.connection() as conn:
        record = await registry.active(conn)
        if record is None:
            return []
        registry.require_match(record, tenant.embedder)
        qvec = await tenant.embedder.embed_query(q.text)
        where, wparams = memory_filter(q)
        query = sql.SQL(
            "SELECT m.id FROM {} e JOIN memories m ON m.id = e.memory_id WHERE {} "
            "ORDER BY e.vec <=> %s::vector, m.text_folded, m.valid_from LIMIT %s"
        ).format(sql.Identifier(record.table_name), where)
        async with conn.transaction():
            await conn.execute(f"SET LOCAL hnsw.ef_search = {int(params.hnsw_ef_search)}")
            cur = await conn.execute(query, [*wparams, list(map(float, qvec)), n])
            return [r[0] for r in await cur.fetchall()]


async def fulltext_retriever(
    tenant: TenantArchive, q: RecallQuery, n: int, folded: str
) -> list[UUID]:
    terms = query_terms(folded)
    if not terms:
        return []
    tsq = " | ".join(terms)
    where, wparams = memory_filter(q)
    query = sql.SQL(
        "SELECT m.id FROM memories m, to_tsquery('simple', %s) tq WHERE {} "
        "AND (m.tsv @@ tq OR %s <%% m.text_folded) "
        "ORDER BY ts_rank_cd(m.tsv, tq) + 0.5 * word_similarity(%s, m.text_folded) DESC, "
        "m.text_folded, m.valid_from, m.id "
        "LIMIT %s"
    ).format(where)
    async with tenant.pool.connection() as conn:
        cur = await conn.execute(query, [tsq, *wparams, folded, folded, n])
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


async def graph_retriever(
    tenant: TenantArchive, q: RecallQuery, n: int, folded: str, params: RankParams
) -> list[UUID]:
    async with tenant.pool.connection() as conn:
        seeds = await link_entities(conn, q, folded, params.entity_link_threshold)
        if not seeds:
            return []
        hops = await traverse.expand(conn, seeds, params.graph_depth, q.as_of)
        where, wparams = memory_filter(q)
        ids = list(hops)
        query = sql.SQL(
            "SELECT m.id, m.entity_ids, m.kind, m.importance, "
            "word_similarity(%s, m.text_folded) AS sim, m.text_folded FROM memories m "
            "WHERE {} AND m.entity_ids && %s::uuid[]"
        ).format(where)
        cur = await conn.execute(query, [folded, *wparams, ids])
        rows = await cur.fetchall()

    def key(r: tuple) -> tuple:
        """Nearest hop first; within a hop, closest to the query; content-stable ties."""
        nearest = min(hops[e] for e in r[1] if e in hops)
        return (nearest, -round(r[4], 6), r[2] != "semantic", -r[3], r[5])

    return [r[0] for r in sorted(rows, key=key)[:n]]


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
        fulltext_retriever(tenant, q, n, folded),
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
