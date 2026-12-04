"""Limbo: task-scoped swap memory, preloaded from the long-term graph.

Implements context/ARCHITECTURE.md §2 exactly:
  2.1 queries from STM (task, focused step, open steps)
  2.2 candidate score = w_sim*sim + w_graph*act + w_text*txt + ref
  2.3 seeds (refs, kNN, full text), spreading activation over edges with
      1/sqrt(degree) damping (a fan-effect analogue), embedding expansion
  2.4 first-fit greedy packing into the token budget, pins first
  2.5 preload clears; refocus keeps pins; access is logged
Deterministic: every set is iterated sorted, ties broken by node id.
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import numpy as np

from archive.context.render import node_relations, render_node
from archive.contracts import (
    AccessReason,
    Embedder,
    LimboConfig,
    LimboEntry,
    LongTermStore,
    NodeKind,
    PreloadReport,
    StepStatus,
    TokenCounter,
)
from archive.errors import EmbedderMismatch, NoActiveTask, NotFound
from archive.limbo.conjunctions import split_and
from archive.limbo.when import node_time, time_windows
from archive.stm import ShortTermMemory
from archive.tokens import DEFAULT_COUNTER, CharTokenCounter

OPEN = (StepStatus.TODO, StepStatus.DOING, StepStatus.BLOCKED)
MAX_STEP_QUERIES = 5
STEP_WEIGHT = 0.5
# Archived TASK nodes are history: reachable through tools, never preloaded,
# seeded or traversed (they link to everything a past task used).
LOADABLE = tuple(k for k in NodeKind if k != NodeKind.TASK)
RELATION_MODES = ("auto", "always", "never")  # LimboConfig.relations (ADR-0013)
MAX_RELATIONS = 4
ID_MODES = ("short", "full")  # LimboConfig.ids (ADR-0014)


@dataclass
class _Scores:
    sim: dict[str, float] = field(default_factory=dict)
    txt: dict[str, float] = field(default_factory=dict)
    ref: set[str] = field(default_factory=set)
    act: dict[str, float] = field(default_factory=dict)
    hops: dict[str, int] = field(default_factory=dict)
    reasons: dict[str, list[str]] = field(default_factory=dict)

    def bump(self, node_id: str, a: float, reason: str, hops: int) -> bool:
        if a <= self.act.get(node_id, 0.0):
            return False
        self.act[node_id] = a
        self.reasons.setdefault(node_id, []).append(reason)
        self.hops.setdefault(node_id, hops)
        return True


class Limbo:
    def __init__(
        self,
        store: LongTermStore,
        embedder: Embedder,
        counter: TokenCounter = DEFAULT_COUNTER,
        config: LimboConfig | None = None,
    ) -> None:
        if store.embedder_id != embedder.embedder_id:
            raise EmbedderMismatch(f"store {store.embedder_id} vs embedder {embedder.embedder_id}")
        self.store = store
        self.embedder = embedder
        self.counter = counter
        self.config = config or LimboConfig()
        if self.config.ids not in ID_MODES:
            raise ValueError(f"LimboConfig.ids must be one of {ID_MODES}, not {self.config.ids!r}")
        if self.config.relations not in RELATION_MODES:
            raise ValueError(
                f"LimboConfig.relations must be one of {RELATION_MODES}, "
                f"not {self.config.relations!r}"
            )
        self.clear()

    # ---------------------------------------------------------- properties
    @property
    def entries(self) -> tuple[LimboEntry, ...]:
        return tuple(self._entries)

    @property
    def node_ids(self) -> tuple[str, ...]:
        return tuple(e.node_id for e in self._entries)

    @property
    def used_tokens(self) -> int:
        return sum(e.tokens for e in self._entries)

    @property
    def task_id(self) -> str | None:
        return self._task_id

    @property
    def pinned(self) -> tuple[str, ...]:
        return tuple(self._pins)

    def render(self) -> str:
        return "\n".join(self._blocks[e.node_id] for e in self._entries)

    # ----------------------------------------------------------- lifecycle
    def clear(self) -> None:
        self._entries: list[LimboEntry] = []
        self._blocks: dict[str, str] = {}
        self._pins: list[str] = []
        self._aliases: dict[str, str] = {}  # node id -> "#n" (ADR-0014), per task
        self._by_alias: dict[str, str] = {}
        self._task_id: str | None = None
        self._last_stm: ShortTermMemory | None = None
        self._last_budget = 0

    def preload(self, stm: ShortTermMemory, budget_tokens: int) -> PreloadReport:
        if stm.task is None:
            raise NoActiveTask("preload needs a task")
        self.clear()
        self._task_id = stm.task.id
        return self._pack(stm, budget_tokens, refocus=False)

    def refocus(self, stm: ShortTermMemory, budget_tokens: int) -> PreloadReport:
        if stm.task is None:
            raise NoActiveTask("refocus needs a task")
        if stm.task.id != self._task_id:  # a task change always clears (R5)
            return self.preload(stm, budget_tokens)
        return self._pack(stm, budget_tokens, refocus=True)

    def pin(self, node_id: str) -> PreloadReport:
        node_id = self.resolve(node_id)
        if self.store.get_node(node_id) is None:
            raise NotFound(node_id)
        if self._last_stm is None:
            raise NoActiveTask("pin needs a preloaded task")
        if node_id not in self._pins:
            self._pins.append(node_id)
        return self._pack(self._last_stm, self._last_budget, refocus=True)

    def resolve(self, ref: str) -> str:
        """Node id for a short reference ("#3" or "3") given in this task, else `ref`."""
        key = ref.strip()
        key = key if key.startswith("#") else f"#{key}"
        return self._by_alias.get(key, ref)

    def _ref(self, node_id: str) -> str | None:
        """Header reference: the node's short alias (existing or next free), or
        None for full ids. A new alias is committed only when the node is packed."""
        if self.config.ids != "short":
            return None
        return self._aliases.get(node_id) or f"#{len(self._aliases) + 1}"

    def unpin(self, node_id: str) -> None:
        if node_id in self._pins:
            self._pins.remove(node_id)

    # ------------------------------------------------------------- scoring
    def _queries(self, stm: ShortTermMemory) -> list[tuple[str, str, float]]:
        task = stm.task
        out = [("task", f"{task.title}\n{task.instruction}".strip(), 1.0)]
        if self.config.w_items > 0:
            out.extend(("item", v, self.config.w_items) for v in split_and(task.title))
        focus = stm.focused()
        if focus is not None:
            out.append(("focus", focus.text, self.config.focus_boost))
        others = [s for s in stm.open_steps() if focus is None or s.id != focus.id]
        out.extend(("step", s.text, STEP_WEIGHT) for s in others[:MAX_STEP_QUERIES])
        return out

    def _refs(self, stm: ShortTermMemory) -> list[str]:
        ids = list(stm.task.refs)
        for s in stm.open_steps():
            ids.extend(s.refs)
        return sorted({i for i in ids if self._loadable(i)})

    def _loadable(self, node_id: str) -> bool:
        if node_id not in self._kinds:
            node = self.store.get_node(node_id)
            self._kinds[node_id] = node is not None and node.kind != NodeKind.TASK
        return self._kinds[node_id]

    def _vector(self, cache: dict[str, np.ndarray | None], node_id: str) -> np.ndarray | None:
        if node_id not in cache:
            cache[node_id] = self.store.get_vector(node_id)
        return cache[node_id]

    def _sim(self, sc: _Scores, qv: np.ndarray, qw: np.ndarray, cache: dict, ids) -> None:
        for nid in ids:
            if nid in sc.sim:
                continue
            v = self._vector(cache, nid)
            sc.sim[nid] = 0.0 if v is None else float(np.max(qw * np.maximum(0.0, qv @ v)))

    def _total(self, sc: _Scores, nid: str) -> float:
        c = self.config
        return (
            c.w_sim * sc.sim.get(nid, 0.0)
            + c.w_graph * sc.act.get(nid, 0.0)
            + c.w_text * sc.txt.get(nid, 0.0)
            + (1.0 if nid in sc.ref else 0.0)
        )

    def _seed_k(self, budget: int | None) -> int:
        c = self.config
        if c.seed_tokens > 0 and budget is not None:
            return max(c.seed_k, int(budget) // c.seed_tokens)
        return c.seed_k

    def _score(self, stm: ShortTermMemory, budget: int | None = None) -> _Scores:
        c = self.config
        sc = _Scores()
        self._kinds: dict[str, bool] = {}
        queries = self._queries(stm)
        qv = self.embedder.embed([q[1] for q in queries])
        qw = np.array([q[2] for q in queries], dtype=np.float32)
        cache: dict[str, np.ndarray | None] = {}

        # 2.3.1 seeds
        for nid in self._refs(stm):
            sc.ref.add(nid)
            sc.bump(nid, 1.0, "ref", 0)
        for (name, _, w), q in zip(queries, qv, strict=True):
            for hit in self.store.knn(q, self._seed_k(budget), kinds=LOADABLE):
                sc.bump(hit.id, w * max(0.0, hit.score), f"knn:{name}", 0)
        if c.time_seed_k > 0 and stm.task.created_at is not None:
            self._time_seeds(sc, stm, qv, qw, cache, budget)
        if c.use_text:
            focus = stm.focused()
            text = queries[0][1] + (f" {focus.text}" if focus is not None else "")
            hits = self.store.text_search(text, c.text_seed_k, kinds=LOADABLE)
            if hits and hits[0].score > 0:
                top = hits[0].score
                for hit in hits:
                    sc.txt[hit.id] = hit.score / top
                    sc.bump(hit.id, sc.txt[hit.id], "text", 0)

        # 2.3.2 spreading activation over edges
        if c.use_graph:
            frontier = sorted(sc.act)
            for h in range(1, c.max_hops + 1):
                changed: set[str] = set()
                for u in frontier:
                    damp = c.hop_decay / math.sqrt(max(1, self.store.degree(u)))
                    for e in self.store.edges_of(u, "both"):
                        x = e.dst if e.src == u else e.src
                        if not self._loadable(x):
                            continue
                        if sc.bump(x, sc.act[u] * e.weight * damp, f"edge:{e.relation}:{u}", h):
                            changed.add(x)
                frontier = sorted(changed)
                if not frontier:
                    break

        # 2.3.3 embedding expansion around the current best nodes
        self._sim(sc, qv, qw, cache, sorted(sc.act))
        if c.use_expand:
            ranked = sorted(sc.act, key=lambda n: (-self._total(sc, n), n))
            for u in ranked[: c.expand_top]:
                vu = self._vector(cache, u)
                if vu is None:
                    continue
                base = max(sc.act.get(u, 0.0), sc.sim.get(u, 0.0))
                for hit in self.store.knn(vu, c.expand_k, kinds=LOADABLE, exclude=[u]):
                    if hit.score > 0:
                        hops = sc.hops.get(u, 0) + 1
                        sc.bump(hit.id, base * hit.score * c.expand_decay, f"near:{u}", hops)
            self._sim(sc, qv, qw, cache, sorted(sc.act))
        return sc

    def _timeline(self) -> list[tuple]:
        """(time, node id) of every loadable node with attrs["at"]; rebuilt when the
        store grows."""
        n = self.store.count_nodes()
        cached = getattr(self, "_time_index", None)
        if cached is None or cached[0] != n:
            ids = self.store.node_ids(LOADABLE)
            rows = [(node_time(x.attrs), x.id) for x in self.store.get_nodes(ids)]
            self._time_index = (n, sorted((t, i) for t, i in rows if t is not None))
        return self._time_index[1]

    def _time_seeds(self, sc: _Scores, stm: ShortTermMemory, qv, qw, cache: dict,
                    budget: int | None = None) -> None:  # fmt: skip
        wins = time_windows(stm.task.title, stm.task.created_at)
        if not wins:
            return
        ids = sorted({i for t, i in self._timeline() if any(a <= t <= b for a, b in wins)})
        sims = []
        for nid in ids:
            v = self._vector(cache, nid)
            if v is not None:
                sims.append((float(np.max(qw * np.maximum(0.0, qv @ v))), nid))
        sims.sort(key=lambda x: (-x[0], x[1]))
        k = self.config.time_seed_k
        if self.config.time_seed_tokens > 0 and budget is not None:
            k = max(k, int(budget) // self.config.time_seed_tokens)
        for sim, nid in sims[:k]:
            sc.bump(nid, sim + self.config.w_time, "when", 0)

    def candidates(self, stm: ShortTermMemory, budget: int | None = None) -> list[LimboEntry]:
        """All scored candidates, best first, before min_score and packing.
        `tokens` is 0 here: blocks are rendered only when packed. `budget` only
        matters when `seed_tokens` > 0 (v2)."""
        if stm.task is None:
            raise NoActiveTask("candidates needs a task")
        sc = self._score(stm, budget)
        out = [
            LimboEntry(n, self._total(sc, n), 0, tuple(sc.reasons.get(n, ())), sc.hops.get(n, 0))
            for n in sc.act
        ]
        out.sort(key=lambda e: (-e.score, e.node_id))
        return out

    def _backfill(self, stm: ShortTermMemory, exclude: set[str]) -> list[str]:
        """v2: hybrid-search ranking used only to fill budget left after the
        scored candidates (ADR-0011). Lets the loaded amount grow with the window."""
        k = self.config.backfill_k
        queries = self._queries(stm)
        qv = self.embedder.embed([q[1] for q in queries])
        lists = [self.store.knn(q, k, kinds=LOADABLE) for q in qv]
        focus = stm.focused()
        text = queries[0][1] + (f" {focus.text}" if focus is not None else "")
        lists.append(self.store.text_search(text, k, kinds=LOADABLE))
        scores: dict[str, float] = {}
        for ranking in lists:
            for rank, hit in enumerate(ranking, 1):
                scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (60 + rank)
        ranked = sorted(scores, key=lambda i: (-scores[i], i))
        return [i for i in ranked if i not in exclude][:k]

    def _spread_parts(self, order: list[str], kept: dict, pins: set[str]) -> list[str]:
        """Re-rank so that further parts of one record (same attrs["part_of"]) sink.

        Scored candidates: score x part_decay^k, k = parts of the same group ranked
        above. Backfill (unscored): a repeat of an already present group goes last.
        """
        decay = self.config.part_decay
        group: dict[str, str | None] = {}
        for nid in order:
            node = self.store.get_node(nid)
            group[nid] = node.attrs.get("part_of") if node is not None else None
        seen: dict[str, int] = {}

        def bump(nid: str) -> int:
            g = group[nid]
            if g is None:
                return 0
            seen[g] = seen.get(g, 0) + 1
            return seen[g] - 1

        head = [n for n in order if n in pins]
        for n in head:
            bump(n)
        ranked = [n for n in order if n in kept and n not in pins]
        scored = [(-(kept[n].score * decay ** bump(n)), i, n) for i, n in enumerate(ranked)]
        ranked = [n for *_, n in sorted(scored)]
        first: list[str] = []
        later: list[str] = []
        for n in (n for n in order if n not in kept and n not in pins):
            (later if group[n] is not None and seen.get(group[n], 0) else first).append(n)
            bump(n)
        return head + ranked + first + later

    # ------------------------------------------------------------- packing
    def _pack(self, stm: ShortTermMemory, budget: int, *, refocus: bool) -> PreloadReport:
        t0 = time.perf_counter()
        budget = max(0, int(budget))
        cands = self.candidates(stm, budget)
        floor = self.config.min_score
        if self.config.relevance_floor > 0 and cands:  # fill until relevance drops
            floor = max(floor, self.config.relevance_floor * cands[0].score)
        kept = {e.node_id: e for e in cands if e.score >= floor}
        pins = [p for p in self._pins if self.store.get_node(p) is not None]
        # pins may be any kind (the model asked for it explicitly)
        order = pins + [n for n in kept if n not in pins]
        prefer = set(kept) | set(pins)
        use_backfill = self.config.backfill_k > 0 and self.config.relevance_floor <= 0
        backfill = self._backfill(stm, set(order)) if use_backfill else []
        order += backfill
        if self.config.part_decay < 1.0:
            order = self._spread_parts(order, kept, set(pins))

        before = self.node_ids
        entries: list[LimboEntry] = []
        blocks: dict[str, str] = {}
        nodes = {}
        used = 0
        mode = self.config.relations
        # A rendered block is never shorter than its header and text lines, and the
        # char counter is monotone in length, so a node whose bound already overflows
        # is skipped before its relations are fetched. Same result, far fewer renders.
        bound = type(self.counter) is CharTokenCounter  # a subclass may count differently
        for nid in order:
            node = self.store.get_node(nid)
            if node is None:
                continue
            ref = self._ref(nid)
            if mode == "always":
                if bound and used + self.counter.count(render_node(node, (), ref) + "\n") > budget:
                    continue
                rels = node_relations(self.store, nid, MAX_RELATIONS, prefer)
                block = render_node(node, rels, ref)
            else:  # auto, never: nodes first, header and text only
                block = render_node(node, (), ref)
            tokens = self.counter.count(block + "\n")
            if used + tokens > budget:
                continue
            base = kept.get(nid)
            reasons = (("pin",) if nid in pins else ()) + (base.reasons if base else ())
            if base is None and nid not in pins:
                reasons = ("backfill",)
            entries.append(
                LimboEntry(nid, base.score if base else 0.0, tokens, reasons,
                           base.hops if base else 0)
            )  # fmt: skip
            blocks[nid] = block
            nodes[nid] = node
            used += tokens
            if ref is not None and nid not in self._aliases:  # commit the alias
                self._aliases[nid] = ref
                self._by_alias[ref] = nid

        if mode == "auto":  # links only if room: add relations back, in load order
            for i, entry in enumerate(entries):
                if used >= budget:
                    break
                nid = entry.node_id
                rels = node_relations(self.store, nid, MAX_RELATIONS, prefer)
                if not rels:
                    continue
                block = render_node(nodes[nid], rels, self._aliases.get(nid))
                tokens = self.counter.count(block + "\n")
                if used - entry.tokens + tokens > budget:
                    continue
                used += tokens - entry.tokens
                blocks[nid] = block
                entries[i] = replace(entry, tokens=tokens)

        self._entries, self._blocks = entries, blocks
        self._last_stm, self._last_budget = stm, budget
        loaded = self.node_ids
        new = [n for n in loaded if n not in before] if refocus else list(loaded)
        if new:
            self.store.log_access(new, AccessReason.PRELOAD, stm.task.id)
        return PreloadReport(
            task_id=stm.task.id,
            budget_tokens=budget,
            used_tokens=used,
            loaded=loaded,
            candidates=len(cands),
            evicted=tuple(n for n in before if n not in loaded) if refocus else (),
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )


def entry_ids(entries: Sequence[LimboEntry]) -> list[str]:
    return [e.node_id for e in entries]
