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
    hnsw_ef_search: int = 100


DEFAULT = RankParams()
