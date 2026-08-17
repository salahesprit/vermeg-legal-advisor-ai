"""Fusion des explications géographiques et juridiques."""

from __future__ import annotations

from typing import List, Optional

from knowledge.geographic_reasoner import CoherenceResult
from knowledge.legal_reasoner import LegalContext


def _format_list(items: List[str]) -> str:
    if not items:
        return "aucun"
    if len(items) == 1:
        return f"« {items[0]} »"
    return ", ".join(f"« {x} »" for x in items[:-1]) + f" et « {items[-1]} »"


def generate_geographic_explanation(result: CoherenceResult) -> str:
    """Explication du score géographique (profil métier VS données réelles)."""
    parts: List[str] = []

    if result.coherence_score >= 70:
        parts.append(
            f"Le projet {result.project_label} est géographiquement cohérent "
            f"avec {result.governorate} (score : {result.coherence_score:.0f}/100)."
        )
    elif result.coherence_score >= 40:
        parts.append(
            f"Le projet {result.project_label} présente une cohérence géographique "
            f"partielle avec {result.governorate} (score : {result.coherence_score:.0f}/100)."
        )
    else:
        parts.append(
            f"Le projet {result.project_label} est peu cohérent géographiquement "
            f"avec {result.governorate} (score : {result.coherence_score:.0f}/100)."
        )

    if result.required_matched:
        parts.append(
            f"Critères obligatoires satisfaits : {_format_list(result.required_matched)}."
        )
    if result.required_missing:
        parts.append(
            f"Critères obligatoires manquants : {_format_list(result.required_missing)}."
        )
    if result.preferred_matched:
        parts.append(
            f"Critères favorables présents : {_format_list(result.preferred_matched)}."
        )
    if result.preferred_missing:
        parts.append(
            f"Critères favorables absents : {_format_list(result.preferred_missing)}."
        )
    if result.excluded_present:
        parts.append(
            f"Facteurs défavorables détectés : {_format_list(result.excluded_present)}."
        )

    if result.reference:
        parts.append(f"Source des données géographiques : {result.reference}.")

    return " ".join(parts)


def generate_legal_explanation(legal: LegalContext) -> str:
    """Explication juridique (avantages, conditions — sans impact sur le score)."""
    if not legal.articles:
        return (
            "Aucun texte juridique pertinent retrouvé pour enrichir l'analyse "
            "(loi d'investissement, décrets, lois de finances)."
        )

    parts: List[str] = [
        f"{len(legal.articles)} texte(s) juridique(s) consulté(s) "
        f"({', '.join(legal.collections_queried)})."
    ]

    if legal.summary_points:
        parts.append(" ".join(legal.summary_points[:4]))

    refs = [a.reference for a in legal.articles[:5]]
    parts.append(f"Références : {'; '.join(refs)}.")

    return " ".join(parts)


def generate_full_explanation(
    geo_result: CoherenceResult,
    legal: Optional[LegalContext] = None,
) -> str:
    """Fusionne justification géographique + juridique."""
    sections = [
        "=== COHERENCE GEOGRAPHIQUE ===",
        generate_geographic_explanation(geo_result),
    ]
    if legal is not None:
        sections.append("")
        sections.append("=== CONTEXTE JURIDIQUE ===")
        sections.append(generate_legal_explanation(legal))
        sections.append(
            "Note : les textes juridiques informent sur les avantages et conditions ; "
            "ils ne modifient pas le score de cohérence géographique."
        )
    return "\n".join(sections)


# Alias compatibilité
def generate_explanation(
    result: CoherenceResult,
    phenomena_by_article=None,
    *,
    project_type: str = "",
    legal: Optional[LegalContext] = None,
) -> str:
    return generate_full_explanation(result, legal=legal)
