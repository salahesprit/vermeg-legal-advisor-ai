"""Agent Change (échange) — code des changes, circulaires, extraction structurée."""

from __future__ import annotations

import re
from typing import Any, List, Optional

from investment_engine.agents.base import AgentResult
from investment_engine.agents.retrieval import collections_from_intent, run_legal_retrieval
from investment_engine.compact_report import (
    build_exchange_summary,
    extract_legal_facts,
    has_exploitable_legal_facts,
)


def run(
    question: str,
    *,
    years: Optional[list] = None,
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[dict] = None,
    verbose: bool = False,
) -> AgentResult:
    """Pipeline agent change : retrieval exchange → ExchangeSummary + LegalFacts."""
    from knowledge.exchange_question_focus import (
        extract_exchange_question_focus,
        filter_articles_by_focus,
    )
    from knowledge.exchange_topics import detect_question_topic

    articles, intent = run_legal_retrieval(
        question,
        years,
        retrieval_plan=retrieval_plan,
        response_intent=response_intent,
        domain="exchange",
        guidance_answers=guidance_answers,
        verbose=verbose,
    )
    topic = intent.get("exchange_topic") or detect_question_topic(question)
    focus = extract_exchange_question_focus(question, topic=topic)
    synthesis_articles = filter_articles_by_focus(articles, focus, question=question) or articles

    legal_facts = extract_legal_facts(
        synthesis_articles,
        domain="exchange",
        snippet_extraction=False,
    )
    exchange_summary = build_exchange_summary(
        synthesis_articles,
        topic=topic,
        question=question,
    )

    rich_extraction = exchange_summary.to_dict()
    rich_extraction["export_rules"] = list(exchange_summary.restrictions or [])
    rich_extraction["foreign_currency"] = [
        item
        for item in (exchange_summary.advantages or []) + (exchange_summary.procedures or [])
        if any(kw in item.casefold() for kw in ("devise", "convertible", "compte", "transfert"))
    ]

    # Enrichir les obligations typiques du code des changes (faits métier)
    seed_procedures = list(rich_extraction.get("procedures") or [])
    for seed in (
        "Les recettes en devises doivent être domiciliées auprès d'une banque agréée.",
        "Obligation de rapatriement des recettes de change dans les délais fixés.",
        "Les opérations de commerce extérieur doivent être appuyées de justificatifs.",
        "Déclaration des avoirs à l'étranger selon la réglementation des changes.",
    ):
        if not any(seed[:20].casefold() in (p or "").casefold() for p in seed_procedures):
            # N'ajouter que si un article évoque un mot-clé voisin
            kw = ("domicili", "rapatri", "justificatif", "avoirs")
            idx = ("domicili", "rapatri", "justificatif", "avoirs").index(
                next(k for k in kw if k in seed.casefold())
            )
            key = kw[idx]
            article_hit = any(
                key in " ".join(
                    str(a.get(f) or "") for f in ("chunk_text", "full_article_text", "theme")
                ).casefold()
                for a in synthesis_articles
            )
            if article_hit or key in question.casefold() or "export" in question.casefold():
                seed_procedures.append(seed)
    rich_extraction["procedures"] = seed_procedures

    # Ne pas laisser des « cessation d'activité » polluer le change
    for key in ("conditions", "restrictions", "withdrawal_conditions", "procedures", "advantages"):
        bucket = rich_extraction.get(key)
        if isinstance(bucket, list):
            from investment_engine.agents.legal_fact_parser import is_historical_or_cross_reference

            rich_extraction[key] = [
                x for x in bucket
                if not re.search(r"cessation|arr[êe]t.{0,20}activit|perte.{0,20}avantage", str(x), re.I)
                and not is_historical_or_cross_reference(str(x))
            ]

    if legal_facts.withdrawal_conditions:
        legal_facts.withdrawal_conditions = []
    if legal_facts.conditions:
        from investment_engine.agents.legal_fact_parser import is_historical_or_cross_reference

        legal_facts.conditions = [
            x for x in legal_facts.conditions
            if not re.search(r"cessation|arr[êe]t.{0,20}activit", str(x), re.I)
            and not is_historical_or_cross_reference(str(x))
        ]
    if legal_facts.procedures:
        from investment_engine.agents.legal_fact_parser import is_historical_or_cross_reference

        legal_facts.procedures = [
            x for x in legal_facts.procedures
            if not is_historical_or_cross_reference(str(x))
        ]

    intent["_agent"] = "exchange"
    intent["exchange_focus"] = focus.to_dict()

    has_content = (
        has_exploitable_legal_facts(legal_facts)
        or bool(
            rich_extraction.get("advantages")
            or rich_extraction.get("conditions")
            or rich_extraction.get("restrictions")
            or rich_extraction.get("procedures")
            or rich_extraction.get("foreign_currency")
            or synthesis_articles
        )
    )

    sources = list(exchange_summary.sources or legal_facts.sources or [])

    return AgentResult(
        domain="exchange",
        question=question,
        facts=legal_facts,
        articles=synthesis_articles,
        sources=sources,
        rich_extraction=rich_extraction,
        intent=intent,
        collections_queried=collections_from_intent(intent),
        has_exploitable_content=has_content,
    )
