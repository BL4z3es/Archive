#!/usr/bin/env python3
"""T-119: diagnose where Archive v5's remaining evidence misses come from.

For LongMemEval dev and LoCoMo dev, at windows 4096/8192/16384/32768,
model2vec, condition limbo_v4:
1. Classify every gold node NOT loaded: (a) never in Limbo's candidate pool
   (scored candidates + v2 backfill), (b) in pool but ranked below what fit,
   (c) excluded by min_score.
2. For misses of type (b): rank, score vs last packed score, token cost.
3. For misses of type (a): cosine to query, BM25 rank, lexical overlap,
   hop distance from nearest seed, role (user/assistant), split part, session
   time distance to question.
4. Per question type: which miss kinds dominate.
5. Two upper bounds: (i) oracle ranking with same pool/budget; (ii) zero
   header/relation overhead packing with existing score order.
6. 10 concrete miss examples (question, gold excerpt, why missed).

Runs single-process, one world at a time, writes CSV incrementally.
Verifies recall against evals.run.
"""

from __future__ import annotations

import argparse
import csv
import gc
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from archive.casefold import tokens
from archive.context.assembler import frame_tokens
from archive.context.budget import compute_budget, profile_for_window
from archive.context.render import node_relations, render_node
from archive.embed import get_embedder
from archive.limbo.limbo import LOADABLE
from archive.tokens import DEFAULT_COUNTER
from evals.bench.stm_text import render_stm
from evals.conditions import make
from evals.metrics import score_load
from evals.run import blind, build_store
from evals.suites import load_worlds

# ----------------------- constants & helpers -----------------------

WINDOWS = (4096, 8192, 16384, 32768)
EMBEDDER_NAME = "model2vec"
CONDITION = "limbo_v4"
SPLIT = "dev"
MAX_RELATIONS = 4

# BM25 parameters (standard)
BM25_K1 = 1.2
BM25_B = 0.75

# Output
REPORT_DIR = Path("evals/reports")


@dataclass
class MissRow:
    """One gold node's miss analysis."""

    suite: str
    window: int
    question_id: str
    question_type: str
    gold_id: str
    status: str  # hit, pool_rank, min_score, no_pool
    rank: int | None = None
    score: float | None = None
    last_packed_score: float | None = None
    tokens: int | None = None
    cosine_to_query: float | None = None
    bm25_rank: int | None = None
    lexical_overlap: float | None = None
    hop_distance: int | None = None
    role: str | None = None
    is_split_part: bool = False
    time_distance_days: float | None = None
    gold_text: str = ""


@dataclass
class PerTaskState:
    """Accumulators for one task across windows."""

    task_id: str
    question_type: str
    gold: frozenset[str]
    gold_tags: dict[str, frozenset[str]]
    question_text: str
    question_date: datetime | None
    node_role: dict[str, str]  # gold_id -> role
    node_time: dict[str, datetime]  # gold_id -> occurred_at
    bm25_ranks: dict[str, int]  # gold_id -> BM25 rank
    query_vec: np.ndarray  # task query embedding
    store_nodes: dict[str, tuple]  # id -> (kind, label, text, lang)


def compute_bm25_ranks(store, loadable_ids: list[str], query_text: str) -> dict[str, int]:
    """Return {node_id: rank} for BM25 over loadable nodes."""
    q_terms = tokens(query_text)
    if not q_terms:
        return {}
    # Build postings & doc lengths
    n = len(loadable_ids)
    dl = {}
    postings: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for nid in loadable_ids:
        node = store.get_node(nid)
        if node is None:
            continue
        text = f"{node.label} {node.text}"
        toks = tokens(text)
        c = Counter(toks)
        dl[nid] = sum(c.values()) or 1
        for t, cnt in c.items():
            postings[t].append((nid, cnt))
    avg_dl = sum(dl.values()) / max(1, n)
    # Score
    scores: dict[str, float] = defaultdict(float)
    q_term_set = set(q_terms)
    for t in q_term_set:
        plist = postings.get(t, [])
        df = len(plist)
        if df == 0:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for nid, cnt in plist:
            denom = cnt + BM25_K1 * (1 - BM25_B + BM25_B * dl[nid] / avg_dl)
            scores[nid] += idf * cnt * (BM25_K1 + 1) / denom
    # Rank
    ranked = sorted(scores, key=lambda i: (-scores[i], i))
    return {nid: i + 1 for i, nid in enumerate(ranked)}


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))


