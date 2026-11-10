"""Ranking parameters (ARCHITECTURE §5). Changing a default is eval-gated (R11)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RankParams:
    rrf_k: int = 60
    n_per_retriever: int = 50
    w_imp: float = 0.5
    # days; None = no decay (semantic facts: their validity interval handles staleness)
    half_life_days: dict[str, float | None] = field(
        default_factory=lambda: {
            "semantic": None,
            "procedural": 180.0,
            "episodic": 30.0,
            "summary": 90.0,
        }
    )
    graph_depth: int = 2
    entity_link_threshold: float = 0.75  # word_similarity(entity name, query), folded
    # HNSW search breadth. Measured at 100k memories (manager, T-023 review): ef 100 with
    # a 4x over-fetch agreed with the exact top 10 on 67% of results; ef 1000 with 20x on
    # 96%, for about 7 ms more per vector query.
    hnsw_ef_search: int = 1000
    # T-023 (H-20): candidate caps that keep recall flat as a tenant grows. They bound the work
    # per retriever; below them the retrievers return exactly what the uncapped queries would.
    vector_overfetch: int = 20  # HNSW inner LIMIT = overfetch x n (the filter runs after the scan)
    fulltext_cap: int = 2000  # rows ranked per candidate source (tsquery, trigram)
    fulltext_rare_df: int = 1500  # a term matching more rows than this does not pick candidates
    graph_fanout: int = 50  # entities kept per hop, best first


DEFAULT = RankParams()
