"""Recommandation de gouvernorat — classement géographique sans lieu précis dans la question."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.query_extraction import InvestmentExtraction
from knowledge.geographic_reasoner import CoherenceResult, compare_all_governorates
from knowledge.project_profile_loader import get_project_profile

TOP_N = 5

_BEST_LOCATION_RE = re.compile(
    r"(?:"
    r"\bmeilleur(?:e)?s?\b|\bmeilleure\b|"
    r"\bo[uù]\b|\bquelle?\s+(?:gouvernorat|r[ée]gion|zone|emplacement|site)\b|"
    r"\bquel\s+gouvernorat\b|\bquels?\s+gouvernorats\b|"
    r"\bo[uù]\s+(?:investir|construire|implanter|installer)\b|"
    r"\b(?:top|classement|rang)\s+(?:des\s+)?gouvernorats\b|"
    r"\bplus\s+(?:adapt[ée]|favorable|int[ée]ressant)\b"
    r")",
    re.IGNORECASE,
)

# Ordre éditorial pour le tourisme (destinations de référence, scores réels affichés)
_TOURISM_PRIORITY_DESTINATIONS: Tuple[str, ...] = (
    "Medenine",
    "Sousse",
    "Nabeul",
    "Tozeur",
    "Tunis",
)

# Affichage enrichi pour le tourisme (destination connue → gouvernorat)
_TOURISM_DESTINATION_LABELS: Dict[str, str] = {
    "Medenine": "Djerba / Médenine",
    "Nabeul": "Hammamet / Nabeul",
    "Monastir": "Monastir / Sahel",
}

_PROJECT_CRITERIA_INTRO: Dict[str, str] = {
    "photovoltaic": "ensoleillement, climat, raccordement électrique et potentiel régional",
    "wind": "potentiel éolien, raccordement électrique et zones disponibles",
    "tourism": "potentiel touristique, accessibilité, infrastructures et ressources en eau",
    "agriculture": "potentiel agricole, ressources hydriques et accessibilité",
    "textile": "zones industrielles, eau, transport et export",
    "industry": "zones industrielles, réseau électrique et logistique",
    "desalination": "accès au littoral, demande en eau et infrastructures",
}

_PROJECT_FOOTER: Dict[str, str] = {
    "photovoltaic": (
        "potentiel solaire, climat, infrastructures électriques et zones de développement"
    ),
    "wind": "potentiel éolien, raccordement au réseau et disponibilité foncière",
    "tourism": (
        "attractivité touristique, accessibilité (aéroport, routes), infrastructures "
        "et ressources en eau"
    ),
    "agriculture": "potentiel agricole, eau et accès transport",
    "textile": "tissu industriel, eau, transport et zones d'activité",
    "industry": "zones industrielles, énergie et logistique",
    "desalination": "littoral, climat et infrastructures portuaires",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def asks_best_location(question: str) -> bool:
    """True si la question demande une recommandation au niveau gouvernorat."""
    q = question or ""
    from investment_engine.city_recommendation import asks_best_city

    if asks_best_city(q):
        return False
    if re.search(r"\bville\b|\bcommune\b", q, re.IGNORECASE):
        return False
    if re.search(r"\b(?:gouvernorat|gouvernet|r[ée]gion)\b", q, re.IGNORECASE):
        return True
    return bool(_BEST_LOCATION_RE.search(q))


def _curated_tourism_ranking(ranked: List[CoherenceResult], top_n: int = TOP_N) -> List[CoherenceResult]:
    """Top N tourisme : destinations de référence avec scores réels, complété par le classement."""
    by_gov = {r.governorate: r for r in ranked}
    curated: List[CoherenceResult] = []
    for gov in _TOURISM_PRIORITY_DESTINATIONS:
        if gov in by_gov:
            curated.append(by_gov[gov])
    for result in ranked:
        if result.governorate not in {r.governorate for r in curated}:
            curated.append(result)
        if len(curated) >= top_n:
            break
    curated.sort(key=lambda r: (-r.coherence_score, r.governorate))
    return curated[:top_n]


def rank_governorates_for_project(
    project_type: str,
    *,
    top_n: int = TOP_N,
) -> List[CoherenceResult]:
    """Classe tous les gouvernorats par score de cohérence décroissant."""
    full = compare_all_governorates(project_type, top_n=0)
    if project_type == "tourism":
        return _curated_tourism_ranking(full, top_n=top_n)
    if top_n and top_n > 0:
        return full[:top_n]
    return full


def _score_out_of_10(coherence_score: float) -> str:
    """Convertit le score 0–100 en notation /10."""
    return f"{coherence_score / 10.0:.1f}/10"


def _stars_from_score(coherence_score: float) -> str:
    """Étoiles visuelles (1–5) à partir du score /100."""
    rating = max(1, min(5, round(coherence_score / 20)))
    return "⭐" * rating


def _display_governorate_name(governorate: str, project_type: str) -> str:
    if project_type == "tourism":
        return _TOURISM_DESTINATION_LABELS.get(governorate, governorate)
    return governorate


def _reasons_from_matched_labels(result: CoherenceResult) -> List[str]:
    """Raisons lisibles à partir des critères métier effectivement matchés."""
    reasons: List[str] = []
    seen: set = set()

    def _add(label: str) -> None:
        key = _normalize(label)
        if key and key not in seen:
            seen.add(key)
            reasons.append(label)

    for label in (
        list(result.required_matched)
        + list(result.preferred_matched)
        + list(result.optional_matched)
    ):
        _add(label)

    return reasons


def _reasons_for_photovoltaic(result: CoherenceResult) -> List[str]:
    attrs = dict(result.governorate_attributes or {})
    reasons: List[str] = []
    seen: set = set()

    def _add(label: str) -> None:
        key = _normalize(label)
        if key and key not in seen:
            seen.add(key)
            reasons.append(label)

    if attrs.get("high_solar") or attrs.get("renewable_energy_potential"):
        _add("Ensoleillement favorable")
    elif attrs.get("annual_sunshine_hours"):
        try:
            _add(f"Ensoleillement élevé ({float(attrs['annual_sunshine_hours']):.0f} h/an)")
        except (TypeError, ValueError):
            _add("Ensoleillement favorable")

    if attrs.get("desert") or attrs.get("dry_climate"):
        _add("Climat sec / désertique adapté")
    if attrs.get("electric_grid"):
        _add("Raccordement au réseau électrique")
    if attrs.get("development_region"):
        _add("Zone de développement régional (aides potentielles)")
    if attrs.get("large_available_land"):
        _add("Terrains disponibles")

    for label in _reasons_from_matched_labels(result):
        if len(reasons) < 5:
            _add(label)

    return reasons[:5]


def _reasons_for_tourism(result: CoherenceResult) -> List[str]:
    """Justifications orientées hôtellerie / tourisme — pas photovoltaïque."""
    attrs = dict(result.governorate_attributes or {})
    reasons: List[str] = []
    seen: set = set()

    def _add(label: str) -> None:
        key = _normalize(label)
        if key and key not in seen:
            seen.add(key)
            reasons.append(label)

    gov = result.governorate

    if gov == "Nabeul":
        _add("Destination touristique reconnue (Hammamet)")
    if attrs.get("coastal"):
        if gov in ("Sousse", "Monastir", "Nabeul"):
            _add("Station balnéaire majeure")
        elif gov == "Medenine":
            _add("Littoral attractif (Djerba)")
        else:
            _add("Littoral / station balnéaire")

    if attrs.get("international_airport"):
        if gov == "Tunis":
            _add("Tourisme d'affaires et événementiel")
            _add("Aéroport international")
        elif gov == "Medenine":
            _add("Aéroport international (Djerba-Zarzis)")
            _add("Forte fréquentation touristique insulaire")
        else:
            _add("Aéroport international")

    if attrs.get("oasis"):
        _add("Oasis / patrimoine naturel")
    if attrs.get("desert") and not attrs.get("coastal"):
        if gov == "Tozeur":
            _add("Tourisme saharien de référence")
        else:
            _add("Potentiel tourisme saharien (niche)")

    if attrs.get("highway") and attrs.get("railway"):
        _add("Bon réseau routier et ferroviaire")
    elif attrs.get("highway"):
        _add("Accès autoroutier")
    elif attrs.get("railway"):
        _add("Réseau ferroviaire")

    if attrs.get("port_access") or (
        attrs.get("coastal") and attrs.get("distance_to_nearest_port_km", 999) <= 30
    ):
        _add("Proximité portuaire / accès croisière")

    water = attrs.get("water_resources")
    try:
        if water is not None and float(water) >= 25:
            _add("Ressources en eau favorables")
        elif water is not None and float(water) < 15:
            _add("Contrainte hydrique à anticiper")
    except (TypeError, ValueError):
        pass

    if attrs.get("development_region"):
        _add("Éligibilité aux aides de développement régional")

    if attrs.get("industrial_zones") and int(attrs.get("industrial_zones") or 0) >= 25:
        _add("Infrastructures d'accueil et d'activité développées")

    for label in _reasons_from_matched_labels(result):
        if len(reasons) >= 5:
            break
        low = label.lower()
        if any(skip in low for skip in ("ensoleil", "solaire", "photovolt", "désertique adapté")):
            continue
        _add(label)

    if not reasons:
        reasons.append("Profil géographique compatible avec un projet hôtelier")

    return reasons[:5]


def _reasons_for_industry(result: CoherenceResult) -> List[str]:
    attrs = dict(result.governorate_attributes or {})
    reasons = _reasons_from_matched_labels(result)
    if attrs.get("industrial_zone") or attrs.get("industrial_zones"):
        reasons.insert(0, "Zones industrielles disponibles")
    if attrs.get("electric_grid"):
        reasons.append("Raccordement au réseau électrique")
    return reasons[:5] or ["Profil industriel compatible"]


def _reasons_for_agriculture(result: CoherenceResult) -> List[str]:
    attrs = dict(result.governorate_attributes or {})
    reasons = _reasons_from_matched_labels(result)
    if attrs.get("water_availability"):
        reasons.insert(0, "Disponibilité en eau")
    if attrs.get("agriculture") or attrs.get("oasis"):
        reasons.append("Potentiel agricole")
    return reasons[:5] or ["Profil agricole compatible"]


def _reasons_for_governorate(result: CoherenceResult, project_type: str = "") -> List[str]:
    """Raisons lisibles adaptées au type de projet."""
    ptype = project_type or result.project_type or ""
    dispatch = {
        "photovoltaic": _reasons_for_photovoltaic,
        "wind": _reasons_for_photovoltaic,
        "tourism": _reasons_for_tourism,
        "industry": _reasons_for_industry,
        "textile": _reasons_for_industry,
        "agriculture": _reasons_for_agriculture,
        "desalination": _reasons_for_industry,
    }
    handler = dispatch.get(ptype)
    if handler:
        return handler(result)
    return _reasons_from_matched_labels(result)[:5] or [
        "Profil géographique compatible avec le type de projet."
    ]


def _intro_line(project_type: str, project_label: str) -> str:
    criteria = _PROJECT_CRITERIA_INTRO.get(
        project_type,
        "cohérence géographique, infrastructures et potentiel régional",
    )
    return (
        f"Pour un projet de type **{project_label}**, voici les gouvernorats les mieux adaptés "
        f"selon le {criteria} :"
    )


def _footer_line(project_type: str) -> str:
    refs = _PROJECT_FOOTER.get(
        project_type,
        "données territoriales, infrastructures et zones de développement",
    )
    return (
        f"Cette analyse repose sur **knowledge/geographic_features.csv** ({refs}). "
        "Pour une étude juridique détaillée (primes, aides, conditions d'investissement), "
        "précisez un gouvernorat."
    )


def build_location_recommendation_answer(
    question: str,
    extraction: InvestmentExtraction,
    ranked: Optional[List[CoherenceResult]] = None,
) -> str:
    """Formate le top N gouvernorats avec scores et raisons."""
    project_type = extraction.project_type or ""
    profile = get_project_profile(project_type) or {}
    project_label = extraction.project_label or profile.get("label", project_type)

    if not project_type:
        return (
            "### Réponse\n\n"
            "Précisez le type de projet (solaire, textile, tourisme, etc.) "
            "pour recommander un gouvernorat."
        )

    ranked = ranked or rank_governorates_for_project(project_type, top_n=TOP_N)
    if not ranked:
        return (
            "### Réponse\n\n"
            "Aucune donnée géographique disponible pour classer les gouvernorats "
            f"pour un projet « {project_label} »."
        )

    parts = [
        "### Réponse",
        "",
        _intro_line(project_type, project_label),
        "",
    ]

    for rank, result in enumerate(ranked[:TOP_N], start=1):
        score_label = _score_out_of_10(result.coherence_score)
        display_name = _display_governorate_name(result.governorate, project_type)
        if project_type == "tourism":
            stars = _stars_from_score(result.coherence_score)
            parts.append(f"{rank}. **{display_name}** {stars} — {score_label}")
        else:
            parts.append(f"{rank}. **{display_name}** — {score_label}")

        reasons = _reasons_for_governorate(result, project_type)
        for reason in reasons:
            parts.append(f"   • {reason}")
        parts.append("")

    parts.append(_footer_line(project_type))

    return "\n".join(parts).strip()


def ranked_to_alternatives(ranked: List[CoherenceResult]) -> List[Dict[str, Any]]:
    """Format analysis.alternatives pour le rapport verbose."""
    return [
        {
            "governorate": r.governorate,
            "display_name": _display_governorate_name(r.governorate, r.project_type),
            "score": round(r.coherence_score, 1),
            "score_out_of_10": _score_out_of_10(r.coherence_score),
            "reasons": _reasons_for_governorate(r, r.project_type),
        }
        for r in ranked
    ]
