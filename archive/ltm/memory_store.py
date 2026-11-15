"""InMemoryLTM: the reference LongTermStore.

Plain dicts and a brute-force numpy kNN. It defines the behaviour every
store must match (tests/contract/test_ltm_contract.py) and is the fast store
for unit tests. It keeps everything for its lifetime but persists nothing.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from typing import Any

import numpy as np

from archive.casefold import tokens
from archive.contracts import (
    AccessEvent,
    AccessReason,
    Clock,
    Edge,
    Episode,
    Node,
    NodeKind,
    ScoredId,
    Vector,
    utcnow,
)
from archive.errors import DuplicateId, EmbedderMismatch, NotFound

DIRECTIONS = ("out", "in", "both")


def check_vector(vector: Vector, dim: int | None) -> np.ndarray:
    v = np.asarray(vector, dtype=np.float32)
    if v.ndim != 1 or not np.all(np.isfinite(v)):
        raise ValueError("vector must be a finite 1-D array")
    if dim is not None and v.shape[0] != dim:
        raise EmbedderMismatch(f"vector dim {v.shape[0]} != store dim {dim}")
    return v


def check_weight(weight: float) -> None:
    if not 0.0 < weight <= 1.0:
        raise ValueError("edge weight must be in (0, 1]")


def _rank_text(docs: dict[str, str], query_tokens: set[str], k: int) -> list[ScoredId]:
    """Length-normalised tf-idf over folded tokens; only matching docs."""
    counted = {i: Counter(tokens(text)) for i, text in docs.items()}
    n = len(counted)
    df = Counter(t for c in counted.values() for t in query_tokens if t in c)
    hits = []
    for i, c in counted.items():
        length = sum(c.values()) or 1
        s = sum((c[t] / length) * math.log(1 + n / df[t]) for t in query_tokens if t in c)
        if s > 0:
            hits.append(ScoredId(i, s))
    hits.sort(key=lambda h: (-h.score, h.id))
    return hits[:k]


class InMemoryLTM:
    def __init__(self, embedder_id: str, clock: Clock = utcnow) -> None:
        self.embedder_id = embedder_id
        self._clock = clock
        self._versions: dict[str, list[Node]] = {}
        self._vectors: dict[str, np.ndarray] = {}
        self._dim: int | None = None
        self._edges: dict[str, Edge] = {}
        self._out: dict[str, set[str]] = defaultdict(set)
        self._in: dict[str, set[str]] = defaultdict(set)
        self._episodes: dict[str, Episode] = {}
        self._access: dict[str, list[AccessEvent]] = defaultdict(list)

    # ---------------------------------------------------------------- nodes
    def add_node(self, node: Node, vector: Vector | None = None) -> Node:
        if node.id in self._versions:
            raise DuplicateId(node.id)
        v = None if vector is None else check_vector(vector, self._dim)
        stored = replace(node, version=1, valid_from=self._clock(), valid_to=None)
        self._versions[node.id] = [stored]
        if v is not None:
            self._set_vector(node.id, v)
        return stored

    def _set_vector(self, node_id: str, v: np.ndarray) -> None:
        self._dim = v.shape[0]
        self._vectors[node_id] = v

    def get_node(self, node_id: str, as_of: datetime | None = None) -> Node | None:
        versions = self._versions.get(node_id)
        if not versions:
            return None
        if as_of is None:
            return versions[-1]
        for n in reversed(versions):
            if n.valid_from <= as_of and (n.valid_to is None or as_of < n.valid_to):
                return n
        return None

    def get_nodes(self, node_ids: Iterable[str]) -> list[Node]:
        return [self._versions[i][-1] for i in node_ids if i in self._versions]

    def update_node(
        self,
        node_id: str,
        *,
        label: str | None = None,
        text: str | None = None,
        attrs: dict[str, Any] | None = None,
        vector: Vector | None = None,
    ) -> Node:
        versions = self._versions.get(node_id)
        if not versions:
            raise NotFound(node_id)
        v = None if vector is None else check_vector(vector, self._dim)
        now = self._clock()
        cur = versions[-1]
        versions[-1] = replace(cur, valid_to=now)
        new = replace(
            cur,
            label=cur.label if label is None else label,
            text=cur.text if text is None else text,
            attrs=cur.attrs if attrs is None else attrs,
            version=cur.version + 1,
            valid_from=now,
            valid_to=None,
        )
        versions.append(new)
        if v is not None:
            self._set_vector(node_id, v)
        return new

    def node_history(self, node_id: str) -> list[Node]:
        return list(self._versions.get(node_id, []))

    def node_ids(self, kinds: Iterable[NodeKind] | None = None) -> list[str]:
        ks = None if kinds is None else set(kinds)
        return sorted(i for i, v in self._versions.items() if ks is None or v[-1].kind in ks)

    def count_nodes(self) -> int:
        return len(self._versions)

    # ---------------------------------------------------------------- edges
    def add_edge(self, edge: Edge) -> Edge:
        if edge.id in self._edges:
            raise DuplicateId(edge.id)
        for end in (edge.src, edge.dst):
            if end not in self._versions:
                raise NotFound(end)
        check_weight(edge.weight)
        stored = replace(edge, valid_from=self._clock(), valid_to=None)
        self._edges[edge.id] = stored
        self._out[edge.src].add(edge.id)
        self._in[edge.dst].add(edge.id)
        return stored

    def close_edge(self, edge_id: str) -> None:
        e = self._edges.get(edge_id)
        if e is None:
            raise NotFound(edge_id)
        if e.valid_to is None:
            self._edges[edge_id] = replace(e, valid_to=self._clock())

    def edges_of(self, node_id: str, direction: str = "both") -> list[Edge]:
        if direction not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS}")
        ids: set[str] = set()
        if direction in ("out", "both"):
            ids |= self._out.get(node_id, set())
        if direction in ("in", "both"):
            ids |= self._in.get(node_id, set())
        return [self._edges[i] for i in sorted(ids) if self._edges[i].valid_to is None]

    def degree(self, node_id: str) -> int:
        return len(self.edges_of(node_id, "both"))

    # ------------------------------------------------------ vectors, search
    def get_vector(self, node_id: str) -> Vector | None:
        return self._vectors.get(node_id)

    def knn(
        self,
        vector: Vector,
        k: int,
        kinds: Iterable[NodeKind] | None = None,
        exclude: Iterable[str] = (),
    ) -> list[ScoredId]:
        if k <= 0 or not self._vectors:
            return []
        q = check_vector(vector, self._dim)
        ks = None if kinds is None else set(kinds)
        skip = set(exclude)
        ids = [
            i
            for i in sorted(self._vectors)
            if i not in skip and (ks is None or self._versions[i][-1].kind in ks)
        ]
        if not ids:
            return []
        scores = np.stack([self._vectors[i] for i in ids]) @ q
        hits = [ScoredId(i, float(s)) for i, s in zip(ids, scores, strict=True)]
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits[:k]

    def text_search(
        self, query: str, k: int, kinds: Iterable[NodeKind] | None = None
    ) -> list[ScoredId]:
        q = set(tokens(query))
        if k <= 0 or not q:
            return []
        ks = None if kinds is None else set(kinds)
        docs = {
            i: f"{v[-1].label} {v[-1].label} {v[-1].text}"
            for i, v in self._versions.items()
            if ks is None or v[-1].kind in ks
        }
        return _rank_text(docs, q, k)

    # ---------------------------------------------------- episodes, access
    def add_episode(self, episode: Episode) -> Episode:
        if episode.id in self._episodes:
            raise DuplicateId(episode.id)
        stored = episode if episode.occurred_at else replace(episode, occurred_at=self._clock())
        self._episodes[episode.id] = stored
        return stored

    def episodes(
        self,
        task_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int | None = None,
    ) -> list[Episode]:
        eps = [
            e
            for e in self._episodes.values()
            if (task_id is None or e.task_id == task_id)
            and (since is None or e.occurred_at >= since)
            and (until is None or e.occurred_at < until)
        ]
        eps.sort(key=lambda e: (e.occurred_at, e.id))
        if limit is not None:
            eps = eps[-limit:] if limit > 0 else []
        return eps

    def get_episode(self, episode_id: str) -> Episode | None:
        return self._episodes.get(episode_id)

    def episode_search(self, query: str, k: int) -> list[ScoredId]:
        q = set(tokens(query))
        if k <= 0 or not q:
            return []
        return _rank_text({i: e.content for i, e in self._episodes.items()}, q, k)

    def log_access(
        self, node_ids: Iterable[str], reason: AccessReason, task_id: str | None = None
    ) -> None:
        ids = list(node_ids)
        for i in ids:
            if i not in self._versions:
                raise NotFound(i)
        now = self._clock()
        for i in ids:
            self._access[i].append(AccessEvent(i, now, AccessReason(reason), task_id))

    def access_history(self, node_id: str) -> list[AccessEvent]:
        return list(self._access.get(node_id, []))

    def close(self) -> None:
        return None
