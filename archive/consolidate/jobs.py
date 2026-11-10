"""Nightly consolidation (ARCHITECTURE §8): one batched pass per tenant per window.

The summary texts are computed and embedded BEFORE the commit lock is taken (P-8): a real
embedder takes seconds, and commits must not wait for it. Then, in one transaction under
the tenant's commit lock, everything is re-read and re-checked, and the precomputed
vectors are used only for texts that came out identical (and the same active embedder);
any other text (a commit landed in between) is embedded under the lock, so a stale set
is recomputed, never written. Steps, in order, under the lock:
1. apply signals: correction lowers the memory's (and its fact's) confidence
   and feedback; re_ask raises importance; explicit_positive / _negative move
   `feedback_mult` within [0.5, 1.5]; override and ignored_scheduled_task are
   counted. Signals are marked processed.
2. merge duplicate entities: same folded name and kind (no LLM tie-break in
   this pass). Later duplicates get `merged_into`; their facts are re-pointed
   by superseding (ADR-0003), never by updating content; functional
   duplicates collapse to the latest value so I2 holds.
3. summarise the window's episodes: one `summary` memory per day with
   episodes (deterministic text, provenance `consolidation`/`nightly`).
4. decay importance of memories not accessed in the window.
5. report: stats and stagnation indicators for the Strategy Manager, stored
   in `consolidation_runs`, with a `consolidation.finished` outbox event.

Idempotent: a finished run for the same window is returned as is. Archive
reports; it does not change its own strategy (CONTEXT non-goals).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from archive.contracts import ConsolidationReport
from archive.embed import registry
from archive.graph.casefold import fold
from archive.signals.service import mark_processed, unprocessed
from archive.store import outbox
from archive.store.locks import COMMIT_LOCK

if TYPE_CHECKING:
    from archive.core import TenantArchive

FEEDBACK_MIN, FEEDBACK_MAX = 0.5, 1.5
CORRECTION_CONFIDENCE = 0.7  # multiplier
RE_ASK_IMPORTANCE = 0.1  # added
DECAY = 0.97  # multiplier for memories not accessed in the window
IMPORTANCE_FLOOR = 0.05
TREND_RUNS = 7


def parse_window(
    payload: dict[str, Any], last_to: datetime | None, now: datetime | None = None
) -> tuple[datetime, datetime]:
    now = now or datetime.now(UTC)
    to = payload.get("window_to") or payload.get("scheduled_for")
    window_to = datetime.fromisoformat(to) if to else now
    frm = payload.get("window_from")
    if frm:
        window_from = datetime.fromisoformat(frm)
    else:
        window_from = last_to or window_to - timedelta(days=1)
    if window_from >= window_to:
        window_from = window_to - timedelta(days=1)
    return window_from, window_to


async def _report_row(
    conn: AsyncConnection, where: str, params: tuple
) -> ConsolidationReport | None:
    cur = await conn.execute(
        "SELECT id, started_at, finished_at, window_from, window_to, stats, report "
        f"FROM consolidation_runs WHERE {where} ORDER BY started_at DESC LIMIT 1",
        params,
    )
    r = await cur.fetchone()
    if r is None:
        return None
    return ConsolidationReport(
        run_id=r[0],
        started_at=r[1],
        finished_at=r[2],
        window_from=r[3],
        window_to=r[4],
        stats=r[5],
        report=r[6],
    )


async def apply_signals(conn: AsyncConnection, window_to: datetime) -> dict[str, int]:
    counts: Counter[str] = Counter()
    while True:
        batch = [s for s in await unprocessed(conn, 500) if s.occurred_at < window_to]
        if not batch:
            return dict(counts)
        for s in batch:
            counts[s.kind] += 1
            ids = list(s.memory_ids)
            if not ids:
                continue
            if s.kind == "correction":
                await conn.execute(
                    "UPDATE memories SET confidence = confidence * %s, "
                    "feedback_mult = greatest(%s, feedback_mult * 0.8) WHERE id = ANY(%s)",
                    (CORRECTION_CONFIDENCE, FEEDBACK_MIN, ids),
                )
                await conn.execute(
                    "UPDATE facts SET confidence = confidence * %s WHERE id IN "
                    "(SELECT fact_id FROM memories WHERE id = ANY(%s) AND fact_id IS NOT NULL)",
                    (CORRECTION_CONFIDENCE, ids),
                )
            elif s.kind == "re_ask":
                await conn.execute(
                    "UPDATE memories SET importance = least(1, importance + %s) WHERE id = ANY(%s)",
                    (RE_ASK_IMPORTANCE, ids),
                )
            elif s.kind in ("explicit_positive", "explicit_negative"):
                factor = 1.1 if s.kind == "explicit_positive" else 0.9
                await conn.execute(
                    "UPDATE memories SET "
                    "feedback_mult = least(%s, greatest(%s, feedback_mult * %s)) "
                    "WHERE id = ANY(%s)",
                    (FEEDBACK_MAX, FEEDBACK_MIN, factor, ids),
                )
        await mark_processed(conn, [s.id for s in batch])


async def _provenance(conn: AsyncConnection) -> UUID:
    cur = await conn.execute(
        "INSERT INTO provenance (source_kind, verified_by) VALUES ('consolidation', 'nightly') "
        "RETURNING id"
    )
    return (await cur.fetchone())[0]


async def _repoint_fact(
    conn: AsyncConnection, fact: tuple, old: UUID, new: UUID, prov: UUID, now: datetime
) -> None:
    """Supersede `fact` by a copy with entity `old` replaced by `new` (subject or object)."""
    fid, subject, predicate, obj, value, statement, conf, valid_from, group = fact
    new_subject, new_object = (new if subject == old else subject), (new if obj == old else obj)
    if new_object is not None and new_subject == new_object:
        # "X related_to X" after the merge says nothing: retract it (I3 exempts retracted)
        await conn.execute("UPDATE facts SET status = 'retracted' WHERE id = %s", (fid,))
        await conn.execute(
            "UPDATE memories SET status = 'retracted' WHERE fact_id = %s AND status = 'active'",
            (fid,),
        )
        return
    cur = await conn.execute(
        "INSERT INTO facts (subject_id, predicate, object_id, object_value, statement, confidence, "
        "valid_from, conflict_group, provenance_id) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (
            new if subject == old else subject,
            predicate,
            new if obj == old else obj,
            Jsonb(value) if value is not None else None,
            statement,
            conf,
            valid_from,
            group,
            prov,
        ),
    )
    new_fact = (await cur.fetchone())[0]
    await conn.execute(
        "UPDATE facts SET status = 'superseded', valid_to = %s, superseded_by = %s WHERE id = %s",
        (now, new_fact, fid),
    )
    cur = await conn.execute(
        "SELECT id, text, text_folded, entity_ids, episode_ids, importance, confidence, "
        "feedback_mult, valid_from FROM memories WHERE fact_id = %s AND status = 'active'",
        (fid,),
    )
    for m in await cur.fetchall():
        ents = [new if e == old else e for e in m[3]]
        cur2 = await conn.execute(
            "INSERT INTO memories (kind, text, text_folded, fact_id, entity_ids, episode_ids, "
            "importance, confidence, feedback_mult, valid_from, provenance_id) "
            "VALUES ('semantic', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (m[1], m[2], new_fact, list(dict.fromkeys(ents)), m[4], m[5], m[6], m[7], m[8], prov),
        )
        new_mem = (await cur2.fetchone())[0]
        await conn.execute(
            "UPDATE memories SET status = 'superseded', valid_to = %s, superseded_by = %s "
            "WHERE id = %s",
            (now, new_mem, m[0]),
        )
        await _copy_vector(conn, m[0], new_mem)


async def _copy_vector(conn: AsyncConnection, old: UUID, new: UUID) -> None:
    from psycopg import sql

    cur = await conn.execute("SELECT table_name FROM embedders")
    for (table,) in await cur.fetchall():
        await conn.execute(
            sql.SQL(
                "INSERT INTO {} (memory_id, vec) SELECT %s, vec FROM {} WHERE memory_id = %s "
                "ON CONFLICT DO NOTHING"
            ).format(sql.Identifier(table), sql.Identifier(table)),
            (new, old),
        )


async def _collapse_functional(conn: AsyncConnection, subject: UUID, now: datetime) -> None:
    """After a merge: at most one current fact per functional predicate (I2), latest wins."""
    cur = await conn.execute(
        "SELECT f.predicate FROM facts f "
        "JOIN predicates p ON p.name = f.predicate AND p.functional "
        "WHERE f.subject_id = %s AND f.status = 'active' AND f.valid_to IS NULL "
        "GROUP BY f.predicate HAVING count(*) > 1",
        (subject,),
    )
    for (predicate,) in await cur.fetchall():
        cur2 = await conn.execute(
            "SELECT id FROM facts WHERE subject_id = %s AND predicate = %s AND status = 'active' "
            "AND valid_to IS NULL ORDER BY valid_from DESC, recorded_at DESC, statement",
            (subject, predicate),
        )
        keep, *older = [r[0] for r in await cur2.fetchall()]
        cur3 = await conn.execute(
            "SELECT id FROM memories WHERE fact_id = %s AND status = 'active'", (keep,)
        )
        keep_mem = await cur3.fetchone()
        for fid in older:
            await conn.execute(
                "UPDATE facts SET status = 'superseded', valid_to = %s, superseded_by = %s "
                "WHERE id = %s",
                (now, keep, fid),
            )
            await conn.execute(
                "UPDATE memories SET status = 'superseded', valid_to = %s, superseded_by = %s "
                "WHERE fact_id = %s AND status = 'active'",
                (now, keep_mem[0] if keep_mem else None, fid),
            )


async def _collapse_same_object(conn: AsyncConnection, entity: UUID, now: datetime) -> None:
    """After a merge: two current facts saying the same thing about `entity` become one
    (the earliest stays; the later is superseded by it)."""
    cur = await conn.execute(
        "SELECT array_agg(id ORDER BY valid_from, recorded_at, id) FROM facts "
        "WHERE status = 'active' AND valid_to IS NULL AND (subject_id = %s OR object_id = %s) "
        "GROUP BY subject_id, predicate, coalesce(object_id::text, lower(object_value::text)) "
        "HAVING count(*) > 1",
        (entity, entity),
    )
    for (ids,) in await cur.fetchall():
        keep, *dups = ids
        cur2 = await conn.execute(
            "SELECT id FROM memories WHERE fact_id = %s AND status = 'active'", (keep,)
        )
        keep_mem = await cur2.fetchone()
        for fid in dups:
            await conn.execute(
                "UPDATE facts SET status = 'superseded', valid_to = %s, superseded_by = %s "
                "WHERE id = %s",
                (now, keep, fid),
            )
            await conn.execute(
                "UPDATE memories SET status = 'superseded', valid_to = %s, superseded_by = %s "
                "WHERE fact_id = %s AND status = 'active'",
                (now, keep_mem[0] if keep_mem else None, fid),
            )


async def merge_duplicates(conn: AsyncConnection, now: datetime) -> int:
    cur = await conn.execute(
        "SELECT name_folded, kind, array_agg(id ORDER BY created_at, id) FROM entities "
        "WHERE merged_into IS NULL AND kind <> 'self' GROUP BY name_folded, kind "
        "HAVING count(*) > 1 ORDER BY name_folded, kind"
    )
    groups = await cur.fetchall()
    if not groups:
        return 0
    prov = await _provenance(conn)
    merged = 0
    for _, _, ids in groups:
        canonical, *dups = ids
        for dup in dups:
            cur = await conn.execute(
                "SELECT id, subject_id, predicate, object_id, object_value, statement, confidence, "
                "valid_from, conflict_group FROM facts "
                "WHERE status = 'active' AND valid_to IS NULL "
                "AND (subject_id = %s OR object_id = %s) ORDER BY valid_from, id",
                (dup, dup),
            )
            for fact in await cur.fetchall():
                await _repoint_fact(conn, fact, dup, canonical, prov, now)
            await conn.execute(
                "UPDATE memories SET entity_ids = array_replace(entity_ids, %s, %s) "
                "WHERE %s = ANY(entity_ids) AND fact_id IS NULL",
                (dup, canonical, dup),
            )
            await conn.execute(
                "UPDATE entities c SET aliases = (SELECT coalesce(array_agg(DISTINCT a), '{}') "
                "FROM unnest("
                "c.aliases || d.aliases) a), aliases_folded = (SELECT "
                "coalesce(array_agg(DISTINCT a), '{}') FROM "
                "unnest(c.aliases_folded || d.aliases_folded) a), updated_at = now() "
                "FROM entities d WHERE c.id = %s AND d.id = %s",
                (canonical, dup),
            )
            await conn.execute(
                "UPDATE entities SET merged_into = %s, updated_at = now() WHERE id = %s",
                (canonical, dup),
            )
            merged += 1
        await _collapse_same_object(conn, canonical, now)
        await _collapse_functional(conn, canonical, now)
    return merged


def summary_text(day: str, episodes: list[tuple]) -> str:
    sources = Counter(e[1] for e in episodes)
    tasks = sorted({e[2] for e in episodes if e[2]})
    first = " ".join(episodes[0][3].split())[:120]
    parts = [
        f"Summary of {day}: {len(episodes)} episodes",
        "sources " + ", ".join(f"{k} {v}" for k, v in sorted(sources.items())),
    ]
    if tasks:
        parts.append("tasks " + ", ".join(tasks[:10]))
    return "; ".join(parts) + f". First: {first}"


async def day_groups(
    conn: AsyncConnection, tenant: TenantArchive, frm: datetime, to: datetime
) -> dict[str, list[tuple]]:
    """The window's episodes grouped by the person's local day."""
    cur = await conn.execute(
        "SELECT id, source, task_id, content, occurred_at FROM episodes "
        "WHERE occurred_at >= %s AND occurred_at < %s ORDER BY occurred_at, id",
        (frm, to),
    )
    zone = ZoneInfo(tenant.settings.timezone)  # days as the person lives them
    by_day: dict[str, list[tuple]] = defaultdict(list)
    for e in await cur.fetchall():
        by_day[e[4].astimezone(zone).date().isoformat()].append(e)
    return by_day


@dataclass
class Prepared:
    """What the lock-free phase computed: the window's `now` and the embedded summary texts."""

    now: datetime
    record_id: str | None = None
    vectors: dict[str, list[float]] = field(default_factory=dict)
    done: ConsolidationReport | None = None


