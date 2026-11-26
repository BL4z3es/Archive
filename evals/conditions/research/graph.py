"""T-113: model-free graph and structure methods for multi-evidence retrieval.

All conditions fuse their structural ranking with native Limbo candidates by
reciprocal rank (k=60), then use the shared first-fit packer. Additional graph
nodes are virtual: setup reads the store but never writes to it. Public-chat
session/entity nodes serve as hubs; only text-bearing memory/fact/skill nodes
are returned by the structural rankers there. TaskWorld keeps its normal kinds.
Parameters are fixed before evaluation; variants have their own condition name.
"""

from __future__ import annotations

import math
import re
import time
from collections import Counter, defaultdict
from dataclasses import fields, replace

import numpy as np

from archive.casefold import fold, tokens
from archive.contracts import LimboConfig, NodeKind, Step, Task
from archive.limbo.limbo import LOADABLE
from evals.bench.world import BenchTask
from evals.conditions import register
from evals.conditions.base import LoadResult
from evals.conditions.limbo import LimboCondition
from evals.conditions.packing import pack
from evals.public.common import entity_terms

RRF_K = 60
EVIDENCE = (NodeKind.MEMORY, NodeKind.FACT, NodeKind.SKILL)
_NAME = re.compile(r"(?<![\w'])([A-ZÇĞİÖŞÜ][\w'’-]{2,})")
_STRUCTURES = {}


def _ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000.0


def fuse(*rankings: list[str], k: int = RRF_K) -> list[str]:
    """Reciprocal-rank fusion, with node id as the deterministic tie-break."""
    score: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, nid in enumerate(ranking, 1):
            score[nid] += 1.0 / (k + rank)
    return sorted(score, key=lambda i: (-score[i], i))


def ranked(scores: dict[str, float]) -> list[str]:
    return sorted(scores, key=lambda i: (-scores[i], i))


class _Structure:
    """World-level read-only indexes shared by every graph condition instance:
    tokens, IDF counts, adjacency, sessions and a PPR column-normalised edge list.
    Built once per (world, embedder); the store is never written."""

    def __init__(self, store, embedder) -> None:
        self.ids = store.node_ids(kinds=LOADABLE)
        self.nodes = {n.id: n for n in store.get_nodes(self.ids)}
        self.public = any("in session" in e.id for nid in self.ids for e in store.edges_of(nid))
        self.evidence = [i for i in self.ids if not self.public or self.nodes[i].kind in EVIDENCE]
        self.index = {nid: i for i, nid in enumerate(self.evidence)}
        vectors = [store.get_vector(i) for i in self.evidence]
        self.vectors = (
            np.stack([v for v in vectors if v is not None])
            if vectors and all(v is not None for v in vectors)
            else np.zeros((0, embedder.dim), dtype=np.float32)
        )
        self.texts = {i: f"{self.nodes[i].label} {self.nodes[i].text}" for i in self.ids}
        self.terms = {i: set(tokens(self.texts[i])) for i in self.ids}
        self.df: Counter[str] = Counter()
        for ts in self.terms.values():
            self.df.update(ts)
        self.adj: dict[str, list[tuple[str, float, str]]] = {}
        for nid in self.ids:
            nbrs = {}
            for e in store.edges_of(nid, "both"):
                other = e.dst if e.src == nid else e.src
                if other in self.nodes:
                    old = nbrs.get(other)
                    if old is None or (e.weight, e.relation) > old[:2]:
                        nbrs[other] = (e.weight, e.relation)
            self.adj[nid] = [(v, w, rel) for v, (w, rel) in sorted(nbrs.items())]
        self.degree = {i: len(self.adj[i]) for i in self.ids}
        self.sessions: dict[str, list[str]] = defaultdict(list)
        for nid in self.evidence:
            for other, _, rel in self.adj[nid]:
                if rel == "in session":
                    self.sessions[other].append(nid)
        # PPR graph: neighbour lists without the relation column, plus cached weight sums
        self.ppr_adj = {i: [(v, w) for v, w, _ in nbrs] for i, nbrs in self.adj.items()}
        self.ppr_norm = {i: sum(w for _, w in nbrs) for i, nbrs in self.ppr_adj.items()}
        self.prepared: dict[tuple, dict] = {}
        # Same frozen Limbo config and the same STM state give identical native
        # candidates for every graph condition; compute them once per load point.
        self.native_cache: dict[tuple, list] = {}
        self.query_cache: dict[tuple, list[str]] = {}


