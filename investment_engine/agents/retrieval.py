"""Retrieval juridique — peut forcer le domaine (finance / investment / exchange)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from investment_engine.domain_detection import LegalDomain
from investment_engine.llm_context import prepare_articles_for_llm


def run_legal_retrieval(
    question: str,
    years: Optional[list] = None,
    *,
    retrieval_plan: Any,
    response_intent: Any,
    domain: Optional[LegalDomain] = None,
    retrieval_ctx_dict: Optional[Dict[str, Any]] = None,
    passage_mode: Optional[str] = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    verbose: bool = False,
    _trace_retrieval: bool = False,
    **extra: Any,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Production Hybrid entry (Control Plane).

    Hybrid Search receives exclusively ``retrieval_plan.derived_search_query``
    with ``_retrieval_plan_authoritative=True``. LLM prepare receives
    ``retrieval_plan.original_question``. Does not rebuild the plan.
    """
    from Query_assistant import LegalAssistantEngine, detect_intent
    from rag_context import detect_question_type
    from investment_engine.retrieval_strategy import (
        apply_strategy_to_intent,
        print_rag_debug,
        rag_debug_enabled,
    )
    from investment_engine.response_intent import apply_response_intent

    if retrieval_plan is None:
        raise ValueError("run_legal_retrieval requires the published RetrievalPlan")
    if response_intent is None:
        raise ValueError("run_legal_retrieval requires the published ResponseIntent")

    strategy = retrieval_plan
    search_question = retrieval_plan.derived_search_query

    engine = LegalAssistantEngine.get()
    intent: Dict[str, Any] = detect_intent(
        search_question,
        response_intent=response_intent,
    )
    intent["_defer_rerank_threshold"] = True
    intent["_original_question"] = retrieval_plan.original_question
    intent["_retrieval_plan_authoritative"] = True
    intent["_planned_parallel_queries"] = list(retrieval_plan.parallel_queries)
    intent["_comparison_subjects"] = list(getattr(retrieval_plan, "comparison_subjects", None) or [])
    intent["_plan_type"] = getattr(retrieval_plan, "plan_type", "") or ""
    intent = apply_response_intent(intent, response_intent)
    if passage_mode:
        intent["_rerank_passage_mode"] = passage_mode

    intent = apply_strategy_to_intent(intent, strategy, domain=domain)

    if domain:
        intent["legal_domain"] = domain
        intent["is_exchange"] = domain == "exchange"
        if domain == "finance":
            intent["is_tre_general"] = False
            if strategy.suppress_tre_dual_default:
                intent["is_tre_general"] = False
        elif domain == "investment":
            intent["is_exchange"] = False
            intent["_force_investment_retrieval"] = True
        elif domain == "company":
            intent["is_exchange"] = False
            intent["_force_company_retrieval"] = True
            intent["is_company_law"] = True
        elif domain == "exchange":
            from knowledge.exchange_topics import detect_question_topic

            intent["exchange_topic"] = detect_question_topic(
                strategy.original_question or question
            )

    if retrieval_ctx_dict is not None:
        intent["_precomputed_retrieval_context"] = retrieval_ctx_dict
    if years:
        intent["years"] = years
        intent["is_comparison"] = intent.get("is_comparison") or len(years) >= 2
        intent["question_type"] = detect_question_type(search_question, intent)

    if rag_debug_enabled(verbose) or _trace_retrieval:
        intent["_trace_retrieval"] = True
        intent.setdefault("_trace_stages", [])
        if rag_debug_enabled(verbose):
            print_rag_debug(strategy, intent=intent, stage="avant hybrid_search")

    payloads = engine.hybrid_search(search_question, intent)
    if intent.get("comparison_retrieval"):
        articles = payloads
    else:
        articles = prepare_articles_for_llm(
            payloads,
            question=retrieval_plan.original_question,
            intent=intent,
            retrieval_plan=retrieval_plan,
            guidance_answers=guidance_answers,
            verbose=verbose,
        )

    if rag_debug_enabled(verbose):
        print_rag_debug(
            strategy,
            intent=intent,
            articles=articles,
            collections=collections_from_intent(intent),
            stage="après hybrid_search / rerank",
        )

    return articles, intent


def collections_from_intent(intent: Dict[str, Any]) -> List[str]:
    """Collections effectivement interrogées (debug / verbose)."""
    dbg = intent.get("_debug") or {}
    queried = dbg.get("collections_queried")
    if isinstance(queried, list) and queried:
        return list(queried)
    return []
