"""Compatibilité — filtrage changes délégué à exchange_topics."""

from __future__ import annotations

from knowledge.exchange_topics import (
    detect_question_topic as detect_exchange_facet,
    exchange_rerank_query,
    filter_candidates_by_topic as filter_exchange_candidates,
    filter_merged_articles_by_topic as filter_merged_articles_by_facet,
)

__all__ = [
    "detect_exchange_facet",
    "exchange_rerank_query",
    "filter_exchange_candidates",
    "filter_merged_articles_by_facet",
]
