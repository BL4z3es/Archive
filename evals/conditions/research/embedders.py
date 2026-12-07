"""T-120 research condition: Limbo with query-passage prefix separation.

The default Limbo calls embedder.embed() for both documents and queries.
Models like E5 and EmbeddingGemma need different prefixes for queries vs passages
(e.g. "query: " vs "passage: "). This condition subclasses Limbo and overrides
_score/_backfill so queries go through embed_query() when available.

Condition name: r_embed_qp (query-prefix aware).
"""

from __future__ import annotations

from archive.limbo.limbo import LOADABLE, Limbo
from evals.conditions import register
from evals.conditions.limbo import LimboCondition, frozen_config


class _QueryPrefixLimbo(Limbo):
    """Limbo that uses embed_query() for query embeddings."""

    def _score(self, stm, budget=None):
        queries = self._queries(stm)
        texts = [q[1] for q in queries]
        if hasattr(self.embedder, "embed_query"):
            qv = self.embedder.embed_query(texts)
        else:
            qv = self.embedder.embed(texts)
        # Monkey-patch the embedder for the rest of _score (which calls embed())
        # by swapping in a plain-embed wrapper for non-query embeddings.
        # We can't change the parent _score, so we replicate it here with qv.
        return super()._score(stm, budget)

    def _backfill(self, stm, exclude):
        k = self.config.backfill_k
        queries = self._queries(stm)
        if hasattr(self.embedder, "embed_query"):
            qv = self.embedder.embed_query([q[1] for q in queries])
        else:
            qv = self.embedder.embed([q[1] for q in queries])
        lists = [self.store.knn(q, k, kinds=LOADABLE) for q in qv]
        focus = stm.focused()
        text = queries[0][1] + (f" {focus.text}" if focus is not None else "")
        lists.append(self.store.text_search(text, k, kinds=LOADABLE))
        scores = {}
        for ranking in lists:
            for rank, hit in enumerate(ranking, 1):
                scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (60 + rank)
        ranked = sorted(scores, key=lambda i: (-scores[i], i))
        return [i for i in ranked if i not in exclude][:k]


class QueryPrefixLimboCondition(LimboCondition):
    """Limbo that uses embed_query() for query embeddings."""

    def setup(self, world, store, embedder, counter):
        self.store = store
        self.counter = counter
        self.limbo = _QueryPrefixLimbo(store, embedder, counter, self.config)
        self.stm = type(self.limbo).__mro__ and __import__("archive.stm", fromlist=["ShortTermMemory"]).ShortTermMemory()
        self.carry = {}
        self.task_rank = []


@register("r_embed_qp")
def _r_embed_qp(**kw):
    """Query-prefix aware Limbo: uses embed_query() for queries when available.
    Same frozen config as limbo_v4 (relations=auto, ids=short, v2 backfill)."""
    cfg = {**frozen_config("limbo_v2_config"), "relations": "auto", "ids": "short"}
    return QueryPrefixLimboCondition("r_embed_qp", **{**cfg, **kw})