class GraphCondition(LimboCondition):
    """Native Limbo plus a structural ranking. Params: pool=60, LimboConfig kwargs."""

    method = "ppr"

    def __init__(self, name: str, *, pool: int = 60, **params: object) -> None:
        limbo_keys = {"clear", "refocus"} | {f.name for f in fields(LimboConfig)}
        cfg = {k: v for k, v in params.items() if k in limbo_keys}
        super().__init__(name, **cfg)
        self.pool = int(pool)
        self.params = {k: v for k, v in params.items() if k not in cfg}

    def setup(self, world, store, embedder, counter) -> None:
        super().setup(world, store, embedder, counter)
        self.embedder = embedder
        key = id(world)
        cached = _STRUCTURES.get(key)
        if cached is None or cached[0] is not world or cached[1] != embedder.embedder_id:
            cached = (world, embedder.embedder_id, _Structure(store, embedder))
            _STRUCTURES[key] = cached
            while len(_STRUCTURES) > 2:  # only the current world is reused
                _STRUCTURES.pop(next(iter(_STRUCTURES)))
        structure = cached[2]
        for attr in (
            "ids",
            "nodes",
            "public",
            "evidence",
            "index",
            "vectors",
            "texts",
            "terms",
            "df",
            "adj",
            "degree",
            "sessions",
            "ppr_adj",
            "ppr_norm",
            "prepared",
            "native_cache",
            "query_cache",
        ):
            setattr(self, attr, getattr(structure, attr))
        method_key = (type(self).__name__, tuple(sorted(self.params.items())))
        if method_key not in self.prepared:
            before = set(self.__dict__)
            self.prepare()
            self.prepared[method_key] = {k: v for k, v in self.__dict__.items() if k not in before}
        else:
            self.__dict__.update(self.prepared[method_key])

    def prepare(self) -> None:
        """Build optional method-specific, read-only indexes."""

    def query(self) -> str:
        task = self.stm.task
        text = f"{task.title}\n{task.instruction}".strip()
        focus = self.stm.focused()
        return text + (f" {focus.text}" if focus is not None else "")

    def qvec(self) -> np.ndarray:
        return self.embedder.embed([self.query()])[0]

    def similarity(self, qv: np.ndarray | None = None) -> dict[str, float]:
        qv = self.qvec() if qv is None else qv
        values = self.vectors @ qv if len(self.vectors) else np.zeros(0)
        return dict(zip(self.evidence, map(float, values), strict=True))

    def query_ranking(self) -> list[str]:
        """Hybrid lexical/vector ranking used for fallback and budget backfill."""
        text = self.query()
        key = (text, self.pool)
        if key in self.query_cache:
            return self.query_cache[key]
        vec = [h.id for h in self.store.knn(self.qvec(), self.pool, kinds=LOADABLE)]
        txt = [h.id for h in self.store.text_search(text, self.pool, kinds=LOADABLE)]
        if self.public:
            keep = set(self.evidence)
            vec, txt = [i for i in vec if i in keep], [i for i in txt if i in keep]
        self.query_cache[key] = fuse(vec, txt)
        return self.query_cache[key]

    def structural(self, native: list[str], scores: dict[str, float]) -> list[str]:
        raise NotImplementedError

    def load(self, bt: BenchTask, step: Step | None, stm_text: str, budget: int) -> LoadResult:
        t0 = time.perf_counter()
        if step is None:
            task = Task(bt.task.id, bt.task.title, bt.task.instruction, bt.task.refs)
            self.stm.start(task, [replace(s) for s in bt.steps])
        else:
            self.stm.focus(step.id)
        focus = self.stm.focused()
        state = (
            self.stm.task.id,
            focus.id if focus else "",
            budget,
            self.config,
            tuple((s.id, s.status) for s in self.stm.steps),
        )
        entries = self.native_cache.get(state)
        if entries is None:
            entries = self.limbo.candidates(self.stm, budget)
            self.native_cache[state] = entries
        kept = [e for e in entries if e.score >= self.config.min_score]
        native = [e.node_id for e in kept]
        scores = {e.node_id: max(0.0, e.score) for e in kept}
        method = self.structural(native, scores)
        order = fuse(native, method)
        order += [i for i in self.query_ranking() if i not in set(order)]
        ids, text = pack(self.store, order, budget, self.counter)
        return LoadResult(tuple(ids), self.counter.count(text), _ms(t0), text)


