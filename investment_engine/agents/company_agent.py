"""Agent Company — Code des sociétés commerciales, extraction structurée."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from investment_engine.agents.base import AgentResult
from investment_engine.agents.procedure_payload import ProcedurePayload
from investment_engine.agents.retrieval import collections_from_intent, run_legal_retrieval
from investment_engine.compact_report import extract_legal_facts, has_exploitable_legal_facts
from investment_engine.legal_references import compact_source_citation


def build_procedure_payloads(
    articles: Optional[Sequence[Dict[str, Any]]],
) -> List[ProcedurePayload]:
    """Domain extraction: company articles → ProcedurePayload DTOs.

    Sole business entry point for structured procedural metadata.
    Delegates Qdrant key mapping to ProcedurePayload.from_article.
    Does not flatten to strings, create LegalFacts, or touch ProcedureFlow/KG.
    """
    return ProcedurePayload.from_articles(articles)


def build_company_rich_extraction(
    articles: List[Dict[str, Any]],
    question: str,
    *,
    facts: Any = None,
) -> Dict[str, Any]:
    """Extraction structurée légère — faits narratifs uniquement (pas de flatten payload).

    Les démarches annotées transitent via build_procedure_payloads → fact_fusion
    → ProcedureFlow (Architecture C).
    """
    procedures = list(getattr(facts, "procedures", None) or [])
    obligations = list(getattr(facts, "obligations", None) or [])
    conditions = list(getattr(facts, "conditions", None) or [])
    sources = list(getattr(facts, "sources", None) or [])

    for article in articles:
        cite = compact_source_citation(article)
        if cite and cite not in sources:
            sources.append(cite)

    return {
        "procedures": procedures,
        "obligations": obligations,
        "conditions": conditions,
        "advantages": list(getattr(facts, "advantages", None) or []),
        "sources": sources,
        "domain": "company",
        "question": question,
    }


def run(
    question: str,
    *,
    years: Optional[list] = None,
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[dict] = None,
    verbose: bool = False,
) -> AgentResult:
    """Pipeline agent sociétés : retrieval company_code → faits / procédures."""
    articles, intent = run_legal_retrieval(
        question,
        years,
        retrieval_plan=retrieval_plan,
        response_intent=response_intent,
        domain="company",
        guidance_answers=guidance_answers,
        verbose=verbose,
    )

    legal_facts = extract_legal_facts(
        articles,
        domain="company",
        snippet_extraction=True,
    )
    rich_extraction = build_company_rich_extraction(
        articles,
        question,
        facts=legal_facts,
    )

    if rich_extraction.get("procedures"):
        legal_facts.procedures = list(
            dict.fromkeys(
                list(legal_facts.procedures or []) + list(rich_extraction["procedures"])
            )
        )
    if rich_extraction.get("sources"):
        legal_facts.sources = list(
            dict.fromkeys(list(legal_facts.sources or []) + list(rich_extraction["sources"]))
        )

    intent["_agent"] = "company"
    procedure_payloads = build_procedure_payloads(articles)
    has_content = has_exploitable_legal_facts(legal_facts) or bool(
        rich_extraction.get("procedures")
        or rich_extraction.get("obligations")
        or procedure_payloads
    )

    return AgentResult(
        domain="company",
        question=question,
        facts=legal_facts,
        articles=articles,
        sources=list(legal_facts.sources or []),
        rich_extraction=rich_extraction,
        intent=intent,
        collections_queried=collections_from_intent(intent),
        has_exploitable_content=has_content,
        procedure_payloads=procedure_payloads,
    )
