"""Probe production APIs with timing — no production code changes."""

from __future__ import annotations

import contextlib
import io
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class StageTimings:
    planner_ms: float = 0.0
    hybrid_ms: float = 0.0
    llm_prepare_ms: float = 0.0
    total_ms: float = 0.0


@dataclass
class ProbeResult:
    sample_id: str
    question: str
    timings: StageTimings = field(default_factory=StageTimings)
    plan: Dict[str, Any] = field(default_factory=dict)
    intent: Dict[str, Any] = field(default_factory=dict)
    pre_rerank: List[Dict[str, Any]] = field(default_factory=list)
    post_rerank: List[Dict[str, Any]] = field(default_factory=list)
    llm_articles: List[Dict[str, Any]] = field(default_factory=list)
    llm_answer: str = ""
    error: str = ""
    offline: bool = False


def _plan_to_dict(plan: Any) -> Dict[str, Any]:
    return {
        "original_question": getattr(plan, "original_question", ""),
        "primary_query": getattr(plan, "primary_query", ""),
        "derived_search_query": getattr(plan, "derived_search_query", ""),
        "cadre_key": getattr(plan, "cadre_key", ""),
        "domains": list(getattr(plan, "domains", ()) or []),
        "primary_domain": getattr(plan, "primary_domain", ""),
        "intention_phrases": list(getattr(plan, "intention_phrases", ()) or []),
        "plan_type": getattr(plan, "plan_type", ""),
        "multi_agent": bool(getattr(plan, "multi_agent", False)),
        "forbid_modes": list(getattr(plan, "forbid_modes", ()) or []),
    }


def probe_offline(sample: Dict[str, Any]) -> ProbeResult:
    """Synthetic probe for framework smoke tests (no Qdrant / models)."""
    q = sample["question"]
    gold = list(sample.get("expected_articles") or [])
    pre = []
    post = []
    for i, aid in enumerate(gold + ["2099-999"]):
        year, _, num = str(aid).partition("-")
        if not num:
            num = str(aid).replace("art_", "")
            year = "2025"
        row = {
            "fiscal_year": int(year) if year.isdigit() else 2025,
            "article_number": num,
            "article": num,
            "rrf_score": round(0.05 - i * 0.005, 4),
            "rerank_score": round(0.9 - i * 0.1, 4),
            "_collection": sample.get("expected_collection") or "lois_finances_tn_2025",
            "chunk_text": f"Texte article {aid} relatif à {q}",
            "theme": f"Article {aid}",
        }
        pre.append(dict(row, rerank_score=None))
        post.append(row)
    # Shuffle order slightly: put gold[0] second in pre, first in post
    if len(pre) >= 2:
        pre[0], pre[1] = pre[1], pre[0]

    return ProbeResult(
        sample_id=str(sample["id"]),
        question=q,
        timings=StageTimings(planner_ms=1.0, hybrid_ms=2.0, llm_prepare_ms=0.5, total_ms=3.5),
        plan={
            "original_question": q,
            "primary_query": q,
            "derived_search_query": q + " " + " ".join(sample.get("expected_tags") or []),
            "cadre_key": sample.get("expected_cadre") or "business_fiscal",
            "domains": [sample.get("expected_domain") or "finance"],
            "primary_domain": sample.get("expected_domain") or "finance",
            "intention_phrases": list(sample.get("expected_tags") or []),
            "plan_type": "standard",
            "multi_agent": False,
            "forbid_modes": [],
        },
        intent={
            "_debug": {
                "top5_before_rerank": pre[:5],
                "_all_reranked": post,
                "_all_reranked_top5": post[:5],
            },
            "_retrieval_context": {
                "rerank_query": q + " petites moyennes entreprises PME",
                "embedding_query": q,
                "original_question": q,
            },
            "legal_domain": sample.get("expected_domain") or "finance",
        },
        pre_rerank=pre,
        post_rerank=post,
        llm_articles=post[:2],
        llm_answer="",
        offline=True,
    )


def probe_live(
    sample: Dict[str, Any],
    *,
    run_llm: bool = False,
) -> ProbeResult:
    """Run production Control Plane → retrieval (read-only evaluation)."""
    from investment_engine.control_plane import prepare_control_plane
    from investment_engine.agents.retrieval import run_legal_retrieval

    t0 = time.perf_counter()
    result = ProbeResult(sample_id=str(sample["id"]), question=sample["question"])
    try:
        t_plan = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            bundle = prepare_control_plane(
                sample["question"],
                knowledge_state=None,
                context_answers=sample.get("guidance_answers") or {},
            )
        result.timings.planner_ms = (time.perf_counter() - t_plan) * 1000.0
        result.plan = _plan_to_dict(bundle.retrieval_plan)

        t_hyb = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            articles, intent = run_legal_retrieval(
                sample["question"],
                years=sample.get("years"),
                retrieval_plan=bundle.retrieval_plan,
                response_intent=bundle.response_intent,
                guidance_answers=sample.get("guidance_answers") or {},
                verbose=False,
            )
        result.timings.hybrid_ms = (time.perf_counter() - t_hyb) * 1000.0
        # prepare is inside run_legal_retrieval; approximate prepare share as residual N/A
        result.timings.llm_prepare_ms = 0.0
        result.intent = dict(intent or {})
        dbg = (intent or {}).get("_debug") or {}
        result.pre_rerank = list(dbg.get("top5_before_rerank") or [])
        post = list(dbg.get("_all_reranked") or dbg.get("top5_after_rerank") or articles or [])
        result.post_rerank = post
        result.llm_articles = list(articles or [])

        if run_llm and not sample.get("skip_llm"):
            t_llm = time.perf_counter()
            # Deterministic path: do not call external LLM by default.
            # Optional hook left for future; keep empty unless caller injects.
            result.timings.llm_prepare_ms = (time.perf_counter() - t_llm) * 1000.0
            result.llm_answer = ""
    except Exception as exc:  # noqa: BLE001 — evaluation must continue
        result.error = f"{type(exc).__name__}: {exc}"
    result.timings.total_ms = (time.perf_counter() - t0) * 1000.0
    return result


def probe_sample(
    sample: Dict[str, Any],
    *,
    offline: bool = False,
    run_llm: bool = False,
) -> ProbeResult:
    if offline:
        return probe_offline(sample)
    return probe_live(sample, run_llm=run_llm)
