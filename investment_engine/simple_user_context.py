"""Contexte juridique en français simple pour le SLM (utilisateur non expert)."""

from __future__ import annotations

import copy
import re
from typing import List, Optional

from investment_engine.compact_report import LegalFacts, MAX_REPORT_CHARS, INVESTMENT_CONTEXT_MAX_CHARS
from investment_engine.geo_brief import GeographicBrief
from investment_engine.investment_scoring import (
    build_investment_conclusion,
    build_sector_nuance_sentence,
    compute_project_scores,
    format_scores_section,
    humanize_legal_advantages,
)
from investment_engine.project_analyzer import get_project_analyzer
from investment_engine.query_extraction import InvestmentExtraction

_LABELS = {
    "advantages": "Ce que la loi prévoit comme avantages",
    "financial_aids": "Aides et primes possibles",
    "tax_benefits": "Allègements fiscaux mentionnés",
    "conditions": "Conditions à respecter",
    "limits": "Limites et restrictions",
    "procedures": "Démarches administratives",
    "renewable_energy": "Dispositifs énergie / environnement",
    "missing_information": "Points non précisés dans les textes retrouvés",
}


def _bullet_block(title: str, items: List[str], max_items: int = 4) -> List[str]:
    if not items:
        return []
    lines = [title + " :"]
    for item in items[:max_items]:
        lines.append(f"- {item}")
    return lines


def _filter_geo_misapplied_limits(facts: LegalFacts, brief: GeographicBrief) -> LegalFacts:
    """Retire des limites juridiques les contraintes propres à d'autres zones géographiques."""
    if not facts.limits:
        return facts
    attrs = brief.attributes or {}
    site_is_desert = bool(attrs.get("desert"))
    filtered: List[str] = []
    for item in facts.limits:
        norm = (item or "").lower()
        if not site_is_desert and re.search(r"zone\s+d[ée]sert|zone\s+e\b|\bd[ée]sertique\b", norm):
            continue
        if re.search(r"non[- ]?r[ée]sident", norm):
            continue
        filtered.append(item)
    if filtered == facts.limits:
        return facts
    out = copy.copy(facts)
    out.limits = filtered
    return out


def build_simple_legal_context(facts: LegalFacts) -> str:
    """Résume les faits juridiques en langage accessible."""
    sections: List[str] = []

    priority_keys = ("conditions", "limits")
    other_keys = (
        "advantages",
        "financial_aids",
        "tax_benefits",
        "procedures",
        "renewable_energy",
    )

    has_conditions = bool((facts.conditions or []) + (facts.limits or []))
    if has_conditions:
        sections.append(
            "IMPORTANT — reprendre dans la section « Conditions : » de la réponse "
            "toutes les conditions, obligations, restrictions et critères ci-dessous :"
        )
        sections.append("")

    for key in priority_keys + other_keys:
        max_items = 8 if key in priority_keys else 4
        items = getattr(facts, key, []) or []
        block = _bullet_block(_LABELS[key], items, max_items=max_items)
        if block:
            sections.extend(block)
            sections.append("")

    missing = _bullet_block(_LABELS["missing_information"], facts.missing_information, max_items=3)
    if missing:
        sections.extend(missing)
        sections.append("")

    if facts.sources:
        sections.append("Sources juridiques (à reprendre en fin de réponse si utilisées) :")
        for src in facts.sources[:6]:
            sections.append(f"• {src}")

    text = "\n".join(sections).strip()
    if len(text) > MAX_REPORT_CHARS:
        text = text[: MAX_REPORT_CHARS - 40] + "\n… (extrait tronqué pour respecter la limite SLM)"
    return text or "Aucun texte juridique pertinent n'a été retrouvé pour cette question."