def hop_distance(store, seed_ids: set[str], target: str, max_hops: int = 6) -> int | None:
    """Undirected BFS from seeds to target. Returns hops or None if unreachable."""
    if target in seed_ids:
        return 0
    visited = set(seed_ids)
    frontier = list(seed_ids)
    for h in range(1, max_hops + 1):
        next_frontier = []
        for u in frontier:
            for e in store.edges_of(u, "both"):
                v = e.dst if e.src == u else e.src
                if v not in visited:
                    if v == target:
                        return h
                    visited.add(v)
                    next_frontier.append(v)
        frontier = next_frontier
        if not frontier:
            break
    return None


def render_text_only(node) -> str:
    """Minimal render: just text (or label), no header, no relations."""
    return node.text if node.text else node.label


def runner_recall_from_csv(csv_path: str | Path, window: int) -> float | None:
    """Macro recall (mean over tasks) for a window, from an evals.run CSV."""
    per_task: dict[tuple[str, str], list[float]] = defaultdict(list)
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if int(row["window"]) != int(window):
                    continue
                rec = row.get("recall")
                if rec not in (None, "", "None"):
                    per_task[(row["world"], row["task"])].append(float(rec))
    except FileNotFoundError:
        print(f"WARNING: runner CSV {csv_path} not found")
        return None
    if not per_task:
        return None
    return sum(sum(v) / len(v) for v in per_task.values()) / len(per_task)


