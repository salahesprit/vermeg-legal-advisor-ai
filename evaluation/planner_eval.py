"""Planner-stage evaluation."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from evaluation.metrics import average
from evaluation.pipeline_probe import ProbeResult


def evaluate_planner(probe: ProbeResult, sample: Dict[str, Any]) -> Dict[str, Any]:
    plan = probe.plan or {}
    expected_domain = (sample.get("expected_domain") or "").strip().lower()
    expected_cadre = (sample.get("expected_cadre") or "").strip().lower()
    expected_collection = (sample.get("expected_collection") or "").strip().lower()

    domains = [str(d).lower() for d in (plan.get("domains") or [])]
    cadre = str(plan.get("cadre_key") or "").lower()
    derived = str(plan.get("derived_search_query") or "")
    primary = str(plan.get("primary_query") or "")
    original = str(plan.get("original_question") or sample.get("question") or "")

    domain_ok = (not expected_domain) or (expected_domain in domains) or (
        expected_domain == str(plan.get("primary_domain") or "").lower()
    )
    cadre_ok = (not expected_cadre) or (cadre == expected_cadre)

    tags = [str(t).lower() for t in (sample.get("expected_tags") or [])]
    tag_hits = sum(1 for t in tags if t and t in derived.lower())
    tag_coverage = (tag_hits / len(tags)) if tags else None

    return {
        "sample_id": probe.sample_id,
        "original_question": original,
        "primary_query": primary,
        "derived_search_query": derived,
        "derived_len": len(derived),
        "primary_preserved": primary.strip() == original.strip()
        or original.strip() in derived,
        "cadre_key": plan.get("cadre_key"),
        "domains": plan.get("domains"),
        "primary_domain": plan.get("primary_domain"),
        "intention_phrases": plan.get("intention_phrases"),
        "expected_domain": sample.get("expected_domain"),
        "expected_cadre": sample.get("expected_cadre"),
        "expected_collection": sample.get("expected_collection"),
        "domain_match": bool(domain_ok),
        "cadre_match": bool(cadre_ok),
        "tag_coverage": tag_coverage,
        "planner_latency_ms": probe.timings.planner_ms,
        "error": probe.error,
        "collection_hint": expected_collection,
    }


def aggregate_planner(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    return {
        "n": n,
        "domain_match_rate": average(1.0 if r.get("domain_match") else 0.0 for r in rows),
        "cadre_match_rate": average(1.0 if r.get("cadre_match") else 0.0 for r in rows),
        "avg_tag_coverage": average(r.get("tag_coverage") for r in rows),
        "avg_derived_len": average(r.get("derived_len") for r in rows),
        "avg_planner_latency_ms": average(r.get("planner_latency_ms") for r in rows),
        "primary_preserved_rate": average(
            1.0 if r.get("primary_preserved") else 0.0 for r in rows
        ),
    }
