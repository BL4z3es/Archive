"""T-114 selection and packing over Limbo candidates, with no extra model.

All methods except ``rrf`` leave Limbo's scored ranking alone. The default pool
is Limbo v2 (its scored candidates followed by hybrid backfill). ``pool_v1``
and ``pool_wide`` isolate pool size from selection. Methods read only public
store contents, task/step text and refs; they never inspect benchmark gold or
metadata, and never write to the store.

The local packer mirrors evals.conditions.packing.pack, but can render 0, 1,
2 or 4 relations. Every included node retains render_node's complete header
and text. Counting uses the runner's TokenCounter, including the block newline.
"""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from archive.casefold import fold, tokens
from archive.context.render import node_relations, render_node
from archive.contracts import Step
from archive.tokens import CharTokenCounter
from evals.bench.world import BenchTask
from evals.conditions import register
from evals.conditions.base import LoadResult
from evals.conditions.limbo import LimboCondition, frozen_config

_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "she",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "ve",
        "bir",
        "bu",
        "için",
        "ile",
        "mi",
        "mı",
        "ne",
        "nasıl",
        "nerede",
        "kim",
        "hangi",
    ]
)


@dataclass(frozen=True, slots=True)
class _Candidate:
    id: str
    score: float
    reasons: tuple[str, ...] = ()
    hops: int = 0


