"""CrossEncoder / rerank-stage evaluation."""

from __future__ import annotations

from typing import Any, Dict, Sequence

from evaluation.ids import article_ids_from_payloads, gold_id_set
from evaluation.metrics import (
    aggregate_metric_dicts,
    mrr,
    ranking_positions,
    retrieval_metric_bundle,
    score_average,
    top_k_accuracy,
)
from evaluation.pipeline_probe import ProbeResult


def evaluate_rerank(probe: ProbeResult, sample: Dict[str, Any]) -> Dict[str, Any]:
    gold = gold_id_set(sample.get("expected_articles") or [])
    before_pool = probe.pre_rerank or []
    after_pool = probe.post_rerank or probe.llm_articles or []
    before_ids = article_ids_from_payloads(before_pool)
    after_ids = article_ids_from_payloads(after_pool)

    before_metrics = retrieval_metric_bundle(before_ids, gold)
    after_metrics = retrieval_metric_bundle(after_ids, gold)
    before_pos = ranking_positions(before_ids, gold)
    after_pos = ranking_positions(after_ids, gold)

    mrr_before = before_metrics["mrr"]
    mrr_after = after_metrics["mrr"]

    ctx = (probe.intent or {}).get("_retrieval_context") or {}
    return {
        "sample_id": probe.sample_id,
        "before_ids": before_ids[:15],
        "after_ids": after_ids[:15],
        "before_first_hit_rank": before_pos["first_hit_rank"],
        "after_first_hit_rank": after_pos["first_hit_rank"],
        "rank_delta": (
            None
            if before_pos["first_hit_rank"] is None or after_pos["first_hit_rank"] is None
            else before_pos["first_hit_rank"] - after_pos["first_hit_rank"]
        ),
        "mrr_before": mrr_before,
        "mrr_after": mrr_after,
        "mrr_improvement": mrr_after - mrr_before,
        "top1_before": before_metrics.get("top1_accuracy"),
        "top1_after": after_metrics.get("top1_accuracy"),
        "top3_before": before_metrics.get("top3_accuracy"),
        "top3_after": after_metrics.get("top3_accuracy"),
        "avg_rerank_score": score_average(after_pool, "rerank_score"),
        "ce_query": ctx.get("rerank_query") or "",
        "hybrid_latency_ms": probe.timings.hybrid_ms,
        "error": probe.error,
        **{f"after_{k}": v for k, v in after_metrics.items()},
    }


def aggregate_rerank(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = [
        "mrr_before",
        "mrr_after",
        "mrr_improvement",
        "top1_before",
        "top1_after",
        "top3_before",
        "top3_after",
        "avg_rerank_score",
        "after_recall@5",
        "after_precision@5",
        "hybrid_latency_ms",
    ]
    return aggregate_metric_dicts(rows, keys)