async def _finished(
    conn: AsyncConnection, payload: dict[str, Any], frm: datetime, to: datetime
) -> ConsolidationReport | None:
    """Idempotent. An explicit window (a backfill) is done only by a run of exactly that
    window. An implicit (nightly) one is done by any finished run reaching `to`, whatever
    window was recomputed (a re-claimed job after a crash, a repeat)."""
    if payload.get("window_from") and payload.get("window_to"):
        return await _report_row(
            conn, "finished_at IS NOT NULL AND window_from = %s AND window_to = %s", (frm, to)
        )
    return await _report_row(conn, "finished_at IS NOT NULL AND window_to >= %s", (to,))


async def prepare(
    conn: AsyncConnection, payload: dict[str, Any], tenant: TenantArchive
) -> Prepared:
    """Read and embed the summary texts without the commit lock. Writes nothing."""
    prep = Prepared(now=datetime.now(UTC))
    last = await _report_row(conn, "finished_at IS NOT NULL", ())
    frm, to = parse_window(payload, last.window_to if last else None, prep.now)
    prep.done = await _finished(conn, payload, frm, to)
    if prep.done is not None or tenant.embedder is None:
        return prep
    texts = [
        summary_text(d, eps) for d, eps in sorted((await day_groups(conn, tenant, frm, to)).items())
    ]
    if not texts:
        return prep
    record = await registry.active(conn)
    if record is not None:
        try:
            registry.require_match(record, tenant.embedder)
        except Exception:  # a mismatch raises, as before, in the locked phase
            return prep
    # no active record yet: the locked phase registers this very embedder (ensure_active)
    unique = list(dict.fromkeys(texts))
    prep.vectors = dict(zip(unique, await tenant.embedder.embed_documents(unique), strict=True))
    prep.record_id = tenant.embedder.embedder_id
    return prep