class PackingResearch(LimboCondition):
    """Shared v2 pool, local first-fit renderer, and deterministic selectors.

    ``method`` is one of base, mmr, coverage, density, dedup, rrf, quota.
    ``relations`` controls relation lines (0, 1, 2, 4). Other parameters are
    method-specific and documented by the registered factories below.
    """

    def __init__(
        self,
        name: str,
        *,
        method: str = "base",
        relations: int = 4,
        lam: float = 0.7,
        alpha: float = 0.5,
        density: float = 0.5,
        threshold: float = 0.98,
        rrf_k: int = 60,
        reserve: float = 0.5,
        **config: Any,
    ) -> None:
        if method not in {"base", "mmr", "coverage", "density", "dedup", "rrf", "quota"}:
            raise ValueError(f"unknown packing method {method}")
        if relations not in {0, 1, 2, 4}:
            raise ValueError("relations must be 0, 1, 2 or 4")
        if not 0.0 <= lam <= 1.0 or not 0.0 <= alpha <= 1.0:
            raise ValueError("lam and alpha must be in [0, 1]")
        if not 0.0 <= density <= 1.0 or not 0.0 <= threshold <= 1.0:
            raise ValueError("density and threshold must be in [0, 1]")
        if rrf_k < 0 or not 0.0 <= reserve <= 1.0:
            raise ValueError("rrf_k must be nonnegative and reserve in [0, 1]")
        super().__init__(name, **{**frozen_config("limbo_v2_config"), **config})
        self.method = method
        self.relations = relations
        self.lam = lam
        self.alpha = alpha
        self.density = density
        self.threshold = threshold
        self.rrf_k = rrf_k
        self.reserve = reserve

    def setup(self, world, store, embedder, counter) -> None:
        super().setup(world, store, embedder, counter)
        self.embedder = embedder
        self.vectors: dict[str, np.ndarray | None] = {}
        self.terms: dict[str, frozenset[str]] = {}
        self.signatures: dict[str, str] = {}
        self.df: dict[str, int] = {}
        self.n_docs = 0
        if self.method in {"mmr", "dedup"}:
            for nid in store.node_ids():
                self.vectors[nid] = store.get_vector(nid)
        if self.method in {"coverage", "dedup"}:
            # Public store contents only; deliberately not world.nodes/meta.
            for node in store.get_nodes(store.node_ids()):
                terms = frozenset(tokens(f"{node.label} {node.text}"))
                self.terms[node.id] = terms
                self.signatures[node.id] = fold(node.text or node.label)
                for term in terms:
                    self.df[term] = self.df.get(term, 0) + 1
            self.n_docs = len(self.terms)

    def _pool(self, budget: int) -> list[_Candidate]:
        """v2 pool, preserving RRF scores for backfill instead of making them 0."""
        entries = self.limbo.candidates(self.stm, budget)
        pool = [
            _Candidate(e.node_id, e.score, e.reasons, e.hops)
            for e in entries
            if e.score >= self.config.min_score
        ]
        if self.config.backfill_k <= 0:
            return pool
        k = self.config.backfill_k
        queries = self.limbo._queries(self.stm)
        qv = self.embedder.embed([q[1] for q in queries])
        lists = [self.store.knn(q, k, kinds=self._loadable_kinds()) for q in qv]
        focus = self.stm.focused()
        text = queries[0][1] + (f" {focus.text}" if focus is not None else "")
        lists.append(self.store.text_search(text, k, kinds=self._loadable_kinds()))
        scores: dict[str, float] = {}
        for ranking in lists:
            for rank, hit in enumerate(ranking, 1):
                scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (60 + rank)
        excluded = {c.id for c in pool}
        ids = sorted((i for i in scores if i not in excluded), key=lambda i: (-scores[i], i))[:k]
        pool.extend(_Candidate(i, scores[i], ("backfill",), 0) for i in ids)
        return pool

    def _loadable_kinds(self) -> tuple:
        from archive.limbo.limbo import LOADABLE

        return LOADABLE

    def _rrf(self, budget: int) -> list[_Candidate]:
        """Fuse sim/activation/text ranks for scored nodes; retain v2 backfill."""
        sc = self.limbo._score(self.stm, budget)
        scored = [
            _Candidate(n, self.limbo._total(sc, n), tuple(sc.reasons.get(n, ())), sc.hops.get(n, 0))
            for n in sc.act
            if self.limbo._total(sc, n) >= self.config.min_score
        ]
        allowed = {c.id for c in scored}
        fused: dict[str, float] = {}
        for component in (sc.sim, sc.act, sc.txt):
            ids = sorted(allowed & component.keys(), key=lambda i: (-component[i], i))
            for rank, nid in enumerate(ids, 1):
                fused[nid] = fused.get(nid, 0.0) + 1.0 / (self.rrf_k + rank)
        ranked = sorted(scored, key=lambda c: (-fused.get(c.id, 0.0), c.id))
        pool = [_Candidate(c.id, fused.get(c.id, 0.0), c.reasons, c.hops) for c in ranked]
        if self.config.backfill_k:
            # Backfill remains backfill; it is not silently admitted to the three
            # component lists whose fusion this condition is intended to isolate.
            original = self._pool(budget)
            pool.extend(c for c in original if c.reasons == ("backfill",))
        return pool

    def _mmr(self, pool: list[_Candidate]) -> list[_Candidate]:
        if len(pool) < 2:
            return pool
        values = np.array([c.score for c in pool])
        lo, hi = float(values.min()), float(values.max())
        relevance = (values - lo) / (hi - lo) if hi > lo else np.ones(len(pool))
        # Matrix-vector products give the same max-cosine redundancy updates
        # without an O(n^2) Python loop on every task in a large graph.
        vectors = [self.vectors.get(c.id) for c in pool]
        matrix = np.stack([v if v is not None else np.zeros(self.embedder.dim) for v in vectors])
        present = np.array([v is not None for v in vectors])
        redundancy = np.zeros(len(pool))
        selected: list[int] = []
        remaining = set(range(len(pool)))
        while remaining:
            best = min(
                remaining,
                key=lambda i: (
                    -(self.lam * relevance[i] - (1 - self.lam) * redundancy[i]),
                    pool[i].id,
                ),
            )
            selected.append(best)
            remaining.remove(best)
            if present[best]:
                similarity = np.maximum(0.0, matrix @ matrix[best])
                redundancy = np.maximum(redundancy, similarity)
        return [pool[i] for i in selected]

    def _facets(self, step: Step | None) -> dict[str, float]:
        q = f"{self.stm.task.title}\n{self.stm.task.instruction}"
        if step is not None:
            q = f"{q}\n{step.text}"
        return {
            t: math.log1p(self.n_docs / self.df[t])
            for t in set(tokens(q))
            if len(t) >= 2 and t not in _STOP and self.df.get(t, 0) > 0
        }

    def _coverage(self, pool: list[_Candidate], facets: dict[str, float]) -> list[_Candidate]:
        if not pool or not facets:
            return pool
        hi = max(c.score for c in pool)
        lo = min(c.score for c in pool)
        span = hi - lo or 1.0
        covered: dict[str, float] = dict.fromkeys(facets, 0.0)
        candidates = {c.id: self.terms.get(c.id, ()) & facets.keys() for c in pool}
        by_facet: dict[str, set[str]] = {facet: set() for facet in facets}
        for candidate in pool:
            for facet in candidates[candidate.id]:
                by_facet[facet].add(candidate.id)
        relevance = {c.id: (c.score - lo) / span for c in pool}
        by_id = {c.id: c for c in pool}
        gains = {c.id: sum(facets[t] for t in candidates[c.id]) for c in pool}
        # Lazy greedy: gains only decrease, so a stale upper bound is safe.
        # Node id breaks ties exactly as the original total ordering did.
        heap = [
            (-(self.alpha * relevance[c.id] + (1 - self.alpha) * gains[c.id]), c.id) for c in pool
        ]
        heapq.heapify(heap)
        remaining = set(by_id)
        out = []
        while remaining:
            _, nid = heapq.heappop(heap)
            if nid not in remaining:
                continue
            gain = sum(
                facets[t] * (min(1.0, covered[t] + 1.0) - min(1.0, covered[t]))
                for t in sorted(candidates[nid])
            )
            score = self.alpha * relevance[nid] + (1 - self.alpha) * gain
            if heap and heap[0][0] < -score:
                heapq.heappush(heap, (-score, nid))
                continue
            for facet in sorted(candidates[nid]):
                if covered[facet] < 1.0:
                    covered[facet] += 1.0
                    if covered[facet] >= 1.0:
                        for other in by_facet[facet]:
                            gains[other] -= facets[facet]
            out.append(by_id[nid])
            remaining.remove(nid)
            if all(covered[f] >= 1.0 for f in by_facet if by_facet[f]):
                # Once every reachable facet is covered, every remaining gain
                # is zero: the exact greedy order is just relevance, node id.
                out.extend(
                    sorted(
                        (by_id[i] for i in remaining),
                        key=lambda c: (-relevance[c.id], c.id),
                    )
                )
                return out
        return out

    def _dedup(self, pool: list[_Candidate]) -> list[_Candidate]:
        kept: list[_Candidate] = []
        signatures: set[str] = set()
        retained: list[np.ndarray] = []
        for candidate in pool:
            signature = self.signatures.get(candidate.id, "")
            if signature and signature in signatures:
                continue
            v = self.vectors.get(candidate.id)
            if v is not None and retained:
                similarity = np.stack(retained) @ v
                if np.any(similarity >= self.threshold):
                    continue
            kept.append(candidate)
            if v is not None:
                retained.append(v)
            if signature:
                signatures.add(signature)
        return kept

    def _density(self, pool: list[_Candidate]) -> list[_Candidate]:
        prefer = {c.id for c in pool if c.reasons != ("backfill",)}
        costs = {c.id: self._cost(c.id, prefer) for c in pool}
        hi = max(c.score for c in pool)
        lo = min(c.score for c in pool)
        span = hi - lo or 1.0
        return sorted(
            pool,
            key=lambda c: (
                -(
                    (1 - self.density) * (c.score - lo) / span
                    + self.density * max(0.0, c.score) / costs[c.id]
                ),
                c.id,
            ),
        )

    @staticmethod
    def _source(candidate: _Candidate) -> str:
        if any(r.startswith(("knn:", "ref")) for r in candidate.reasons):
            return "knn"
        if any(r.startswith("text") for r in candidate.reasons):
            return "text"
        return "graph"  # edge/near expansion, plus v2's non-scored backfill

    def _cost(self, nid: str, prefer: set[str]) -> int:
        node = self.store.get_node(nid)
        if node is None:
            return 0
        block = render_node(node, node_relations(self.store, nid, self.relations, prefer))
        return self.counter.count(block + "\n")

    def _pack(self, pool: list[_Candidate], budget: int) -> tuple[list[str], str]:
        # Limbo chooses preferred relation neighbours from scored entries only,
        # excluding backfill. Preserve that for an exact pool_v2 control.
        prefer = {c.id for c in pool if c.reasons != ("backfill",)}
        ids: list[str] = []
        blocks: list[str] = []
        used = 0
        seen: set[str] = set()
        bound = type(self.counter) is CharTokenCounter

        def scan(candidates: list[_Candidate], allowance: int) -> None:
            nonlocal used
            for candidate in candidates:
                nid = candidate.id
                if nid in seen:
                    continue
                node = self.store.get_node(nid)
                if node is None:
                    continue
                # Same lower-bound optimisation as Limbo: with the default
                # monotone character counter, a bare block that cannot fit
                # means the block with relations cannot fit either.
                if bound and used + self.counter.count(render_node(node) + "\n") > allowance:
                    continue
                block = render_node(node, node_relations(self.store, nid, self.relations, prefer))
                tokens = self.counter.count(block + "\n")
                if used + tokens > allowance:
                    continue
                ids.append(nid)
                seen.add(nid)
                blocks.append(block)
                used += tokens

        if self.method == "quota":
            for source in ("knn", "text", "graph"):
                share = int(budget * self.reserve / 3)
                scan([c for c in pool if self._source(c) == source], min(budget, used + share))
            scan(pool, budget)
        else:
            scan(pool, budget)
        return ids, "\n".join(blocks)

    def load(self, bt: BenchTask, step: Step | None, stm_text: str, budget: int) -> LoadResult:
        t0 = time.perf_counter()
        task = replace(bt.task) if step is None else None
        if task is not None:
            self.stm.start(task, [replace(s) for s in bt.steps])
        else:
            self.stm.focus(step.id)
        pool = self._rrf(budget) if self.method == "rrf" else self._pool(budget)
        if self.method == "mmr":
            pool = self._mmr(pool)
        elif self.method == "coverage":
            pool = self._coverage(pool, self._facets(step))
        elif self.method == "density":
            pool = self._density(pool)
        elif self.method == "dedup":
            pool = self._dedup(pool)
        ids, text = self._pack(pool, budget)
        ms = (time.perf_counter() - t0) * 1000
        return LoadResult(tuple(ids), self.counter.count(text), ms, text)


