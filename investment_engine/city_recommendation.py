"""Recommandation de ville — classement territorial pour l'investissement."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.city_brief import compute_city_project_score
from investment_engine.query_extraction import InvestmentExtraction
from knowledge.city_loader import city_display_name, load_all_cities
from knowledge.project_profile_loader import get_project_profile

TOP_N = 5

_BEST_CITY_RE = re.compile(
    r"(?:"
    r"\bmeilleur(?:e)?s?\s+villes?\b|"
    r"\bmeilleure\s+ville\b|"
    r"\bquelle\s+ville\b|\bquelles\s+villes\b|"
    r"\bquelle\s+commune\b|\bmeilleur\s+endroit\b.*\bville\b|"
    r"\bo[uù]\s+(?:investir|construire|implanter).*\bville\b"
    r")",
    re.IGNORECASE,
)

_TOURISM_PRIORITY_CITIES: Tuple[str, ...] = (
    "djerba",
    "hammamet",
    "sousse",
    "el_kantoui",
    "monastir",
    "tozeur",
    "tunis",
    "tabarka",
    "nefta",
)

_PROJECT_CRITERIA_INTRO: Dict[str, str] = {
    "photovoltaic": "ensoleillement local, climat et potentiel solaire",
    "wind": "potentiel éolien et raccordement électrique",
    "tourism": "attractivité touristique, accessibilité, infrastructures et concurrence hôtelière",
    "agriculture": "sol, eau, pluviométrie et cultures dominantes",
    "textile": "zones industrielles, transport et coût foncier",
    "industry": "zones industrielles, logistique et réseau électrique",
    "desalination": "accès littoral, demande en eau et infrastructures portuaires",
}

_PROJECT_FOOTER: Dict[str, str] = {
    "photovoltaic": "ensoleillement, température et zones de développement régional",
    "wind": "potentiel éolien et disponibilité foncière",
    "tourism": (
        "attractivité touristique, aéroport, plages, occupation hôtelière "
        "et coût foncier"
    ),
    "agriculture": "ressources hydriques, sol et climat local",
    "textile": "tissu industriel et accessibilité",
    "industry": "zones d'activité et logistique",
    "desalination": "littoral et infrastructures",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def asks_best_city(question: str) -> bool:
    """True si la question demande une recommandation au niveau ville."""
    q = question or ""
    if re.search(r"\bgouvernorat", q, re.IGNORECASE):
        return False
    if _BEST_CITY_RE.search(q):
        return True
    if re.search(r"\bville\b", q, re.IGNORECASE) and re.search(
        r"\b(?:meilleur|meilleure|quelle|quelles|o[uù])\b", q, re.IGNORECASE
    ):
        return True
    return False


def _score_out_of_10(score: float) -> str:
    return f"{score / 10.0:.1f}/10"


def _stars_from_score(score: float) -> str:
    rating = max(1, min(5, round(score / 20)))
    return "⭐" * rating


def _curated_tourism_ranking(
    ranked: List[Tuple[Dict[str, Any], float]],
    top_n: int = TOP_N,
) -> List[Tuple[Dict[str, Any], float]]:
    by_id = {str(c.get("id")): (c, s) for c, s in ranked}
    curated: List[Tuple[Dict[str, Any], float]] = []
    for city_id in _TOURISM_PRIORITY_CITIES:
        if city_id in by_id:
            curated.append(by_id[city_id])
    for item in ranked:
        cid = str(item[0].get("id"))
        if cid not in {str(c.get("id")) for c, _ in curated}:
            curated.append(item)
        if len(curated) >= top_n:
            break
    curated.sort(key=lambda x: (-x[1], city_display_name(x[0])))
    return curated[:top_n]


def rank_cities_for_project(
    project_type: str,
    *,
    top_n: int = TOP_N,
) -> List[Tuple[Dict[str, Any], float]]:
    """Classe les villes indexées par score projet décroissant."""
    scored: List[Tuple[Dict[str, Any], float]] = []
    for record in load_all_cities().values():
        score = compute_city_project_score(record, project_type)
        scored.append((record, score))
    scored.sort(key=lambda x: (-x[1], city_display_name(x[0])))
    if project_type == "tourism":
        return _curated_tourism_ranking(scored, top_n=top_n)
    if top_n and top_n > 0:
        return scored[:top_n]
    return scored


def _reasons_for_city(city: Dict[str, Any], project_type: str) -> List[str]:
    reasons: List[str] = []
    tourism = city.get("tourism") or {}
    transport = city.get("transport") or {}
    economy = city.get("economy") or {}
    climate = city.get("climate") or {}
    inv = city.get("investment") or {}
    features = city.get("features") or {}

    if project_type == "tourism":
        if tourism.get("score"):
            reasons.append(f"Score touristique : {float(tourism['score']):.1f}/10")
        if tourism.get("beach"):
            reasons.append("Plages / station balnéaire")
        if transport.get("international_airport"):
            name = transport.get("airport_name") or "Aéroport international"
            reasons.append(name)
        elif transport.get("airport"):
            reasons.append("Aéroport")
        for attr in (tourism.get("attractions") or [])[:2]:
            reasons.append(str(attr))
        if tourism.get("occupancy_rate"):
            reasons.append(
                f"Occupation hôtelière estimée : {float(tourism['occupancy_rate']) * 100:.0f} %"
            )
        if economy.get("competition") or tourism.get("competition"):
            comp = economy.get("competition") or tourism.get("competition")
            reasons.append(f"Concurrence : {comp}")
    elif project_type in ("photovoltaic", "wind"):
        if climate.get("sunshine_hours"):
            reasons.append(f"Ensoleillement : {climate['sunshine_hours']:.0f} h/an")
        if features.get("desert"):
            reasons.append("Zone désertique — fort potentiel solaire")
        if inv.get("regional_development"):
            reasons.append("Zone de développement régional")
    elif project_type in ("industry", "textile"):
        if inv.get("industrial_zone"):
            reasons.append("Zone industrielle / d'activité")
        if transport.get("port"):
            reasons.append("Accès portuaire")
        if transport.get("highway"):
            reasons.append("Accès autoroutier")
    elif project_type == "agriculture":
        if features.get("oasis"):
            reasons.append("Oasis / agriculture irriguée")
        if climate.get("rainfall_mm") and float(climate["rainfall_mm"]) > 300:
            reasons.append(f"Pluviométrie favorable ({climate['rainfall_mm']:.0f} mm/an)")

    if not reasons:
        reasons.append("Profil territorial compatible avec le type de projet")
    return reasons[:5]


def build_city_recommendation_answer(
    question: str,
    extraction: InvestmentExtraction,
    ranked: Optional[List[Tuple[Dict[str, Any], float]]] = None,
) -> str:
    """Formate le top N villes avec scores et raisons."""
    project_type = extraction.project_type or ""
    profile = get_project_profile(project_type) or {}
    project_label = extraction.project_label or profile.get("label", project_type)

    if not project_type:
        return (
            "### Réponse\n\n"
            "Précisez le type de projet (hôtel, solaire, textile, etc.) "
            "pour recommander une ville."
        )

    ranked = ranked or rank_cities_for_project(project_type, top_n=TOP_N)
    if not ranked:
        return (
            "### Réponse\n\n"
            "Aucune ville indexée dans la base territoriale. "
            "Exécutez `scripts/build_city_knowledge.py` pour enrichir les données."
        )

    criteria = _PROJECT_CRITERIA_INTRO.get(
        project_type,
        "cohérence territoriale, infrastructures et potentiel local",
    )
    parts = [
        "### Réponse",
        "",
        (
            f"Pour un projet de type **{project_label}**, voici les villes les mieux adaptées "
            f"selon le {criteria} :"
        ),
        "",
    ]

    for rank, (city, score) in enumerate(ranked[:TOP_N], start=1):
        name = city_display_name(city)
        gov = city.get("governorate", "")
        score_label = _score_out_of_10(score)
        if project_type == "tourism":
            stars = _stars_from_score(score)
            parts.append(f"{rank}. **{name}** ({gov}) {stars} — {score_label}")
        else:
            parts.append(f"{rank}. **{name}** ({gov}) — {score_label}")

        for reason in _reasons_for_city(city, project_type):
            parts.append(f"   • {reason}")
        parts.append("")

    refs = _PROJECT_FOOTER.get(project_type, "données territoriales indexées par ville")
    parts.append(
        f"Cette analyse repose sur **knowledge/cities/tunisia_cities.json** ({refs}). "
        "Pour une étude juridique détaillée (primes, aides, conditions d'investissement), "
        "précisez une ville ou un gouvernorat."
    )
    return "\n".join(parts).strip()


def ranked_cities_to_alternatives(
    ranked: List[Tuple[Dict[str, Any], float]],
) -> List[Dict[str, Any]]:
    return [
        {
            "city": city_display_name(city),
            "city_id": city.get("id"),
            "governorate": city.get("governorate"),
            "score": score,
        }
        for city, score in ranked
    ]