class Hybrid(GraphCondition):
    """Control: native Limbo fused with its ordinary hybrid query ranking. No graph change."""

    def structural(self, native, scores):
        return self.query_ranking()


class PersonalizedPageRank(GraphCondition):
    """PPR from native Limbo seeds, fused with native scores. Gutiérrez et al. (2024),
    HippoRAG; here the graph is heuristic, not an LLM-built KG. Params: alpha=0.5,
    seeds=8, iters=20. Dangling nodes retain non-restart mass."""

    def structural(self, native, scores):
        alpha = float(self.params.get("alpha", 0.5))
        seeds = native[: int(self.params.get("seeds", 8))]
        total = sum(scores[i] for i in seeds)
        if not seeds or total <= 0:
            return self.query_ranking()
        restart = {i: scores[i] / total for i in seeds}
        mass = dict(restart)
        for _ in range(int(self.params.get("iters", 20))):
            nxt = {i: alpha * value for i, value in restart.items()}
            for u, value in mass.items():
                nbrs = self.ppr_adj.get(u)
                if not nbrs:
                    nxt[u] = nxt.get(u, 0.0) + (1 - alpha) * value
                    continue
                share = (1 - alpha) * value / self.ppr_norm[u]
                for v, w in nbrs:
                    nxt[v] = nxt.get(v, 0.0) + share * w
            mass = nxt
        return ranked(mass)[: self.pool]


class VirtualHubs(GraphCondition):
    """Rare lexical/entity hubs built in setup (Kleinberg 1999, hubs and authorities;
    Blanco & Lioma 2012, graph term weighting). Hubs join memories sharing folded terms
    or public.entity_terms; two-step activation uses IDF/sqrt(df), not Limbo's degree
    damping. Params: min_df=2, max_df=0.3, seeds=8. Hubs are never stored or rendered."""

    def prepare(self):
        min_df = int(self.params.get("min_df", 2))
        max_df = float(self.params.get("max_df", 0.3))
        docs: dict[str, set[str]] = {}
        for nid in self.evidence:
            words = {w for w in self.terms[nid] if len(w) >= 4}
            words.update(entity_terms(self.nodes[nid].text))
            docs[nid] = {w for w in words if min_df <= self.df[w] <= max_df * len(self.evidence)}
        self.hubs: dict[str, list[tuple[str, float]]] = defaultdict(list)
        self.seed_hubs: dict[str, list[str]] = defaultdict(list)
        for nid, words in docs.items():
            for word in sorted(words):
                weight = math.log1p(len(self.evidence) / self.df[word]) / math.sqrt(self.df[word])
                self.hubs[word].append((nid, weight))
                self.seed_hubs[nid].append(word)

    def structural(self, native, scores):
        seeds = native[: int(self.params.get("seeds", 8))]
        act = dict(scores)
        for seed in seeds:
            for hub in self.seed_hubs.get(seed, ()):
                for nid, weight in self.hubs[hub]:
                    if nid != seed:
                        act[nid] = max(act.get(nid, 0.0), scores[seed] * weight)
        return fuse(native, ranked(act)[: self.pool], self.query_ranking())


class TopicClusters(GraphCondition):
    """No-LLM RAPTOR-inspired clustering (Sarthi et al. 2024): deterministic k-means over
    stored vectors (Lloyd 1982), nearest clusters seeded by the query, top members loaded.
    No summaries or recursive levels. Params: k=16, clusters=3, members=8, iterations=10,
    random seed=0."""

    def prepare(self):
        k = min(int(self.params.get("k", 16)), len(self.evidence))
        self.centers = np.zeros((0, self.vectors.shape[1]), dtype=np.float32)
        self.labels = np.zeros(len(self.evidence), dtype=np.int64)
        if not k:
            return
        rng = np.random.default_rng(0)
        chosen = [int(rng.integers(len(self.vectors)))]
        for _ in range(1, k):
            sim = self.vectors @ self.vectors[chosen].T
            dist = np.maximum(0.0, 1 - sim.max(axis=1))
            chosen.append(int(np.argmax(dist)))
        centers = self.vectors[chosen].copy()
        for _ in range(int(self.params.get("iterations", 10))):
            labels = np.argmax(self.vectors @ centers.T, axis=1)
            updated = centers.copy()
            for c in range(k):
                members = self.vectors[labels == c]
                if len(members):
                    updated[c] = members.mean(axis=0)
                    updated[c] /= np.linalg.norm(updated[c]) or 1.0
            if np.array_equal(labels, self.labels) and np.allclose(updated, centers):
                break
            self.labels, centers = labels, updated
        self.centers = centers

    def structural(self, native, scores):
        sim = self.similarity()
        if not len(self.centers):
            return self.query_ranking()
        nearest = np.argsort(-(self.qvec() @ self.centers.T), kind="stable")
        selected = set()
        n_clusters = int(self.params.get("clusters", 3))
        members = int(self.params.get("members", 8))
        for c in nearest[:n_clusters]:
            ids = [i for i in self.evidence if self.labels[self.index[i]] == c]
            selected.update(sorted(ids, key=lambda i: (-sim[i], i))[:members])
        return fuse(ranked({i: sim[i] for i in selected}), native, self.query_ranking())