async def summarise(
    conn: AsyncConnection,
    tenant: TenantArchive,
    frm: datetime,
    to: datetime,
    prep: Prepared | None = None,
) -> int:
    """Write one summary memory per day. Runs under the commit lock; embeds only the texts
    `prep` does not already hold a vector for (none, unless a commit landed in between)."""
    by_day = await day_groups(conn, tenant, frm, to)
    if not by_day:
        return 0
    record = await registry.ensure_active(conn, tenant.embedder) if tenant.embedder else None
    prov = await _provenance(conn)
    cache = prep.vectors if prep is not None and record and prep.record_id == record.id else {}
    created: list[tuple[UUID, str]] = []
    for day, eps in sorted(by_day.items()):
        text = summary_text(day, eps)
        cur = await conn.execute(
            "INSERT INTO memories "
            "(kind, text, text_folded, episode_ids, valid_from, provenance_id) "
            "VALUES ('summary', %s, %s, %s, %s, %s) RETURNING id",
            (text, fold(text), [e[0] for e in eps], eps[0][4], prov),
        )
        created.append(((await cur.fetchone())[0], text))
    if tenant.embedder is not None and record is not None:
        missing = list(dict.fromkeys(t for _, t in created if t not in cache))
        fresh = dict(zip(missing, await tenant.embedder.embed_documents(missing), strict=True))
        vectors = [cache[t] if t in cache else fresh[t] for _, t in created]
        await registry.write_vectors(conn, record, [i for i, _ in created], vectors)
    return len(created)


