"""Détection du type de projet et qualification d'une question investissement."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.geo.governorate_extractor import extract_governorate
from investment_engine.geo.kb_loader import load_governorate_attributes
from investment_engine.geo.zone_resolver import resolve_zone
from investment_engine.models import CompatibilityReport, InvestmentAnalysis
from investment_engine.project_profiles.loader import load_profiles
from investment_engine.scoring.compatibility_scorer import score_compatibility


INVESTMENT_VERBS = (
    "investir",
    "investissement",
    "construire",
    "installer",
    "implanter",
    "creer",
    "créer",
    "ouvrir",
    "lancer",
    "developper",
    "développer",
    "monter",
    "etablir",
    "établir",
)

PROJECT_NOUNS = (
    "usine",
    "projet",
    "centrale",
    "complexe",
    "unité",
    "unite",
    "plateforme",
    "ferme",
    "hotel",
    "hôtel",
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def is_investment_question(question: str) -> bool:
    """True si la question évoque un projet d'investissement avec localisation."""
    normalized = _normalize(question)
    has_verb = any(re.search(rf"\b{re.escape(v)}\b", normalized) for v in INVESTMENT_VERBS)
    has_noun = any(re.search(rf"\b{re.escape(n)}\b", normalized) for n in PROJECT_NOUNS)
    has_location = extract_governorate(question) is not None
    has_project_keyword = detect_project_type(question) is not None
    return has_location and (has_project_keyword or (has_verb and has_noun))


def detect_project_type(question: str) -> Optional[str]:
    """Identifie le profil de projet le plus probable via mots-clés."""
    normalized = _normalize(question)
    profiles = load_profiles()

    best_type: Optional[str] = None
    best_score = 0

    for project_type, profile in profiles.items():
        score = 0
        for keyword in profile.get("keywords", []):
            kw = _normalize(keyword)
            if re.search(rf"\b{re.escape(kw)}\b", normalized):
                score += 2
            elif kw in normalized:
                score += 1
        if score > best_score:
            best_score = score
            best_type = project_type

    if best_score == 0:
        # Fallback : projet industriel générique si « usine » sans mot-clé sectoriel
        if re.search(r"\b(usine|industrie|industriel)\b", normalized):
            return "industry"
        return None
    return best_type


def analyze_investment_question(question: str) -> InvestmentAnalysis:
    """Analyse complète : détection + compatibilité si applicable."""
    if not is_investment_question(question):
        return InvestmentAnalysis(
            is_investment=False,
            question=question,
            detection_reason="Question non identifiée comme projet d'investissement géolocalisé.",
        )

    project_type = detect_project_type(question)
    governorate = extract_governorate(question)

    if not project_type:
        return InvestmentAnalysis(
            is_investment=False,
            question=question,
            detection_reason="Projet d'investissement détecté mais type de projet non identifié.",
        )
    if not governorate:
        return InvestmentAnalysis(
            is_investment=False,
            question=question,
            detection_reason="Projet détecté mais gouvernorat non extrait.",
        )

    attributes = load_governorate_attributes(governorate)
    if not attributes:
        return InvestmentAnalysis(
            is_investment=False,
            question=question,
            detection_reason=f"Gouvernorat « {governorate} » absent de la base géographique.",
        )

    zone_info = resolve_zone(governorate)
    profiles = load_profiles()
    profile = profiles[project_type]

    report = score_compatibility(
        project_type=project_type,
        profile=profile,
        governorate=governorate,
        attributes=attributes,
        zone_info=zone_info,
    )

    return InvestmentAnalysis(
        is_investment=True,
        question=question,
        report=report,
        detection_reason=f"Projet « {profile['label']} » à {governorate}.",
    )