def parse_question_date(instruction: str) -> datetime | None:
    """Extract 'Question date: YYYY/MM/DD ...' from instruction."""
    for line in instruction.split("\n"):
        if line.strip().startswith("Question date:"):
            date_str = line.split(":", 1)[1].strip()
            for fmt in ("%Y/%m/%d (%a) %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
                try:
                    return datetime.strptime(date_str, fmt).replace(tzinfo=UTC)
                except ValueError:
                    continue
    return None


# ----------------------- main analysis -----------------------


def analyze_world(
    world,
    embedder,
    window: int,
    csv_writer,
    examples: list[MissRow],
    condition: str = CONDITION,
) -> tuple[int, int, float, float, float, float, list, dict]:
    """Process one world, write per-gold rows.
    Returns (total_gold, total_hits, oracle_recall, zero_recall, recall,
    full_support, task_results, type_status_counts) where task_results is
    [(task_id, recall, full_support), ...] and type_status_counts maps
    (question_type, status) -> count."""
    # Build store
    vectors = embedder.embed([n.embed_text() for n in world.nodes])
    store = build_store(world, embedder, vectors, "memory")
    counter = DEFAULT_COUNTER

    # Condition
    cond = make(condition)
    cond.setup(world, store, embedder, counter)

    # Loadable node ids
    loadable = store.node_ids(kinds=LOADABLE)

    total_gold = 0
    total_hits = 0
    total_full = 0
    tasks_done = 0
    task_results: list[tuple[str, float, float]] = []
    type_status_counts: dict[tuple[str, str], int] = defaultdict(int)

    # For oracle/zero-overhead bounds
    oracle_gold_hits = 0
    oracle_gold_total = 0
    zero_overhead_gold_hits = 0
    zero_overhead_gold_total = 0

    for bt in world.tasks:
        tasks_done += 1
        given = blind(bt)
        stm_text = render_stm(bt, None)
        profile = profile_for_window(window)
        budget = compute_budget(profile, frame_tokens(stm_text, counter)).limbo_tokens

        # Run the actual load
        res = cond.load(given, None, stm_text, budget)

        # Score
        m = score_load(res.node_ids, bt.gold, bt.gold_tags, None)
        recall = m.get("recall", 0.0) or 0.0
        full = m.get("full_support", 0.0) or 0.0
        total_hits += int(len(bt.gold) * recall)
        total_gold += len(bt.gold)
        total_full += full
        task_results.append((bt.task.id, recall, full))

        # Reconstruct candidate pool exactly as Limbo does
        stm = cond.stm
        # STM is already in correct state after cond.load
        cands = cond.limbo.candidates(stm, budget)
        config = cond.config
        min_score = config.min_score
        if config.relevance_floor > 0 and cands:
            min_score = max(min_score, config.relevance_floor * cands[0].score)
        kept = {e.node_id: e for e in cands if e.score >= min_score}
        pins = [p for p in cond.limbo.pinned if store.get_node(p) is not None]
        order = pins + [n for n in kept if n not in pins]
        if config.mmr_lambda > 0:
            order = pins + cond.limbo._mmr([n for n in order if n not in pins], kept)
        prefer = set(kept) | set(pins)
        use_backfill = config.backfill_k > 0 and config.relevance_floor <= 0
        backfill = cond.limbo._backfill(stm, set(order)) if use_backfill else []
        full_order = order + backfill

        loaded_set = set(res.node_ids)
        pool_set = set(full_order)

        # Query vector for cosine
        task_query = f"{bt.task.title}\n{bt.task.instruction}".strip()
        query_vec = embedder.embed([task_query])[0]

        # BM25 ranks (compute once per task)
        bm25_ranks = compute_bm25_ranks(store, loadable, task_query)

        # Seeds for hop distance (same kNN seeds as Limbo._score: embed the query text)
        seed_ids = set(cond.limbo._refs(stm))
        queries = cond.limbo._queries(stm)
        for _, q_text, _w in queries:
            for hit in store.knn(
                embedder.embed([q_text])[0], cond.limbo._seed_k(budget), kinds=LOADABLE
            ):
                seed_ids.add(hit.id)
        if config.use_text:
            focus = stm.focused()
            text = queries[0][1] + (f" {focus.text}" if focus else "")
            hits = store.text_search(text, config.text_seed_k, kinds=LOADABLE)
            if hits and hits[0].score > 0:
                for hit in hits:
                    seed_ids.add(hit.id)

        # Question date
        q_date = parse_question_date(bt.task.instruction)

        # Node metadata
        node_role = {}
        node_time = {}
        for ep in world.episodes:
            for nid in ep.mentions:
                if nid not in node_role:
                    node_role[nid] = ep.role
                if nid not in node_time:
                    node_time[nid] = ep.occurred_at

        # Question type
        q_type = bt.meta.get("question_type", bt.meta.get("category", "unknown"))

        # Process each gold node
        for gold_id in bt.gold:
            gold_text = ""
            node = store.get_node(gold_id)
            if node:
                gold_text = (node.text or node.label)[:200]

            is_hit = gold_id in loaded_set
            status = "hit"

            # Classify misses
            rank = None
            score = None
            last_packed_score = None
            tkns = None
            cos_q = None
            bm25_r = None
            lex_overlap = None
            hop_dist = None
            role = node_role.get(gold_id)
            is_part = "#p" in gold_id
            time_dist = None

            if is_hit:
                pass  # all None
            elif gold_id not in {e.node_id for e in cands} and gold_id not in backfill:
                status = "no_pool"
            elif gold_id in {e.node_id for e in cands}:
                c = next(e for e in cands if e.node_id == gold_id)
                if c.score < min_score and gold_id not in backfill:
                    status = "min_score"
                else:
                    status = "pool_rank"
            else:  # in backfill but not in cands (backfill excludes order, so rare)
                status = "pool_rank"

            # Diagnostics for misses
            if status == "pool_rank":
                try:
                    rank = full_order.index(gold_id) + 1
                except ValueError:
                    rank = -1
                score = (
                    kept[gold_id].score
                    if gold_id in kept
                    else (0.0 if gold_id in backfill else None)
                )
                # Last packed score
                if res.node_ids:
                    last_loaded = res.node_ids[-1]
                    last_entry = next((e for e in cands if e.node_id == last_loaded), None)
                    last_packed_score = last_entry.score if last_entry else 0.0
                # Token cost
                if node:
                    block = render_node(
                        node,
                        node_relations(store, gold_id, MAX_RELATIONS, prefer),
                        None,
                    )
                    tkns = counter.count(block + "\n")
                # Cosine
                if node and node.text:
                    gold_vec = store.get_vector(gold_id)
                    if gold_vec is not None:
                        cos_q = cosine(query_vec, gold_vec)
            elif status == "no_pool":
                # Cosine
                if node and node.text:
                    gold_vec = store.get_vector(gold_id)
                    if gold_vec is not None:
                        cos_q = cosine(query_vec, gold_vec)
                # BM25 rank
                bm25_r = bm25_ranks.get(gold_id)
                # Lexical overlap
                q_toks = set(tokens(task_query))
                if node and node.text:
                    g_toks = set(tokens(node.text))
                    if q_toks and g_toks:
                        lex_overlap = len(q_toks & g_toks) / len(q_toks | g_toks)
                # Hop distance
                hop_dist = hop_distance(store, seed_ids, gold_id)
                # Time distance
                if q_date and gold_id in node_time:
                    time_dist = abs((node_time[gold_id] - q_date).total_seconds()) / 86400.0

            # Record row
            type_status_counts[(q_type, status)] += 1
            row = MissRow(
                suite=world.suite,
                window=window,
                question_id=bt.task.id,
                question_type=q_type,
                gold_id=gold_id,
                status=status,
                rank=rank,
                score=score,
                last_packed_score=last_packed_score,
                tokens=tkns,
                cosine_to_query=cos_q,
                bm25_rank=bm25_r,
                lexical_overlap=lex_overlap,
                hop_distance=hop_dist,
                role=role,
                is_split_part=is_part,
                time_distance_days=time_dist,
                gold_text=gold_text,
            )
            csv_writer.writerow(
                [
                    row.suite,
                    row.window,
                    row.question_id,
                    row.question_type,
                    row.gold_id,
                    row.status,
                    row.rank,
                    row.score,
                    row.last_packed_score,
                    row.tokens,
                    row.cosine_to_query,
                    row.bm25_rank,
                    row.lexical_overlap,
                    row.hop_distance,
                    row.role,
                    row.is_split_part,
                    row.time_distance_days,
                    row.gold_text,
                ]
            )

            # Collect examples
            if status != "hit" and len(examples) < 10:
                examples.append(row)

        # Upper bound 1: Oracle ordering (gold first, then rest, same budget, standard render)
        gold_in_pool = [g for g in bt.gold if g in pool_set]
        non_gold_in_pool = [n for n in full_order if n not in bt.gold]
        oracle_order = gold_in_pool + non_gold_in_pool

        # Pack oracle order
        oracle_loaded = set()
        used = 0
        for nid in oracle_order:
            nd = store.get_node(nid)
            if nd is None:
                continue
            ref = None  # no aliases committed in simulation
            block = render_node(nd, node_relations(store, nid, MAX_RELATIONS, prefer), ref)
            tok = counter.count(block + "\n")
            if used + tok > budget:
                continue
            used += tok
            oracle_loaded.add(nid)

        oracle_hits = len(bt.gold & oracle_loaded)
        oracle_gold_hits += oracle_hits
        oracle_gold_total += len(bt.gold)

        # Upper bound 2: Zero overhead (existing order, text-only render)
        zero_loaded = set()
        used = 0
        for nid in full_order:
            nd = store.get_node(nid)
            if nd is None:
                continue
            block = render_text_only(nd) + "\n"
            tok = counter.count(block)
            if used + tok > budget:
                continue
            used += tok
            zero_loaded.add(nid)

        zero_hits = len(bt.gold & zero_loaded)
        zero_overhead_gold_hits += zero_hits
        zero_overhead_gold_total += len(bt.gold)

    store.close()
    del store, cond
    gc.collect()

    recall = total_hits / total_gold if total_gold else 0.0
    full_support = total_full / tasks_done if tasks_done else 0.0
    oracle_recall = oracle_gold_hits / oracle_gold_total if oracle_gold_total else 0.0
    zero_recall = (
        zero_overhead_gold_hits / zero_overhead_gold_total if zero_overhead_gold_total else 0.0
    )

    return (
        total_gold,
        total_hits,
        oracle_recall,
        zero_recall,
        recall,
        full_support,
        task_results,
        dict(type_status_counts),
    )


def run_suite(
    suite: str,
    windows: list[int],
    tag: str = "",
    limit: int | None = None,
    split: str = SPLIT,
    embedder_name: str = EMBEDDER_NAME,
    condition: str = CONDITION,
    runner_csv: str | None = None,
):
    """Run diagnosis for one suite."""
    embedder = get_embedder(embedder_name)

    ts = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S")
    sha = "nogit"
    try:
        import subprocess

        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        sha = out.stdout.strip()
    except Exception:
        pass
    stem = f"{ts}-{sha}-{suite}-{split}-{embedder_name}-{condition}{'-' + tag if tag else ''}"
    csv_path = REPORT_DIR / f"{stem}.csv"
    md_path = REPORT_DIR / f"{stem}.md"

    csv_path.parent.mkdir(parents=True, exist_ok=True)

    # CSV header
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "suite",
                "window",
                "question_id",
                "question_type",
                "gold_id",
                "status",
                "rank",
                "score",
                "last_packed_score",
                "tokens",
                "cosine_to_query",
                "bm25_rank",
                "lexical_overlap",
                "hop_distance",
                "role",
                "is_split_part",
                "time_distance_days",
                "gold_text",
            ]
        )

    # Summary accumulators
    window_stats = {
        w: {"gold": 0, "hits": 0, "oracle": 0.0, "zero": 0.0, "recall": 0.0, "full": 0.0}
        for w in windows
    }
    # (window, question_type, status) -> count
    miss_counts: dict[tuple[int, str, str], int] = defaultdict(int)
    examples: list[MissRow] = []

    for window in windows:
        print(f"[{suite}] Window {window}...")
        world_iter = load_worlds(suite, split=split, limit=limit)

        total_gold = 0
        total_hits = 0
        total_oracle = 0.0
        total_zero = 0.0
        all_task_results: list[tuple[str, float, float]] = []
        world_count = 0

        for world_count, world in enumerate(world_iter, start=1):
            if world_count % 10 == 0:
                print(f"  world {world_count}...")

            with csv_path.open("a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                g, h, o, z, _r, _fl, tr, tsc = analyze_world(
                    world, embedder, window, writer, examples, condition
                )

            total_gold += g
            total_hits += h
            total_oracle += o * g
            total_zero += z * g
            all_task_results.extend(tr)
            for (q_type, status), cnt in tsc.items():
                miss_counts[(window, q_type, status)] += cnt

            # Free memory aggressively
            del world, g, h, o, z, _r, _fl, tr, tsc
            gc.collect()

        # Macro recall/full_support over tasks (matches evals.run)
        macro_recall = (
            sum(t[1] for t in all_task_results) / len(all_task_results) if all_task_results else 0.0
        )
        macro_full = (
            sum(t[2] for t in all_task_results) / len(all_task_results) if all_task_results else 0.0
        )

        # Weighted averages
        window_stats[window]["gold"] = total_gold
        window_stats[window]["hits"] = total_hits
        window_stats[window]["oracle"] = total_oracle / total_gold if total_gold else 0.0
        window_stats[window]["zero"] = total_zero / total_gold if total_gold else 0.0
        window_stats[window]["recall"] = macro_recall
        window_stats[window]["full"] = macro_full

        # Cross-check: read the runner CSV if given, compute macro recall per window
        if runner_csv:
            runner_recall = runner_recall_from_csv(runner_csv, window)
            if runner_recall is not None:
                window_stats[window]["runner_recall"] = runner_recall
                diff = abs(window_stats[window]["recall"] - runner_recall)
                print(f"  runner recall={runner_recall:.4f}, diff={diff:.4f}")
                if diff > 0.005:
                    print(f"  WARNING: recall differs from runner by {diff:.4f}")

        print(
            f"  recall={window_stats[window]['recall']:.3f}, "
            f"full={window_stats[window]['full']:.3f}, "
            f"oracle={window_stats[window]['oracle']:.3f}, "
            f"zero_overhead={window_stats[window]['zero']:.3f}"
        )

    # Write markdown report
    with md_path.open("w", encoding="utf-8") as f:
        f.write(f"# Miss Anatomy: {suite} {split} {embedder_name} {condition}\n\n")
        f.write(f"Git: {sha}\n")
        f.write(f"Windows: {windows}\n\n")

        # Table 1: Recall & bounds (with runner cross-check)
        f.write("## Recall & Upper Bounds per Window\n\n")
        header = (
            "| Window | Gold | Loaded | Recall (mine) | Runner Recall | Δ | "
            "Full Support | Oracle Recall | Zero-Overhead Recall |"
        )
        f.write(header + "\n")
        f.write("|---|---:|---:|---:|---:|---:|---:|---:|---:|\n")
        for w in windows:
            s = window_stats[w]
            runner_recall = s.get("runner_recall", None)
            if runner_recall is not None:
                delta = s["recall"] - runner_recall
                delta_str = f"{delta:+.3f}"
                runner_str = f"{runner_recall:.3f}"
            else:
                delta_str = "n/a"
                runner_str = "n/a"
            line = (
                f"| {w} | {s['gold']} | {s['hits']} | {s['recall']:.3f} | "
                f"{runner_str} | {delta_str} | {s['full']:.3f} | "
                f"{s['oracle']:.3f} | {s['zero']:.3f} |"
            )
            f.write(line + "\n")
        f.write("\n")

        # Table 2: Miss classification shares per window
        f.write("## Miss Classification per Window\n\n")
        f.write("| Window | hit | pool_rank | no_pool | min_score | total |\n")
        f.write("|---|---:|---:|---:|---:|---:|\n")
        for w in windows:
            counts = Counter()
            for (ww, _qt, st), cnt in miss_counts.items():
                if ww == w:
                    counts[st] += cnt
            total = sum(counts.values())
            line = (
                f"| {w} | {counts['hit']} | {counts['pool_rank']} | "
                f"{counts['no_pool']} | {counts['min_score']} | {total} |"
            )
            f.write(line + "\n")
        f.write("\n")

        # Table 3: misses by question type per window (share of misses of each kind)
        f.write("## Miss Kind Share by Question Type\n\n")
        f.write("Miss counts (pool_rank / no_pool / min_score), per question type.\n\n")
        q_types = sorted({qt for (_w, qt, _s) in miss_counts})
        f.write("| Window | Question type | misses | pool_rank | no_pool | min_score |\n")
        f.write("|---|---|---:|---:|---:|---:|\n")
        for w in windows:
            for qt in q_types:
                c = Counter(
                    {st: n for (ww, q, st), n in miss_counts.items() if ww == w and q == qt}
                )
                total = sum(c.values())
                if total == 0:
                    continue
                line = (
                    f"| {w} | {qt} | {total} | {c['pool_rank']} | "
                    f"{c['no_pool']} | {c['min_score']} |"
                )
                f.write(line + "\n")
        f.write("\n")

        # 10 Examples
        f.write("## 10 Concrete Miss Examples\n\n")

        def _fmt(v, fmt="{:.4f}"):
            return fmt.format(v) if v is not None else "n/a"

        for i, ex in enumerate(examples[:10], 1):
            f.write(f"### Example {i}\n")
            f.write(f"- **Question**: {ex.question_id} ({ex.question_type})\n")
            f.write(f"- **Gold node**: {ex.gold_id}\n")
            f.write(f"- **Status**: {ex.status}\n")
            f.write(f"- **Gold text**: {ex.gold_text}\n")
            if ex.status == "pool_rank":
                f.write(f"- **Rank in pool**: {ex.rank}\n")
                f.write(f"- **Score**: {_fmt(ex.score)}\n")
                f.write(f"- **Last packed score**: {_fmt(ex.last_packed_score)}\n")
                f.write(f"- **Token cost**: {ex.tokens}\n")
            elif ex.status == "no_pool":
                f.write(f"- **Cosine to query**: {_fmt(ex.cosine_to_query)}\n")
                f.write(f"- **BM25 rank**: {ex.bm25_rank}\n")
                f.write(f"- **Lexical overlap**: {_fmt(ex.lexical_overlap, '{:.3f}')}\n")
                f.write(f"- **Hop distance from seeds**: {ex.hop_distance}\n")
                f.write(f"- **Role**: {ex.role}\n")
                f.write(f"- **Split part**: {ex.is_split_part}\n")
                f.write(f"- **Time distance (days)**: {_fmt(ex.time_distance_days, '{:.1f}')}\n")
            f.write("\n")

        f.write("\n## Conclusion\n\n")
        f.write(
            "The remaining misses are mostly **X**; methods of kind **Y** "
            "could recover at most **Z** points.\n"
        )

    print(f"Wrote {csv_path} and {md_path}")
    return window_stats, md_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=["longmemeval", "locomo"], required=True)
    parser.add_argument("--split", default=SPLIT)
    parser.add_argument("--windows", default=",".join(map(str, WINDOWS)))
    parser.add_argument("--embedder", default=EMBEDDER_NAME)
    parser.add_argument("--condition", default=CONDITION)
    parser.add_argument("--tag", default="")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of worlds (debug)")
    parser.add_argument(
        "--runner-csv", default=None, help="evals.run CSV to compare recall against"
    )
    args = parser.parse_args()

    windows = [int(w) for w in args.windows.split(",")]
    run_suite(
        args.suite,
        windows,
        tag=args.tag,
        limit=args.limit,
        split=args.split,
        embedder_name=args.embedder,
        condition=args.condition,
        runner_csv=args.runner_csv,
    )


if __name__ == "__main__":
    main()