async def decay(conn: AsyncConnection, frm: datetime) -> int:
    cur = await conn.execute(
        "UPDATE memories SET importance = greatest(%s, importance * %s) "
        "WHERE status = 'active' AND kind <> 'semantic' "
        "AND (last_accessed_at IS NULL OR last_accessed_at < %s) AND importance > %s "
        "AND recorded_at < %s",  # new in this window (incl. this run's summaries): no decay yet
        (IMPORTANCE_FLOOR, DECAY, frm, IMPORTANCE_FLOOR, frm),
    )
    return cur.rowcount


async def stagnation(conn: AsyncConnection, re_asks_now: int) -> dict[str, Any]:
    cur = await conn.execute(
        "SELECT coalesce((stats->'signals'->>'re_ask')::int, 0) FROM consolidation_runs "
        "WHERE finished_at IS NOT NULL ORDER BY window_to DESC LIMIT %s",
        (TREND_RUNS - 1,),
    )
    trend = [r[0] for r in await cur.fetchall()][::-1] + [re_asks_now]
    rising = len(trend) >= 3 and trend[-1] > trend[-2] > trend[-3]
    return {"re_ask_trend": trend, "re_ask_rising": rising}


def render(stats: dict[str, Any], frm: datetime, to: datetime) -> str:
    lines = [f"Consolidation {frm.isoformat()} to {to.isoformat()}", ""]
    lines += [f"- {k}: {json.dumps(v, sort_keys=True)}" for k, v in sorted(stats.items())]
    return "\n".join(lines)


