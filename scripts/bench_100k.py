"""T-021 latency at 100k memories per tenant (ARCHITECTURE §11).

Seeds one tenant through the real commit pipeline (so entities, facts and
predicates look real), then bulk-loads synthetic memories + facts + 384-d vectors
by SQL to N total, ANALYZEs, and times each budgeted operation through the
library facade. The 384-d hash embedder stands in for MiniLM (same dim, same
HNSW index); MiniLM's query embed cost (p95 8.9 ms, embedder-selection.md) is
added separately in the report, not here.

    env/bin/python scripts/bench_100k.py --n 100000 --prefix archive_t_bench<x> --out <json>

The tenant database is kept for the probe scripts; drop it with
scripts/drop_test_dbs.py --prefix <prefix> --older-than 0.

`--reuse` measures an already loaded tenant again (same prefix) without
re-seeding, so repeated measurements (T-023: three runs) skip the ~200 s load.
The measured queries come from their own seeded RNG, so a reused tenant gets
the same queries as a fresh one; ids written while measuring carry a per-run
tag so a rerun never hits an idempotent replay.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive.commit.jobs import drain  # noqa: E402
from archive.config import Settings  # noqa: E402
from archive.contracts import (  # noqa: E402
    EpisodeIn,
    Learning,
    RecallQuery,
    RehydrateRequest,
    VerifiedOutcome,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.core import Archive  # noqa: E402
from archive.embed.fake import FakeEmbedder  # noqa: E402
from archive.graph.casefold import fold  # noqa: E402

PEOPLE = ["Ayla", "Deniz", "Ece", "Mert", "Selin", "Burak", "Zeynep", "Can", "Elif", "Emre"]
CITIES = ["İzmir", "Ankara", "İstanbul", "Bursa", "Antalya", "Eskişehir", "Konya", "Berlin"]
TOPICS = [
    "proje teslim tarihi",
    "deployment pipeline",
    "veritabanı yedeği",
    "dentist appointment",
    "grocery list",
    "kod incelemesi",
    "flight to Berlin",
    "toplantı notları",
    "gym schedule",
    "fatura ödemesi",
    "birthday gift",
    "kitap önerisi",
    "API rate limit",
    "tatil planı",
    "migration script",
    "doktor randevusu",
    "budget review",
    "araba bakımı",
    "kira sözleşmesi",
]
VERBS_TR = ["hatırlattı", "planladı", "erteledi", "tamamladı", "sordu", "önerdi", "iptal etti"]
VERBS_EN = ["mentioned", "scheduled", "postponed", "finished", "asked about", "suggested"]
KINDS = ["episodic", "semantic", "procedural", "summary"]
KIND_W = [0.55, 0.3, 0.1, 0.05]


def sentence(rng: random.Random, i: int) -> str:
    p, c, t = rng.choice(PEOPLE), rng.choice(CITIES), rng.choice(TOPICS)
    if rng.random() < 0.5:
        return f"{p} {c} için {t} konusunu {rng.choice(VERBS_TR)} (#{i})."
    return f"{p} {rng.choice(VERBS_EN)} the {t} in {c} (#{i})."


def pct(xs: list[float], q: int) -> float:
    return statistics.quantiles(xs, n=100)[q - 1] if len(xs) > 1 else xs[0]


async def seed_pipeline(tenant, n_outcomes: int) -> None:
    base = datetime.now(UTC) - timedelta(days=30)
    for i in range(n_outcomes):
        p, c = PEOPLE[i % len(PEOPLE)], CITIES[i % len(CITIES)]
        await tenant.commit(
            VerifiedOutcome(
                outcome_id=f"bench-{i}",
                verified_by="user",
                occurred_at=base + timedelta(hours=i),
                summary=f"{p} talked about {TOPICS[i % len(TOPICS)]} in {c}.",
                learnings=[
                    Learning(statement=f"{p} lives in {c}.", subject=p,
                             predicate="lives_in", object=c),
                    Learning(statement=f"{p} works on {TOPICS[i % len(TOPICS)]}.", kind="fact"),
                ],
            )
        )  # fmt: skip
    await drain(tenant)


async def bulk_load(tenant, emb: FakeEmbedder, n: int, rng: random.Random) -> None:
    async with tenant.pool.connection() as conn:
        cur = await conn.execute("SELECT count(*) FROM memories")
        have = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT table_name FROM embedders WHERE active")
        table = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT id FROM provenance LIMIT 1")
        prov = (await cur.fetchone())[0]
        # ~3000 synthetic entities so the graph retriever has a realistic fan-out
        ent_ids = []
        async with conn.transaction():
            async with conn.cursor().copy(
                "COPY entities (id, kind, canonical_name, name_folded) FROM STDIN"
            ) as cp:
                for j in range(3000):
                    eid = uuid.uuid4()
                    name = f"{rng.choice(PEOPLE)} {rng.choice(TOPICS)} {j}"
                    ent_ids.append(eid)
                    await cp.write_row((eid, "topic", name, fold(name)))
        cur = await conn.execute("SELECT id FROM entities WHERE kind <> 'topic'")
        ent_ids += [r[0] for r in await cur.fetchall()]
        cur = await conn.execute("SELECT name FROM predicates WHERE NOT functional LIMIT 5")
        preds = [r[0] for r in await cur.fetchall()]
        todo = n - have
        now = datetime.now(UTC)
        batch = 5000
        for start in range(0, todo, batch):
            rows, vecs, facts = [], [], []
            for i in range(start, min(start + batch, todo)):
                kind = rng.choices(KINDS, KIND_W)[0]
                text = sentence(rng, i)
                mid = uuid.uuid4()
                fid = None
                ents = rng.sample(ent_ids, k=rng.randint(0, 3))
                if kind == "semantic" and len(ents) >= 2:
                    fid = uuid.uuid4()
                    facts.append((fid, ents[0], rng.choice(preds), ents[1], text,
                                  now - timedelta(days=rng.randint(1, 365)), prov))  # fmt: skip
                vf = now - timedelta(days=rng.randint(1, 365), minutes=rng.randint(0, 1440))
                rows.append((mid, kind, text, fold(text), fid, ents, rng.random(),
                             vf, rng.randint(0, 20), prov))  # fmt: skip
                vecs.append((mid, str(emb.vector(text))))
            async with conn.transaction():
                async with conn.cursor().copy(
                    "COPY facts (id, subject_id, predicate, object_id, statement, valid_from, "
                    "provenance_id) FROM STDIN"
                ) as cp:
                    for r in facts:
                        await cp.write_row(r)
                async with conn.cursor().copy(
                    "COPY memories (id, kind, text, text_folded, fact_id, entity_ids, importance, "
                    "valid_from, access_count, provenance_id) FROM STDIN"
                ) as cp:
                    for r in rows:
                        await cp.write_row(r)
                async with conn.cursor().copy(f"COPY {table} (memory_id, vec) FROM STDIN") as cp:
                    for r in vecs:
                        await cp.write_row(r)
            print(f"  loaded {have + start + len(rows)}", flush=True)
        await conn.execute("ANALYZE")


async def timed(fn, reps: int) -> list[float]:
    out = []
    for i in range(reps):
        t = time.perf_counter()
        await fn(i)
        out.append((time.perf_counter() - t) * 1000)
    return out


async def measure(tenant, rng: random.Random, reps: int, tag: str) -> dict:
    queries = [sentence(rng, 10**7 + i).split(" (#")[0] for i in range(reps)]
    queries += [f"{p} nerede yaşıyor?" for p in PEOPLE]
    res: dict[str, list[float]] = {}
    now = datetime.now(UTC)

    async def warm(i):
        await tenant.recall(RecallQuery(text=queries[i % len(queries)]))

    await timed(warm, 10)
    res["log_episode"] = await timed(
        lambda i: tenant.log_episode(EpisodeIn(occurred_at=now, source="user", actor="user",
                                               content=f"bench episode {i}", task_id="bench-t")),
        reps,
    )  # fmt: skip
    res["commit_accept"] = await timed(
        lambda i: tenant.commit(VerifiedOutcome(outcome_id=f"bench-m-{tag}-{i}", verified_by="user",
                                                occurred_at=now, summary=queries[i])),
        reps,
    )  # fmt: skip
    res["recall"] = await timed(
        lambda i: tenant.recall(RecallQuery(text=queries[i % len(queries)], k=10)), reps
    )
    res["recall_entity"] = await timed(
        lambda i: tenant.recall(RecallQuery(text=queries[i], entities=[PEOPLE[i % 10]], k=10)),
        reps,
    )
    ws = f"bench-ws-{tag}"
    await tenant.open_working_set(WorkingSetOpen(task_id=ws, goal="Ayla İzmir taşınma"))
    r = await tenant.recall(RecallQuery(text="Ayla İzmir", k=50))
    ids = [m.id for m in r.memories]
    res["ws_add"] = await timed(
        lambda i: tenant.add_to_working_set(
            ws, WorkingSetAdd(memory_id=ids[i % len(ids)], score=rng.random())
            if i % 3 else WorkingSetAdd(inline_text=f"not {i}", pinned=i % 30 == 0)),
        reps,
    )  # fmt: skip
    res["ws_get"] = await timed(lambda i: tenant.get_working_set(ws), reps)
    res["rehydrate"] = await timed(
        lambda i: tenant.rehydrate(RehydrateRequest(task_id=ws, token_budget=4000)),
        max(20, reps // 3),
    )
    return {
        k: {"n": len(v), "p50": round(statistics.median(v), 1), "p95": round(pct(v, 95), 1),
            "max": round(max(v), 1)}
        for k, v in res.items()
    }  # fmt: skip


async def explain(tenant) -> dict:
    """Row counts and size; query plans come from scripts/bench_100k_explain.py."""
    async with tenant.pool.connection() as conn:
        out = {}
        for t in ("memories", "facts", "entities"):
            cur = await conn.execute(f"SELECT count(*) FROM {t}")
            out[t] = (await cur.fetchone())[0]
        cur = await conn.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
        out["db_size"] = (await cur.fetchone())[0]
        return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--reps", type=int, default=100)
    ap.add_argument("--prefix", default=f"archive_t_bench{uuid.uuid4().hex[:6]}")
    ap.add_argument("--out", required=True)
    ap.add_argument("--reuse", action="store_true", help="measure an already loaded tenant")
    a = ap.parse_args()
    rng = random.Random(21)
    settings = Settings(db_prefix=a.prefix, workers=0)
    emb = FakeEmbedder(dim=384)
    archive = await Archive.connect(settings, embedder=emb)
    try:
        tenant = await archive.for_person("bench-person")
        t0 = time.perf_counter()
        counts = await explain(tenant)
        if a.reuse and counts["memories"] >= a.n:
            load_s = None
        else:
            await seed_pipeline(tenant, 60)
            await bulk_load(tenant, emb, a.n, rng)
            load_s = round(time.perf_counter() - t0, 1)
            counts = await explain(tenant)
        print("counts", counts, flush=True)
        tag = uuid.uuid4().hex[:6]
        lat = await measure(tenant, random.Random(23), a.reps, tag)
        await drain(tenant)
        out = {"n_target": a.n, "counts": counts, "load_s": load_s, "reused": load_s is None,
               "embedder": emb.embedder_id, "prefix": a.prefix, "latency_ms": lat,
               "measured_at": datetime.now(UTC).isoformat()}  # fmt: skip
        Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))  # noqa: ASYNC240
        print(json.dumps(out, indent=2, ensure_ascii=False))
    finally:
        await archive.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