class SessionRetrieval(GraphCondition):
    """Hierarchical retrieval over native session hubs: aggregate turn cosine by maximum
    or the mean of the best three, select 8 sessions, then their best turns. Adapted from
    MemTree's hierarchy (Xu et al. 2024), without summaries or an LLM. Params:
    aggregation=max|top3, sessions=8. Falls back to hybrid ranking without sessions."""

    def structural(self, native, scores):
        if not self.sessions:
            return self.query_ranking()
        sim = self.similarity()
        mode = self.params.get("aggregation", "max")
        session_score = {}
        for sid, members in self.sessions.items():
            vals = sorted((max(0.0, sim[i]) for i in members), reverse=True)
            if vals:
                session_score[sid] = vals[0] if mode == "max" else sum(vals[:3]) / min(3, len(vals))
        order = []
        for sid in ranked(session_score)[: int(self.params.get("sessions", 8))]:
            order += sorted(self.sessions[sid], key=lambda i: (-sim[i], i))
        return fuse(order[: self.pool], native, self.query_ranking())


class ContextWindows(GraphCondition):
    """Sentence-window / small-to-big retrieval: expand high-scoring turns along native
    next edges in both directions (LlamaIndex sentence-window postprocessing). Neighbour
    activation decays by 0.85 per edge. Params: radius=1, seeds=16. No text concatenation:
    whole neighbouring nodes are packed independently."""

    def prepare(self):
        self.next_adj = {
            i: [(v, w) for v, w, rel in self.adj[i] if rel == "next"] for i in self.ids
        }

    def structural(self, native, scores):
        radius = int(self.params.get("radius", 1))
        act = dict(scores)
        for seed in native[: int(self.params.get("seeds", 16))]:
            frontier = [seed]
            for depth in range(1, radius + 1):
                frontier = [v for u in frontier for v, _ in self.next_adj.get(u, ())]
                for nid in frontier:
                    act[nid] = max(act.get(nid, 0.0), scores[seed] * 0.85**depth)
        return fuse(native, ranked(act)[: self.pool], self.query_ranking())


class KNNDiffusion(GraphCondition):
    """Manifold ranking on a setup-built memory kNN graph (Zhou et al., NIPS 2003,
    Ranking on Data Manifolds): positive cosine weights, row normalisation, native seeds,
    iterative F <- alpha*Y + (1-alpha)*W F. Params: k=8, alpha=0.5, iterations=20.
    Unlike HippoRAG, edges are embedding similarity rather than extracted relations."""

    def prepare(self):
        k = min(int(self.params.get("k", 8)), max(0, len(self.evidence) - 1))
        n = len(self.evidence)
        self.knn_idx = np.zeros((n, k), dtype=np.int64)
        self.knn_w = np.zeros((n, k), dtype=np.float32)
        if not k:
            return
        sim = np.maximum(0.0, self.vectors @ self.vectors.T)
        np.fill_diagonal(sim, -1)
        idx = np.argpartition(-sim, k - 1, axis=1)[:, :k]
        weights = np.take_along_axis(sim, idx, axis=1) ** 2
        norm = weights.sum(axis=1, keepdims=True)
        self.knn_idx, self.knn_w = idx, weights / np.maximum(norm, 1e-12)

    def structural(self, native, scores):
        if not len(self.evidence):
            return []
        alpha = float(self.params.get("alpha", 0.5))
        seeds = native[:8]
        total = sum(scores[i] for i in seeds)
        if total <= 0:
            return self.query_ranking()
        seed = np.zeros(len(self.evidence), dtype=np.float32)
        for nid in seeds:
            if nid in self.index:
                seed[self.index[nid]] = scores[nid] / total
        mass = seed.copy()
        for _ in range(int(self.params.get("iters", 20))):
            spread = (mass[self.knn_idx] * self.knn_w).sum(axis=1)
            mass = alpha * seed + (1 - alpha) * spread
        return ranked(dict(zip(self.evidence, map(float, mass), strict=True)))[: self.pool]