async def handle(
    conn: AsyncConnection, payload: dict[str, Any], *, tenant: TenantArchive
) -> ConsolidationReport:
    prep = await prepare(conn, payload, tenant)  # reads and embeds, no lock held
    if prep.done is not None:
        return prep.done
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (COMMIT_LOCK,))
        last = await _report_row(conn, "finished_at IS NOT NULL", ())
        frm, to = parse_window(payload, last.window_to if last else None, prep.now)
        same = await _finished(conn, payload, frm, to)  # re-checked: a run may have finished
        if same is not None:
            return same
        started = datetime.now(UTC)
        signals = await apply_signals(conn, to)
        merges = await merge_duplicates(conn, started)
        summaries = await summarise(conn, tenant, frm, to, prep)
        decayed = await decay(conn, frm)
        cur = await conn.execute(
            "SELECT count(DISTINCT conflict_group) FROM facts WHERE conflict_group IS NOT NULL "
            "AND status = 'active' AND valid_to IS NULL"
        )
        conflicts = (await cur.fetchone())[0]
        stats = {
            "signals": signals,
            "merges": merges,
            "summaries_created": summaries,
            "conflicts_open": conflicts,
            "memories_decayed": decayed,
            "stagnation": await stagnation(conn, signals.get("re_ask", 0)),
        }
        cur = await conn.execute(
            "INSERT INTO consolidation_runs (started_at, finished_at, window_from, window_to, "
            "stats, report) VALUES (%s, clock_timestamp(), %s, %s, %s, %s) RETURNING id",
            (started, frm, to, Jsonb(stats), render(stats, frm, to)),
        )
        run_id = (await cur.fetchone())[0]
        await outbox.emit(conn, "consolidation.finished", {"run_id": run_id, "stats": stats})
        return await _report_row(conn, "id = %s", (run_id,))  # type: ignore[return-value]
