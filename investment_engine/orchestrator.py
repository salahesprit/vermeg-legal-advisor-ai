"""Orchestrateur : compatibilité investissement + moteur juridique inchangé.

Ce module réutilise les fonctions publiques de Query_assistant sans le modifier.
Pour les questions non-investissement, délégation directe à answer().
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from investment_engine.compatibility.context_formatter import (
    format_compatibility_block,
)
from investment_engine.detector.investment_detector import analyze_investment_question
from investment_engine.llm_context import (
    build_investment_legal_prompt,
    prepare_articles_for_llm,
)
from investment_engine.models import CompatibilityReport, InvestmentAnalysis


def _run_legal_pipeline(
    question: str,
    years: Optional[list],
    use_llm: bool,
    compatibility_block: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Legacy Compatibility path: Hybrid without RetrievalPlan (P16).

    Production Control Plane uses ``investment_engine.agents.retrieval.run_legal_retrieval``.
    This helper still calls ``hybrid_search(question)`` directly for the older
    investment-detector orchestrator. Do not remove while callers remain.
    """
    del compatibility_block  # réservé analyse interne — jamais envoyé au LLM

    from Query_assistant import (
        DEBUG,
        LegalAssistantEngine,
        call_llm_if_available,
        detect_intent,
        print_debug_report,
    )
    from rag_context import detect_question_type

    engine = LegalAssistantEngine.get()
    intent: Dict[str, Any] = detect_intent(question)
    intent["_use_llm"] = use_llm
    # Sélection LLM (seuil 0.07) faite dans investment_engine.llm_context
    intent["_defer_rerank_threshold"] = True
    if years:
        intent["years"] = years
        intent["is_comparison"] = intent["is_comparison"] or len(years) >= 2
        intent["question_type"] = detect_question_type(question, intent)

    payloads = engine.hybrid_search(question, intent)

    if intent.get("comparison_retrieval"):
        articles = payloads
        prompt_builder = None
    else:
        articles = prepare_articles_for_llm(payloads)
        prompt_builder = build_investment_legal_prompt

    from investment_engine.response_preparation import NO_LEGAL_CONTEXT_RESPONSE

    if not articles:
        if DEBUG:
            print_debug_report(question, intent, [], "", None, "n/a")
        return NO_LEGAL_CONTEXT_RESPONSE, intent

    if prompt_builder is not None:
        prompt = prompt_builder(question, articles)
    else:
        from Query_assistant import build_adaptive_prompt, build_comparison_view

        comparison_view = ""
        if intent.get("is_comparison"):
            comparison_view = build_comparison_view(articles, intent)
        prompt = build_adaptive_prompt(question, articles, intent, comparison_view)

    llm_response = None
    llm_model = "n/a"
    if use_llm:
        llm_response, gen_ms, llm_model = call_llm_if_available(prompt)
        intent.setdefault("_debug", {})["generation_time_ms"] = gen_ms

    if DEBUG:
        print_debug_report(question, intent, articles, prompt, llm_response, llm_model)

    if llm_response:
        return llm_response, intent

    return (
        prompt
        + "\n\n# ---> Aucune cle ANTHROPIC_API_KEY / librairie `anthropic` detectee : "
          "copiez ce prompt dans Claude / GPT / un modele local.",
        intent,
    )


def answer_with_investment_context(
    question: str,
    years: Optional[list] = None,
    use_llm: bool = True,
    *,
    return_analysis: bool = False,
) -> Any:
    """Point d'entrée principal du module investissement.

    1. Analyse géographique (si question investissement)
    2. Pipeline RAG existant (retrieval + rerank)
    3. Sélection / fusion / prompt juridique (sans injection géo)
    """
    analysis = analyze_investment_question(question)

    if not analysis.is_investment or analysis.report is None:
        from Query_assistant import answer
        response = answer(question, years=years, use_llm=use_llm)
        if return_analysis:
            return response, analysis
        return response

    # Bloc compatibilité : analyse interne uniquement (pas injecté dans le prompt)
    _ = format_compatibility_block(analysis.report)
    response, _intent = _run_legal_pipeline(
        question,
        years=years,
        use_llm=use_llm,
        compatibility_block=None,
    )

    if return_analysis:
        return response, analysis
    return response


def report_to_json(report: CompatibilityReport) -> str:
    """Sérialise le rapport de compatibilité en JSON."""
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


# Réexport pour compatibilité tests / imports existants
from investment_engine.coherence_orchestrator import (  # noqa: E402
    answer_with_geographic_coherence,
    analyze_geographic_coherence,
)