@register("r_packing_render0")
def _render0(**kw):
    """Idea: omit relation lines but retain each full header and text. Source:
    budgeted extractive rendering, Lin & Bilmes (2010), Multi-document
    Summarization via Budgeted Maximization of Submodular Functions. Parameters:
    relations=0, v2 pool, Limbo order."""
    return PackingResearch("r_packing_render0", relations=0, **kw)


@register("r_packing_render1")
def _render1(**kw):
    """Idea/source: token-efficient rendering, Lin & Bilmes (2010), as render0.
    Parameters: relations=1, v2 pool, Limbo order."""
    return PackingResearch("r_packing_render1", relations=1, **kw)


@register("r_packing_render2")
def _render2(**kw):
    """Idea/source: token-efficient rendering, Lin & Bilmes (2010), as render0.
    Parameters: relations=2, v2 pool, Limbo order."""
    return PackingResearch("r_packing_render2", relations=2, **kw)


@register("r_packing_mmr50")
def _mmr50(**kw):
    """Idea: trade relevance for novelty using Limbo's own node vectors. Source:
    Carbonell & Goldstein (1998), The Use of MMR, Diversity-Based Reranking for
    Reordering Documents and Producing Summaries. Parameters: lambda=0.50, v2."""
    return PackingResearch("r_packing_mmr50", method="mmr", lam=0.50, **kw)


