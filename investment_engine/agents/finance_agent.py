"""Agent Finance — lois de finances, extraction structurée."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from investment_engine.agents.base import AgentResult
from investment_engine.agents.retrieval import collections_from_intent, run_legal_retrieval
from investment_engine.compact_report import extract_legal_facts, has_exploitable_legal_facts


def _enrich_tre_fiscal_extraction(
    rich_extraction: Dict[str, Any],
    articles: List[Dict[str, Any]],
    question: str,
) -> Dict[str, Any]:
    """Complète les avantages TRE à partir des phrases des chunks (sans inventer d'intitulé)."""
    from knowledge.multi_query_retrieval import is_tre_context
    from knowledge.person_type_extraction import is_tre_person_question
    from investment_engine.agents.fact_classifier import FactType
    from investment_engine.agents.legal_fact_parser import parse_legal_fact
    from investment_engine.legal_references import compact_source_citation

    if not (is_tre_person_question(question) or is_tre_context(question)):
        return rich_extraction

    fiscal = list(rich_extraction.get("fiscal_advantages") or [])
    customs = list(rich_extraction.get("customs_advantages") or [])
    sources: List[str] = []
    for a in articles:
        cite = compact_source_citation(a)
        if cite and cite not in sources:
            sources.append(cite)

    # Phrases candidates ancrées dans le texte indexé
    hint = re.compile(
        r"exon[ée]ration|franchise|abattement|suspension|"
        r"avantages?\s+fiscaux?|droits?\s+et\s+taxes|"
        r"tunisiens?\s+r[ée]sidents?\s+[àa]\s+l['']?[ée]tranger",
        re.I,
    )
    # Écarter les faux positifs (ex. « allocation touristique » hors TRE fiscal)
    noise = re.compile(
        r"allocation\s+touristique|familles?\s+tunisiennes?\s+r[ée]sidentes?"
        r"(?!\s+[àa]\s+l['']?[ée]tranger)|pensions?\s+de\s+retraite",
        re.I,
    )

    seen = {re.sub(r"\s+", " ", (x or "").casefold())[:80] for x in fiscal + customs}
    for article in articles or []:
        blob = " ".join(
            str(article.get(k) or "")
            for k in ("chunk_text", "full_article_text")
        )
        cite = compact_source_citation(article)
        art_sources = [cite] if cite else sources[:3]
        for part in re.split(r"(?<=[.!?])\s+|\n+", blob):
            sentence = re.sub(r"\s+", " ", (part or "").strip())
            if len(sentence) < 40 or not hint.search(sentence):
                continue
            if noise.search(sentence) and not re.search(
                r"tunisiens?\s+r[ée]sidents?\s+[àa]\s+l['']?[ée]tranger",
                sentence,
                re.I,
            ):
                continue
            fact = parse_legal_fact(
                sentence,
                domain="finance",
                sources=art_sources,
                question=question,
                forced_category=FactType.ADVANTAGE,
            )
            if fact is None:
                continue
            display = (fact.text or fact.label or "").strip()
            key = re.sub(r"\s+", " ", display.casefold())[:80]
            if not display or key in seen:
                continue
            seen.add(key)
            kind = (fact.nature or "").casefold()
            if "douan" in kind:
                customs.append(display)
            else:
                fiscal.append(display)

    rich_extraction["fiscal_advantages"] = fiscal
    if customs:
        rich_extraction["customs_advantages"] = customs

    # Exceptions réellement présentes dans le corpus
    corpus = " ".join(
        str(a.get("chunk_text") or a.get("full_article_text") or "")
        for a in articles
    )
    if re.search(r"exclu|ne\s+(?:b[ée]n[ée]ficient|peut)|incessib", corpus, re.I):
        conditions = list(rich_extraction.get("conditions") or [])
        # Conserver une formulation proche du texte si possible
        m = re.search(
            r"([^.]{0,40}(?:exclu|ne\s+b[ée]n[ée]ficient)[^.]{10,120})",
            corpus,
            re.I,
        )
        note = (m.group(1).strip() if m else "").strip(" :;-")
        if not note:
            note = "Certains véhicules et matériels sont exclus."
        if not any(note[:24].casefold() in (c or "").casefold() for c in conditions):
            conditions.append(note)
        rich_extraction["conditions"] = conditions
    return rich_extraction


def _retrieve_finance_articles(
    question: str,
    years: Optional[list],
    *,
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[dict] = None,
    verbose: bool = False,
) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Retrieval finance + renfort PME si la question le demande."""
    from knowledge.pme_retrieval import (
        article_mentions_pme,
        articles_cover_pme_question,
        is_pme_beneficiary_question,
        prioritize_pme_articles,
    )

    articles, intent = run_legal_retrieval(
        question,
        years,
        retrieval_plan=retrieval_plan,
        response_intent=response_intent,
        domain="finance",
        guidance_answers=guidance_answers,
        verbose=verbose,
    )

    if is_pme_beneficiary_question(question):
        articles = prioritize_pme_articles(articles, question=question)
        if articles and not articles_cover_pme_question(articles):
            fallback_q = (
                "avantages fiscaux financiers petites et moyennes entreprises PME "
                "loi de finances exonération crédit investissement"
            )
            extra, _ = run_legal_retrieval(
                fallback_q,
                years,
                retrieval_plan=retrieval_plan,
                response_intent=response_intent,
                domain="finance",
                guidance_answers=guidance_answers,
                verbose=verbose,
            )
            extra = prioritize_pme_articles(extra, question=question)
            if articles_cover_pme_question(extra):
                seen_ids = {a.get("point_id") for a in articles if a.get("point_id")}
                merged = list(articles)
                for art in extra:
                    pid = art.get("point_id")
                    if pid and pid in seen_ids:
                        continue
                    merged.append(art)
                    if pid:
                        seen_ids.add(pid)
                articles = prioritize_pme_articles(merged, question=question)

        if articles_cover_pme_question(articles):
            pme_only = [a for a in articles if article_mentions_pme(a)]
            if pme_only:
                articles = pme_only

    return articles, intent


def run(
    question: str,
    *,
    years: Optional[list] = None,
    project_type: Optional[str] = None,
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[dict] = None,
    verbose: bool = False,
) -> AgentResult:
    """Pipeline agent finance : retrieval spécialisé → LegalFacts → JSON structuré."""
    articles, intent = _retrieve_finance_articles(
        question,
        years,
        retrieval_plan=retrieval_plan,
        response_intent=response_intent,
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
        log_chunks(articles, domain="finance")

    legal_facts = extract_legal_facts(articles, domain="finance", snippet_extraction=False)

    from investment_engine.investment_finance_synthesis import (
        _has_any_advantage,
        build_rich_extraction_report,
    )

    rich_extraction = build_rich_extraction_report(
        articles,
        question,
        project_type=project_type,
        facts=legal_facts,
    )
    from investment_engine.legal_chunk_compat import should_suppress_tre_investment_seeds

    if not should_suppress_tre_investment_seeds(guidance_answers):
        rich_extraction = _enrich_tre_fiscal_extraction(rich_extraction, articles, question)

    if adv_lifecycle_enabled(verbose):
        log_rich_extraction(rich_extraction, domain="finance")
        log_structured_advantages(rich_extraction, domain="finance")

    # Aligner LegalFacts sur rich_extraction (verbose finance_summary)
    if rich_extraction.get("fiscal_advantages"):
        legal_facts.tax_benefits = list(
            dict.fromkeys(
                list(legal_facts.tax_benefits or [])
                + list(rich_extraction["fiscal_advantages"])
            )
        )
    if rich_extraction.get("financial_advantages"):
        legal_facts.financial_aids = list(
            dict.fromkeys(
                list(legal_facts.financial_aids or [])
                + list(rich_extraction["financial_advantages"])
            )
        )
    if rich_extraction.get("customs_advantages"):
        legal_facts.advantages = list(
            dict.fromkeys(
                list(legal_facts.advantages or [])
                + list(rich_extraction["customs_advantages"])
            )
        )
    if rich_extraction.get("conditions"):
        legal_facts.conditions = list(
            dict.fromkeys(
                list(legal_facts.conditions or [])
                + list(rich_extraction["conditions"])
            )
        )

    sources = list(legal_facts.sources or [])
    intent["_agent"] = "finance"

    return AgentResult(
        domain="finance",
        question=question,
        facts=legal_facts,
        articles=articles,
        sources=sources,
        rich_extraction=rich_extraction,
        intent=intent,
        collections_queried=collections_from_intent(intent),
        has_exploitable_content=(
            has_exploitable_legal_facts(legal_facts)
            or _has_any_advantage(rich_extraction)
        ),
    )
