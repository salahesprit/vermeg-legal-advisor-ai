"""Agent Investissement — loi / décrets investissement, extraction structurée."""

from __future__ import annotations

from typing import Any, Optional

from investment_engine.agents.base import AgentResult
from investment_engine.agents.investment_extraction import build_investment_rich_extraction
from investment_engine.agents.retrieval import collections_from_intent, run_legal_retrieval
from investment_engine.compact_report import extract_legal_facts, has_exploitable_legal_facts


def run(
    question: str,
    *,
    years: Optional[list] = None,
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[dict] = None,
    verbose: bool = False,
) -> AgentResult:
    """Pipeline agent investissement : retrieval loi/décrets → faits exploitables."""
    articles, intent = run_legal_retrieval(
        question,
        years,
        retrieval_plan=retrieval_plan,
        response_intent=response_intent,
        domain="investment",
        guidance_answers=guidance_answers,
        verbose=verbose,
    )
    from investment_engine.agents.advantage_lifecycle_trace import (
        adv_lifecycle_enabled,
        log_chunks,
        log_rich_extraction,
        log_structured_advantages,
    )

    if adv_lifecycle_enabled(verbose):
        log_chunks(articles, domain="investment")

    legal_facts = extract_legal_facts(articles, domain="investment", snippet_extraction=True)

    rich_extraction = build_investment_rich_extraction(
        articles, question, facts=legal_facts,
    )

    if adv_lifecycle_enabled(verbose):
        log_rich_extraction(rich_extraction, domain="investment")
        log_structured_advantages(rich_extraction, domain="investment")

    # Aligner LegalFacts sur l'extraction riche pour le merge / harmonizer
    if rich_extraction.get("financial_aids"):
        legal_facts.financial_aids = list(rich_extraction["financial_aids"])
    if rich_extraction.get("advantages"):
        legal_facts.advantages = list(
            dict.fromkeys(list(legal_facts.advantages or []) + list(rich_extraction["advantages"]))
        )
    if rich_extraction.get("conditions"):
        legal_facts.conditions = list(rich_extraction["conditions"])
    if rich_extraction.get("withdrawal_conditions"):
        legal_facts.withdrawal_conditions = list(rich_extraction["withdrawal_conditions"])
    if rich_extraction.get("sources"):
        legal_facts.sources = list(
            dict.fromkeys(list(legal_facts.sources or []) + list(rich_extraction["sources"]))
        )

    intent["_agent"] = "investment"
    has_content = has_exploitable_legal_facts(legal_facts) or bool(
        rich_extraction.get("advantages") or rich_extraction.get("conditions")
    )

    return AgentResult(
        domain="investment",
        question=question,
        facts=legal_facts,
        articles=articles,
        sources=list(legal_facts.sources or []),
        rich_extraction=rich_extraction,
        intent=intent,
        collections_queried=collections_from_intent(intent),
        has_exploitable_content=has_content,
    )