@register("r_packing_mmr70")
def _mmr70(**kw):
    """Idea/source: MMR, Carbonell & Goldstein (1998), as mmr50.
    Parameters: lambda=0.70, v2 pool."""
    return PackingResearch("r_packing_mmr70", method="mmr", lam=0.70, **kw)


@register("r_packing_mmr90")
def _mmr90(**kw):
    """Idea/source: MMR, Carbonell & Goldstein (1998), as mmr50.
    Parameters: lambda=0.90, v2 pool."""
    return PackingResearch("r_packing_mmr90", method="mmr", lam=0.90, **kw)


@register("r_packing_coverage25")
def _coverage25(**kw):
    """Idea: greedy diminishing-returns coverage of IDF-weighted query facets,
    plus relevance. Source: Lin & Bilmes (2011), A Class of Submodular Functions
    for Document Summarization. Parameters: relevance alpha=0.25, v2 pool."""
    return PackingResearch("r_packing_coverage25", method="coverage", alpha=0.25, **kw)


@register("r_packing_coverage50")
def _coverage50(**kw):
    """Idea/source: submodular query coverage, Lin & Bilmes (2011), as coverage25.
    Parameters: relevance alpha=0.50, v2 pool."""
    return PackingResearch("r_packing_coverage50", method="coverage", alpha=0.50, **kw)


@register("r_packing_coverage75")
def _coverage75(**kw):
    """Idea/source: submodular query coverage, Lin & Bilmes (2011), as coverage25.
    Parameters: relevance alpha=0.75, v2 pool."""
    return PackingResearch("r_packing_coverage75", method="coverage", alpha=0.75, **kw)


@register("r_packing_density0")
def _density0(**kw):
    """Idea: knapsack-style value per token instead of value alone. Source:
    Dantzig (1957), Discrete-Variable Extremum Problems. Parameters: density=0,
    a min-max-normalised Limbo score only; v2 pool. This is the mixture control."""
    return PackingResearch("r_packing_density0", method="density", density=0.0, **kw)


@register("r_packing_density50")
def _density50(**kw):
    """Idea/source: cost-aware greedy knapsack, Dantzig (1957), as density0.
    Parameters: density=0.50, mixing normalised score with nonnegative score/token."""
    return PackingResearch("r_packing_density50", method="density", density=0.5, **kw)


