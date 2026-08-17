"""Extraction structurée et classification des questions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from investment_engine.geo.geo_level import GeoKnowledgeLevel

from investment_engine.domain_detection import (
    detect_legal_domain,
    domain_to_mode,
    is_exchange_question,
    is_finance_question,
)
from investment_engine.geo.governorate_extractor import extract_governorate
from knowledge.project_profile_loader import detect_project_type, get_project_profile

QuestionMode = Literal[
    "investment_project",
    "finance_general",
    "exchange_general",
    "recommend_location",
    "recommend_city",
    "compare_governorates",
    "compare_legal",
]

ComparisonKind = Literal["legal", "project", "city", "investment"]

__all__ = [
    "InvestmentExtraction",
    "QuestionMode",
    "extract_investment_query",
    "enrich_exchange_intent",
    "is_exchange_question",
    "is_finance_question",
    "is_specialized_mono_extraction",
]


@dataclass
class InvestmentExtraction:
    """Entités extraites avant toute analyse."""

    question: str
    project_type: Optional[str] = None
    project_label: str = ""
    sector: str = ""
    activity: str = ""
    governorate: Optional[str] = None
    city: Optional[str] = None
    city_id: Optional[str] = None
    geo_level: GeoKnowledgeLevel = "governorate"
    mode: QuestionMode = "finance_general"
    recommend_location: bool = False
    recommend_city: bool = False
    compare_governorates: bool = False
    comparison_governorates: List[str] = field(default_factory=list)
    comparison_project_types: List[str] = field(default_factory=list)
    comparison_kind: Optional[ComparisonKind] = None
    is_complete: bool = False
    error_message: str = ""


def is_specialized_mono_extraction(extraction: Any) -> bool:
    """True when InvestmentExtraction selects a specialized mono pipeline.

    Shared by RetrievalPlanner (plan.multi_agent publish) and the Router's
    no-plan compatibility fallback. When a RetrievalPlan is published, the
    Router must honor plan.multi_agent / forbid_modes and must not re-decide
    from this predicate.
    """
    if extraction is None:
        return False
    mode = getattr(extraction, "mode", None)
    if mode in (
        "investment_project",
        "recommend_city",
        "recommend_location",
        "compare_governorates",
        "compare_legal",
    ):
        return True
    if getattr(extraction, "recommend_city", False) or getattr(
        extraction, "recommend_location", False
    ):
        return True
    if getattr(extraction, "compare_governorates", False):
        return True
    return False


def enrich_exchange_intent(intent: Dict[str, Any], question: str) -> Dict[str, Any]:
    """Ajoute le topic changes à l'intent."""
    if not intent.get("is_exchange"):
        return intent
    from knowledge.exchange_topics import detect_question_topic

    intent = dict(intent)
    topic = detect_question_topic(question)
    intent["exchange_topic"] = topic
    intent["exchange_facet"] = {"id": topic}
    return intent


