"""IR / ranking / latency metrics (deterministic)."""

from __future__ import annotations

from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

from evaluation.ids import hit_indices, ids_match


def recall_at_k(predicted: Sequence[str], gold: Set[str], k: int) -> float:
    if not gold or k <= 0:
        return 0.0
    top = list(predicted[:k])
    hits = sum(1 for p in top if ids_match(p, gold))
    return hits / len(gold)


def precision_at_k(predicted: Sequence[str], gold: Set[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top = list(predicted[:k])
    if not top:
        return 0.0
    hits = sum(1 for p in top if ids_match(p, gold))
    return hits / min(k, len(top)) if top else 0.0


def hit_rate_at_k(predicted: Sequence[str], gold: Set[str], k: int) -> float:
    if not gold or k <= 0:
        return 0.0
    return 1.0 if any(ids_match(p, gold) for p in predicted[:k]) else 0.0


def mrr(predicted: Sequence[str], gold: Set[str]) -> float:
    if not gold:
        return 0.0
    for i, p in enumerate(predicted, start=1):
        if ids_match(p, gold):
            return 1.0 / i
    return 0.0


def top_k_accuracy(predicted: Sequence[str], gold: Set[str], k: int) -> float:
    """1 if any gold appears in top-k (alias of hit rate)."""
    return hit_rate_at_k(predicted, gold, k)


def average(values: Iterable[Optional[float]]) -> Optional[float]:
    nums = [float(v) for v in values if v is not None]
    if not nums:
        return None
    return float(mean(nums))


def ranking_positions(
    predicted: Sequence[str],
    gold: Set[str],
) -> Dict[str, Any]:
    hits = hit_indices(list(predicted), gold)
    return {
        "first_hit_rank": (hits[0] + 1) if hits else None,
        "hit_ranks": [h + 1 for h in hits],
        "n_hits": len(hits),
    }


def score_average(items: Sequence[Dict[str, Any]], key: str) -> Optional[float]:
    vals: List[float] = []
    for it in items:
        v = it.get(key)
        if v is None:
            continue
        try:
            vals.append(float(v))
        except (TypeError, ValueError):
            continue
    return average(vals)


def aggregate_metric_dicts(rows: Sequence[Dict[str, Any]], keys: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"n": len(rows)}
    for key in keys:
        out[key] = average(r.get(key) for r in rows)
    return out


def retrieval_metric_bundle(
    predicted: Sequence[str],
    gold: Set[str],
    *,
    ks: Sequence[int] = (1, 3, 5, 10),
) -> Dict[str, float]:
    metrics: Dict[str, float] = {
        "mrr": mrr(predicted, gold),
        "hit_rate@5": hit_rate_at_k(predicted, gold, 5),
        "hit_rate@10": hit_rate_at_k(predicted, gold, 10),
        "precision@5": precision_at_k(predicted, gold, 5),
    }
    for k in ks:
        metrics[f"recall@{k}"] = recall_at_k(predicted, gold, k)
        metrics[f"hit_rate@{k}"] = hit_rate_at_k(predicted, gold, k)
        if k == 1:
            metrics["top1_accuracy"] = top_k_accuracy(predicted, gold, 1)
        if k == 3:
            metrics["top3_accuracy"] = top_k_accuracy(predicted, gold, 3)
    return metrics