@register("r_packing_density100")
def _density100(**kw):
    """Idea/source: cost-aware greedy knapsack, Dantzig (1957), as density0.
    Parameters: density=1.00, nonnegative Limbo score per rendered token."""
    return PackingResearch("r_packing_density100", method="density", density=1.0, **kw)


@register("r_packing_dedup95")
def _dedup95(**kw):
    """Idea: remove folded-text duplicates and vector near-duplicates before
    packing. Source: Broder (1997), On the Resemblance and Containment of
    Documents. Parameters: cosine threshold=0.95, v2 pool, original order."""
    return PackingResearch("r_packing_dedup95", method="dedup", threshold=0.95, **kw)


@register("r_packing_dedup98")
def _dedup98(**kw):
    """Idea/source: near-duplicate filtering, Broder (1997), as dedup95.
    Parameters: cosine threshold=0.98, v2 pool."""
    return PackingResearch("r_packing_dedup98", method="dedup", threshold=0.98, **kw)


@register("r_packing_dedup100")
def _dedup100(**kw):
    """Idea/source: exact/near-exact duplicate filtering, Broder (1997), as dedup95.
    Parameters: cosine threshold=1.00, plus exact folded text; v2 pool."""
    return PackingResearch("r_packing_dedup100", method="dedup", threshold=1.0, **kw)


@register("r_packing_pool_v1")
def _pool_v1(**kw):
    """Idea: diagnose whether missed evidence is absent from the pool. Source:
    Limbo v1 configuration (ADR-0010/frozen config). Parameters: seed_k=8,
    min_score=0.05, backfill_k=0, seed_tokens=0; Limbo score/order."""
    return PackingResearch(
        "r_packing_pool_v1",
        **{"seed_k": 8, "min_score": 0.05, "backfill_k": 0, "seed_tokens": 0, **kw},
    )


@register("r_packing_pool_v2")
def _pool_v2(**kw):
    """Idea/source: isolate v2's larger pool with the local equivalent packer.
    Parameters: seed_k=8, min_score=0.05, backfill_k=200, seed_tokens=250."""
    return PackingResearch("r_packing_pool_v2", **kw)


@register("r_packing_pool_wide")
def _pool_wide(**kw):
    """Idea/source: expand Limbo candidate reach before first-fit packing.
    Parameters: seed_k=16, min_score=0, backfill_k=400, seed_tokens=250."""
    return PackingResearch(
        "r_packing_pool_wide",
        **{"seed_k": 16, "min_score": 0.0, "backfill_k": 400, **kw},
    )


@register("r_packing_rrf20")
def _rrf20(**kw):
    """Idea: replace Limbo's weighted component sum by reciprocal rank fusion
    of its sim, graph activation and text lists. Source: Cormack, Clarke &
    Büttcher (2009), Reciprocal Rank Fusion Outperforms Condorcet and Individual
    Rank Learning Methods. Parameters: k=20; v2 backfill remains after fusion."""
    return PackingResearch("r_packing_rrf20", method="rrf", rrf_k=20, **kw)


@register("r_packing_rrf60")
def _rrf60(**kw):
    """Idea/source: component RRF, Cormack et al. (2009), as rrf20.
    Parameters: k=60; v2 backfill remains after fusion."""
    return PackingResearch("r_packing_rrf60", method="rrf", rrf_k=60, **kw)


@register("r_packing_rrf100")
def _rrf100(**kw):
    """Idea/source: component RRF, Cormack et al. (2009), as rrf20.
    Parameters: k=100; v2 backfill remains after fusion."""
    return PackingResearch("r_packing_rrf100", method="rrf", rrf_k=100, **kw)


@register("r_packing_quota25")
def _quota25(**kw):
    """Idea: reserve equal slices for kNN, text and graph-reached candidates,
    then fill unused budget in Limbo order. Source: explicit source/facet
    diversification in Agrawal et al. (2009), Diversifying Search Results.
    Parameters: total soft reserve=0.25 (one third per source), v2 pool."""
    return PackingResearch("r_packing_quota25", method="quota", reserve=0.25, **kw)


@register("r_packing_quota50")
def _quota50(**kw):
    """Idea/source: source budget quotas, Agrawal et al. (2009), as quota25.
    Parameters: total soft reserve=0.50, split equally among three sources."""
    return PackingResearch("r_packing_quota50", method="quota", reserve=0.50, **kw)


@register("r_packing_quota75")
def _quota75(**kw):
    """Idea/source: source budget quotas, Agrawal et al. (2009), as quota25.
    Parameters: total soft reserve=0.75, split equally among three sources."""
    return PackingResearch("r_packing_quota75", method="quota", reserve=0.75, **kw)