def extract_investment_query(question: str) -> InvestmentExtraction:
    """Extrait le mode, le type de projet, la ville et le gouvernorat si présents."""
    from investment_engine.geo.city_extractor import extract_city_record
    from knowledge.city_loader import city_display_name, city_governorate

    city_record = extract_city_record(question)
    city_name = city_display_name(city_record) if city_record else None
    city_id = str(city_record.get("id") or "") if city_record else None

    governorate = extract_governorate(question)
    if city_record:
        governorate = city_governorate(city_record) or governorate

    project_type = detect_project_type(question)
    profile = get_project_profile(project_type) if project_type else None

    extraction = InvestmentExtraction(
        question=question,
        project_type=project_type,
        governorate=governorate,
        city=city_name,
        city_id=city_id or None,
    )

    from investment_engine.geo.geo_level import resolve_geo_knowledge_level

    geo_level = resolve_geo_knowledge_level(
        question,
        city_record=city_record,
        governorate=governorate,
    )
    extraction.geo_level = geo_level
    if geo_level == "governorate":
        # Analyse régionale : geographic_features.csv (pas la fiche commune)
        extraction.city = None
        extraction.city_id = None
    elif city_record and not city_name:
        extraction.city = city_display_name(city_record)
        extraction.city_id = str(city_record.get("id") or "") or None

    domain = detect_legal_domain(question)
    extraction.mode = domain_to_mode(domain)  # type: ignore[assignment]

    def _finalize() -> InvestmentExtraction:
        """Exchange prime sur les heuristiques finance/investissement."""
        if domain == "exchange" and extraction.mode not in (
            "compare_governorates",
            "compare_legal",
            "recommend_city",
            "recommend_location",
        ):
            extraction.mode = "exchange_general"  # type: ignore[assignment]
        return extraction

    from investment_engine.geo.governorate_extractor import extract_governorates
    from investment_engine.governorate_comparison import asks_governorate_comparison

    comparison_govs = extract_governorates(question)
    if (
        project_type
        and profile is not None
        and len(comparison_govs) >= 2
        and asks_governorate_comparison(question)
    ):
        extraction.project_label = profile.get("label", project_type)
        extraction.sector = str(profile.get("sector", "") or "")
        extraction.activity = extraction.project_label
        extraction.comparison_governorates = comparison_govs
        extraction.compare_governorates = True
        extraction.comparison_kind = "city"
        extraction.mode = "compare_governorates"  # type: ignore[assignment]
        extraction.is_complete = True
        return _finalize()

    if domain == "investment" and governorate and project_type and profile is not None:
        extraction.project_label = profile.get("label", project_type)
        extraction.sector = str(profile.get("sector", "") or "")
        extraction.activity = extraction.project_label
        if extraction.geo_level == "city" and city_record:
            extraction.city = city_display_name(city_record)
            extraction.city_id = str(city_record.get("id") or "") or None
        extraction.is_complete = True
        return _finalize()

    # Lieu + type de projet + question de viabilité (« bon investissement ? »)
    from investment_engine.domain_detection import _INVESTMENT_VIABILITY_RE

    if (
        project_type
        and profile is not None
        and (governorate or city_record)
        and _INVESTMENT_VIABILITY_RE.search(question)
    ):
        extraction.project_label = profile.get("label", project_type)
        extraction.sector = str(profile.get("sector", "") or "")
        extraction.activity = extraction.project_label
        extraction.mode = "investment_project"  # type: ignore[assignment]
        if extraction.geo_level == "city" and city_record:
            extraction.city = city_display_name(city_record)
            extraction.city_id = str(city_record.get("id") or "") or None
        extraction.is_complete = True
        return _finalize()

    if (
        project_type
        and profile is not None
        and not governorate
        and not city_name
    ):
        from investment_engine.city_recommendation import asks_best_city
        from investment_engine.location_recommendation import asks_best_location

        if asks_best_city(question):
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
            extraction.recommend_city = True
            extraction.geo_level = "city"
            extraction.mode = "recommend_city"  # type: ignore[assignment]
            extraction.is_complete = True
            return _finalize()

        if asks_best_location(question):
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
            extraction.recommend_location = True
            extraction.geo_level = "governorate"
            extraction.mode = "recommend_location"  # type: ignore[assignment]
            extraction.is_complete = True
            return _finalize()

    # Cas 3b — cumul multi-corpus (investissement + LF, export + ZDR…)
    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    if is_cumulative_benefits_question(question) and domain != "exchange":
        extraction.mode = "finance_general"  # type: ignore[assignment]
        extraction.is_complete = True
        return _finalize()

    # Cas 4 — comparaison juridique sans géographie (TVA 2024/2026, PV vs tourisme, etc.)
    from knowledge.comparison_extraction import (
        extract_dual_comparison_subjects,
        has_comparison_keyword,
        is_legal_comparison_question,
        is_pure_legal_investment_question,
        is_year_comparison,
    )

    if is_legal_comparison_question(question):
        dual = extract_dual_comparison_subjects(question)
        # Exchange dual A/B (incl. when primary domain is investment but question
        # is still an exchange ask) keeps exchange_general for renderer family.
        if (
            dual is not None
            and not is_year_comparison(question)
            and (domain == "exchange" or is_exchange_question(question))
        ):
            extraction.mode = "exchange_general"  # type: ignore[assignment]
            extraction.comparison_kind = "legal"
            extraction.is_complete = True
            extraction.project_label = f"{dual.label_a} vs {dual.label_b}"
            return extraction

        extraction.mode = "compare_legal"  # type: ignore[assignment]
        extraction.comparison_kind = "legal"
        extraction.is_complete = True
        if dual and not is_year_comparison(question):
            from knowledge.comparison_extraction import detect_comparison_projects

            side_a, side_b = detect_comparison_projects(dual)
            extraction.comparison_project_types = [
                t for t in (side_a.project_type, side_b.project_type) if t
            ]
            extraction.comparison_kind = "project"
            extraction.project_type = None
            extraction.project_label = f"{side_a.label} vs {side_b.label}"
        elif project_type and profile is not None:
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
        return _finalize()

    # Cas 3 — question juridique investissement sans localisation
    if is_pure_legal_investment_question(question) and domain != "exchange":
        extraction.mode = "finance_general"  # type: ignore[assignment]
        extraction.is_complete = True
        if project_type and profile is not None:
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
        return _finalize()

    # Projet identifié sans lieu → pipeline juridique (Qdrant), pas d'erreur géo
    if (
        project_type
        and profile is not None
        and not governorate
        and not city_name
        and domain != "exchange"
    ):
        from knowledge.comparison_extraction import investment_requires_geography

        if not investment_requires_geography(question, extraction):
            extraction.mode = "finance_general"  # type: ignore[assignment]
            extraction.is_complete = True
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
            return _finalize()

    if domain in ("exchange", "finance", "company"):
        extraction.is_complete = True
        if project_type and profile is not None:
            extraction.project_label = profile.get("label", project_type)
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
        return _finalize()

    if governorate and not project_type:
        extraction.error_message = (
            "Type de projet non identifié. "
            "Précisez le secteur (solaire, textile, tourisme, etc.)."
        )
    elif project_type and not governorate and not city_name:
        extraction.mode = "finance_general"  # type: ignore[assignment]
        extraction.is_complete = True
        extraction.project_label = profile.get("label", project_type) if profile else project_type or ""
        if profile:
            extraction.sector = str(profile.get("sector", "") or "")
            extraction.activity = extraction.project_label
    else:
        from investment_engine.response_intent import is_procedure_form_question

        if is_procedure_form_question(question):
            # Une démarche est directement recherchable : jamais de demande de
            # précision générique (avantages, gouvernorat, type de projet…).
            extraction.is_complete = True
        else:
            extraction.error_message = (
                "Précisez votre question (ex. avantages fiscaux, investissement, "
                "résident à l'étranger, type de projet et gouvernorat)."
            )
    return _finalize()