class Activation(GraphCondition):
    """Native-edge spreading activation with a fixed damping/hop grid. Based on Limbo's
    ACT-R-style expansion; IDF uses log(1+N/degree)/log(1+N), half-shifted to avoid zero.
    Params: damping=sqrt|none|degree|idf, hops=2, seeds=8, hop_decay=0.6. The variants
    exercise all four dampings and hops 1,2,3 without changing the native candidate seeds."""

    def structural(self, native, scores):
        damping = self.params.get("damping", "sqrt")
        decay = float(self.params.get("hop_decay", 0.6))
        act = dict(scores)
        frontier = native[: int(self.params.get("seeds", 8))]
        for _ in range(int(self.params.get("hops", 2))):
            changed = set()
            for u in frontier:
                degree = max(1, self.degree[u])
                factor = {
                    "none": 1.0,
                    "sqrt": 1 / math.sqrt(degree),
                    "degree": 1 / degree,
                    "idf": 0.5
                    + 0.5 * math.log1p(len(self.ids) / degree) / math.log1p(len(self.ids)),
                }[damping]
                for v, weight, _ in self.adj.get(u, ()):
                    value = act[u] * weight * decay * factor
                    if value > act.get(v, 0.0):
                        act[v] = value
                        changed.add(v)
            frontier = sorted(changed)
            if not frontier:
                break
        return fuse(native, ranked(act)[: self.pool], self.query_ranking())


class EntityScope(GraphCondition):
    """Speaker/entity-scoped retrieval: folded capitalised question names are matched to
    memory speakers, labels and entity_terms. Matching memories get an additive boost;
    nonmatching memories are attenuated, never hard-filtered. This is a heuristic
    entity-centric retrieval variant, not an NER model. Params: boost=0.25, seeds=12."""

    def prepare(self):
        self.entity_map: dict[str, set[str]] = defaultdict(set)
        for nid in self.evidence:
            label = self.nodes[nid].label
            speaker = label.split(" @ ", 1)[0]
            for term in {*tokens(speaker), *tokens(label), *entity_terms(self.nodes[nid].text)}:
                if len(term) >= 3:
                    self.entity_map[term].add(nid)

    def structural(self, native, scores):
        names = {fold(m.group(1)) for m in _NAME.finditer(self.query())}
        selected = (
            set().union(*(self.entity_map.get(n, set()) for n in sorted(names))) if names else set()
        )
        if not selected:
            return self.query_ranking()
        boost = float(self.params.get("boost", 0.25))
        sim = self.similarity()
        scope = {i: max(0.0, sim[i]) + (boost if i in selected else -boost) for i in sim}
        return fuse(ranked(scope)[: self.pool], native, self.query_ranking())


METHODS = {
    "control": (Hybrid, {}),
    "ppr": (PersonalizedPageRank, {}),
    "ppr_a025": (PersonalizedPageRank, {"alpha": 0.25}),
    "hubs": (VirtualHubs, {}),
    "hubs_df4": (VirtualHubs, {"min_df": 4}),
    "kmeans": (TopicClusters, {}),
    "kmeans_k32": (TopicClusters, {"k": 32}),
    "session_max": (SessionRetrieval, {}),
    "session_top3": (SessionRetrieval, {"aggregation": "top3"}),
    "window": (ContextWindows, {}),
    "window_r2": (ContextWindows, {"radius": 2}),
    "knn_diff": (KNNDiffusion, {}),
    "knn_diff_k4": (KNNDiffusion, {"k": 4}),
    "act_none": (Activation, {"damping": "none"}),
    "act_sqrt": (Activation, {"damping": "sqrt"}),
    "act_degree": (Activation, {"damping": "degree"}),
    "act_idf": (Activation, {"damping": "idf"}),
    "act_h1": (Activation, {"hops": 1}),
    "act_h3": (Activation, {"hops": 3}),
    "entity": (EntityScope, {}),
    "entity_b05": (EntityScope, {"boost": 0.5}),
}


def _factory(cls, name: str, defaults: dict):
    def make(**kw):
        return cls(name, **{**defaults, **kw})

    return make


for _key, (_cls, _defaults) in METHODS.items():
    register(f"r_graph_{_key}")(_factory(_cls, f"r_graph_{_key}", _defaults))
