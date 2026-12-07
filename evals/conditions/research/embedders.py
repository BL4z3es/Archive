"""T-120 research condition: Limbo with query-passage prefix separation.

The default Limbo calls embedder.embed() for both documents and queries.
Models like E5 and EmbeddingGemma need different prefixes for queries vs passages
(e.g. "query: " vs "passage: "). This condition wraps the embedder so queries
get the query prefix via embed_query() when available, falling back to embed()
for models without a separate query path.

Condition name: r_embed_qp (query-prefix aware).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from evals.conditions import register
from evals.conditions.limbo import LimboCondition


class _QueryAwareEmbedder:
    """Wrapper that routes queries through embed_query() when available."""

    def __init__(self, inner):
        self._inner = inner
        self.embedder_id = inner.embedder_id
        self.dim = inner.dim
        self._has_query = hasattr(inner, "embed_query")

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        return self._inner.embed(texts)

    def embed_query(self, texts: Sequence[str]) -> np.ndarray:
        if self._has_query:
            return self._inner.embed_query(texts)
        return self._inner.embed(texts)


class QueryPrefixLimboCondition(LimboCondition):
    """Limbo that uses embed_query() for query embeddings."""

    def setup(self, world, store, embedder, counter):
        self._orig_embedder = embedder
        self._wrapped = _QueryAwareEmbedder(embedder)
        super().setup(world, store, self._wrapped, counter)


@register("r_embed_qp")
def _r_embed_qp(**kw):
    """Query-prefix aware Limbo: uses embed_query() for queries when available."""
    return QueryPrefixLimboCondition("r_embed_qp", **kw)