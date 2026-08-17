"""Hybrid / retrieval-stage evaluation."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from evaluation.ids import article_ids_from_payloads, gold_id_set
from evaluation.metrics import (
    aggregate_metric_dicts,
    retrieval_metric_bundle,
    score_average,
)
from evaluation.pipeline_probe import ProbeResult


def evaluate_hybrid(probe: ProbeResult, sample: Dict[str, Any]) -> Dict[str, Any]:
    gold = gold_id_set(sample.get("expected_articles") or [])
    # Prefer post-RRF pre-CE pool when available; else post-rerank / llm articles
    pool = probe.pre_rerank or probe.post_rerank or probe.llm_articles
    predicted = article_ids_from_payloads(pool)
    metrics = retrieval_metric_bundle(predicted, gold)

    expected_collection = (sample.get("expected_collection") or "").strip().lower()
    collections = []
    for row in pool[:20]:
        c = str(row.get("_collection") or row.get("collection") or "").lower()
        if c:
            collections.append(c)
    collection_hit = (
        (not expected_collection)
        or any(expected_collection in c or c in expected_collection for c in collections)
    )

    return {
        "sample_id": probe.sample_id,
        "predicted_ids": predicted[:20],
        "gold_ids": sorted(gold),
        "n_retrieved": len(pool),
        "collections_top": collections[:10],
        "collection_match": bool(collection_hit),
        "avg_rrf_score": score_average(pool, "rrf_score"),
        "avg_retrieval_score": score_average(pool, "rrf_score")
        or score_average(pool, "final_score"),
        "hybrid_latency_ms": probe.timings.hybrid_ms,
        "error": probe.error,
        **metrics,
    }


def aggregate_hybrid(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = [
        "recall@1",
        "recall@3",
        "recall@5",
        "recall@10",
        "precision@5",
        "mrr",
        "hit_rate@5",
        "hit_rate@10",
        "top1_accuracy",
        "top3_accuracy",
        "avg_rrf_score",
        "avg_retrieval_score",
        "hybrid_latency_ms",
        "n_retrieved",
    ]
    agg = aggregate_metric_dicts(rows, keys)
    if rows:
        agg["collection_match_rate"] = sum(
            1.0 if r.get("collection_match") else 0.0 for r in rows
        ) / len(rows)
    return agg