def build_structured_legal_context(facts: LegalFacts, brief: GeographicBrief) -> str:
    """Sections juridiques séparées — sans mélange avec la géographie du site."""
    facts = _filter_geo_misapplied_limits(facts, brief)
    sections: List[str] = [
        "=== AVANTAGES JURIDIQUES (extraits RAG uniquement) ===",
    ]
    advantages = humanize_legal_advantages(facts)
    if advantages:
        sections.extend(f"- {item}" for item in advantages)
    else:
        sections.append("- Aucun avantage explicite dans les extraits transmis.")

    sections.extend(["", "=== CONDITIONS D'ÉLIGIBILITÉ (extraits RAG uniquement) ==="])
    if facts.conditions:
        sections.extend(f"- {item}" for item in facts.conditions[:6])
    else:
        sections.append("- Aucune condition d'éligibilité explicite dans les extraits.")

    sections.extend(["", "=== LIMITES FINANCIÈRES (extraits RAG uniquement) ==="])
    financial_limits = [x for x in (facts.limits or []) if re.search(r"plafond|tiers|cumul|million", x, re.I)]
    if financial_limits:
        sections.extend(f"- {item}" for item in financial_limits[:5])
    else:
        sections.append("- Aucune limite financière explicite dans les extraits.")

    sections.extend(["", "=== RESTRICTIONS JURIDIQUES (extraits RAG uniquement) ==="])
    other_limits = [x for x in (facts.limits or []) if x not in financial_limits]
    if other_limits:
        sections.extend(f"- {item}" for item in other_limits[:4])
    else:
        sections.append("- Aucune restriction juridique explicite dans les extraits.")

    if facts.procedures:
        sections.extend(["", "=== PROCÉDURES (extraits RAG uniquement) ==="])
        sections.extend(f"- {item}" for item in facts.procedures[:4])

    if facts.sources:
        sections.extend(["", "=== SOURCES JURIDIQUES INDEXÉES ==="])
        sections.extend(f"• {src}" for src in facts.sources[:6])

    text = "\n".join(sections).strip()
    if len(text) > MAX_REPORT_CHARS // 2:
        text = text[: MAX_REPORT_CHARS // 2 - 40] + "\n… (extrait tronqué)"
    return text


def _format_geographic_analysis_block(brief: GeographicBrief, extraction: InvestmentExtraction) -> str:
    from investment_engine.geo.zone_resolver import resolve_zone, zone_recommendation_label, zone_short_id

    analyzer = get_project_analyzer(brief.project_type)
    zone_info = resolve_zone(brief.governorate) or {}
    zone_label = zone_recommendation_label(brief.governorate)
    zone_id = zone_short_id(str(zone_info.get("zone_id") or ""))
    attrs = brief.attributes or {}

    lines = [
        "=== ANALYSE GEOGRAPHIQUE DU SITE ANALYSÉ ===",
        f"Projet : {extraction.project_label or extraction.project_type}",
        f"Type de projet : {brief.project_type}",
        f"Niveau d'analyse : {'ville (tunisia_cities.json)' if extraction.geo_level == 'city' else 'gouvernorat (geographic_features.csv)'}",
    ]
    if brief.city or extraction.city:
        lines.append(f"Ville analysée : {brief.city or extraction.city}")
    lines.extend([
        f"Gouvernorat analysé : {extraction.governorate}",
        f"Zone homogène : {zone_label} ({zone_id})",
        f"Score de cohérence géographique : {brief.score:.0f}/100",
        "",
        f"{analyzer.climate_section_title} :",
    ])
    if brief.climate:
        lines.extend(f"- {x}" for x in brief.climate[:6])
    else:
        lines.append("- Données climatiques non disponibles.")

    if brief.city or extraction.city:
        from investment_engine.city_brief import format_city_context_block
        from knowledge.city_loader import resolve_city

        city_record = (brief.attributes or {}).get("city_record")
        if not city_record:
            city_record = resolve_city(extraction.city_id or extraction.city or brief.city)
        if city_record:
            lines.append("")
            lines.append(format_city_context_block(city_record, brief.project_type))

    lines.append("")
    lines.append("Atouts géographiques du site :")
    if brief.forces:
        lines.extend(f"- {x}" for x in brief.forces[:5])
    else:
        lines.append("- Aucun atout géographique majeur identifié pour ce type de projet.")

    lines.append("")
    lines.append("Contraintes géographiques du site (à traiter dans « Analyse », PAS comme restriction juridique) :")
    geo_constraints = list(brief.constraints or []) + list(brief.natural_risks or [])
    if geo_constraints:
        lines.extend(f"- {x}" for x in geo_constraints[:6])
    else:
        lines.append("- Aucune contrainte géographique majeure identifiée.")

    missing_profile = list(brief.weaknesses or [])
    if missing_profile:
        lines.append("")
        lines.append("Profil géographique incomplet pour ce type de projet (absences, pas des contraintes du site) :")
        lines.extend(f"- {x}" for x in missing_profile[:4])

    if brief.project_type == "photovoltaic":
        if attrs.get("desert"):
            lines.append("- Le site est en zone désertique : les dispositions légales liées aux zones désertiques peuvent s'appliquer.")
        else:
            lines.append(
                "- Le site N'EST PAS en zone désertique : ne pas appliquer au gouvernorat analysé "
                "les restrictions légales réservées aux zones désertiques (Zone E, etc.)."
            )

    if brief.infrastructures:
        lines.append("")
        lines.append("Infrastructures :")
        lines.extend(f"- {x}" for x in brief.infrastructures[:4])

    lines.append("")
    lines.append("FORMULATION ATTENDUE POUR L'ANALYSE (éviter toute contradiction) :")
    lines.append(f"- {build_sector_nuance_sentence(brief)}")
    lines.append(
        "- NE PAS utiliser de vocabulaire photovoltaïque (potentiel solaire, rendement PV, ensoleillement) "
        "si le type de projet n'est pas photovoltaïque."
    )

    return "\n".join(lines)


def _format_scores_block(brief: GeographicBrief, facts: LegalFacts) -> str:
    scores = compute_project_scores(brief, facts)
    analyzer = get_project_analyzer(brief.project_type)
    return "\n".join([
        "",
        "=== SCORES PRÉ-CALCULÉS (reprendre tels quels dans la réponse) ===",
        format_scores_section(scores, weights=analyzer.weights),
    ])


def _format_conclusion_block(brief: GeographicBrief, facts: LegalFacts) -> str:
    scores = compute_project_scores(brief, facts)
    return "\n".join([
        "",
        "=== CONCLUSION ATTENDUE (reprendre ou adapter légèrement) ===",
        build_investment_conclusion(brief, scores),
    ])


def _format_zone_comparison_block(brief: GeographicBrief) -> str:
    from investment_engine.geo.zone_resolver import zone_recommendation_label

    if not brief.alternatives:
        return ""

    analyzer = get_project_analyzer(brief.project_type)
    project_label = brief.project_label or brief.project_type

    lines = [
        "",
        "=== COMPARAISON DE ZONES (pour ce type de projet) ===",
        f"Site analysé : {brief.governorate} — score {brief.score:.0f}/100",
        f"Zones géographiquement plus favorables ({analyzer.comparison_label}) :",
    ]
    for alt in brief.alternatives[:4]:
        alt_zone = zone_recommendation_label(alt.governorate)
        atouts = ", ".join((alt.required_matched or []) + (alt.preferred_matched or [])[:2])
        atouts_txt = f" — atouts : {atouts}" if atouts else ""
        lines.append(f"- {alt_zone} ({alt.governorate}) : score {alt.score:.0f}/100{atouts_txt}")

    if brief.is_low_score and brief.alternatives:
        best = brief.alternatives[0]
        lines.append(
            f"Synthèse : le gouvernorat de {brief.governorate} présente un potentiel inférieur "
            f"à {best.governorate} pour un projet de type « {project_label} »."
        )
    return "\n".join(lines)


def _format_vigilance_block(brief: GeographicBrief, facts: LegalFacts) -> str:
    analyzer = get_project_analyzer(brief.project_type)
    points: List[str] = []
    seen: set = set()

    def add(item: str) -> None:
        key = item.casefold()
        if key and key not in seen:
            seen.add(key)
            points.append(item)

    for item in analyzer.vigilance_points:
        add(item)
    for item in (brief.constraints or [])[:3]:
        add(f"Contrainte géographique : {item}")
    for item in (brief.weaknesses or [])[:2]:
        add(f"Faiblesse du site : {item}")
    for item in (facts.missing_information or [])[:4]:
        add(item)
    if brief.project_type == "photovoltaic":
        add("Réaliser une étude de raccordement au réseau électrique.")
        add("Vérifier la disponibilité foncière et les autorisations environnementales.")
    add("Vérifier l'éligibilité aux primes et incitations identifiées dans les textes.")

    if not points:
        return ""
    lines = ["", "=== POINTS DE VIGILANCE (géographie + lacunes juridiques) ==="]
    lines.extend(f"- {p}" for p in points[:8])
    return "\n".join(lines)


def _format_recommended_zone(brief: GeographicBrief) -> str:
    """Une seule zone recommandée, avec atouts (pas de liste de gouvernorats)."""
    from investment_engine.geo.zone_resolver import (
        resolve_zone,
        zone_recommendation_label,
        zone_short_id,
    )

    if not brief.alternatives:
        return ""
    best = brief.alternatives[0]
    if best.score <= brief.score:
        return ""

    current_zone = resolve_zone(brief.governorate) or {}
    current_label = zone_recommendation_label(brief.governorate)
    recommended_label = zone_recommendation_label(best.governorate)

    atouts = list(best.required_matched or []) + list(best.preferred_matched or [])
    atouts_txt = ", ".join(atouts[:3]) if atouts else "meilleur profil géographique pour ce type de projet"
    current_zone_id = zone_short_id(str(current_zone.get("zone_id") or brief.governorate))
    return (
        f"Zone recommandée pour ce projet : {recommended_label} "
        f"(plus favorable que {current_label}, site analysé : {current_zone_id}). "
        f"Atouts principaux : {atouts_txt}."
    )


def build_simple_investment_context(
    brief: GeographicBrief,
    facts: LegalFacts,
    extraction: InvestmentExtraction,
) -> str:
    """Contexte investissement structuré : géographie, comparaison de zones, juridique séparé."""
    parts = [
        _format_geographic_analysis_block(brief, extraction),
        _format_zone_comparison_block(brief),
        _format_scores_block(brief, facts),
        build_structured_legal_context(facts, brief),
        _format_vigilance_block(brief, facts),
        _format_conclusion_block(brief, facts),
    ]
    text = "\n".join(p for p in parts if p).strip()
    max_chars = INVESTMENT_CONTEXT_MAX_CHARS
    if len(text) > max_chars:
        text = text[: max_chars - 40] + "\n… (extrait tronqué)"
    return text
