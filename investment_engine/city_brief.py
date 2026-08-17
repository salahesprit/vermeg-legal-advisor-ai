"""Brief territorial ville — enrichissement du brief gouvernorat."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from investment_engine.geo_brief import GeographicBrief, build_geographic_brief
from knowledge.city_loader import (
    city_display_name,
    get_city,
    merged_city_features,
    resolve_city,
)


def _city_forces(city: Dict[str, Any], project_type: str) -> List[str]:
    forces: List[str] = []
    tourism = city.get("tourism") or {}
    transport = city.get("transport") or {}
    economy = city.get("economy") or {}

    if project_type == "tourism":
        score = tourism.get("score")
        if score:
            forces.append(f"Score touristique local : {float(score):.1f}/10")
        for attr in tourism.get("attractions") or []:
            forces.append(f"Atout : {attr}")
        if tourism.get("beach"):
            forces.append("Plages / littoral")
        if tourism.get("unesco"):
            forces.append("Patrimoine UNESCO")
        if transport.get("international_airport"):
            name = transport.get("airport_name") or "Aéroport international"
            forces.append(f"Accès aérien : {name}")
        occ = tourism.get("occupancy_rate")
        if occ:
            forces.append(f"Taux d'occupation hôtelière estimé : {float(occ) * 100:.0f} %")
    elif project_type in ("photovoltaic", "wind"):
        climate = city.get("climate") or {}
        if climate.get("sunshine_hours"):
            forces.append(f"Ensoleillement local : {climate['sunshine_hours']:.0f} h/an")
    elif project_type in ("industry", "textile"):
        inv = city.get("investment") or {}
        if inv.get("industrial_zone"):
            forces.append("Zone industrielle / d'activité")
        if transport.get("port"):
            forces.append("Accès portuaire")

    if economy.get("security"):
        forces.append(f"Sécurité : {economy['security']}")
    return forces[:6]


def _city_weaknesses(city: Dict[str, Any], project_type: str) -> List[str]:
    weaknesses: List[str] = []
    tourism = city.get("tourism") or {}
    economy = city.get("economy") or {}
    transport = city.get("transport") or {}

    if project_type == "tourism":
        if tourism.get("competition") in ("élevée", "elevee", "forte"):
            weaknesses.append("Concurrence hôtelière importante sur le marché local")
        if economy.get("land_cost") in ("élevé", "eleve"):
            weaknesses.append("Coût foncier élevé")
        if not transport.get("international_airport") and transport.get("distance_airport_km", 0) > 40:
            weaknesses.append(
                f"Éloignement de l'aéroport international ({transport.get('distance_airport_km')} km)"
            )
    return weaknesses[:4]


def _city_opportunities(city: Dict[str, Any], project_type: str) -> List[str]:
    opps: List[str] = []
    inv = city.get("investment") or {}
    if inv.get("tourist_zone") and project_type == "tourism":
        opps.append("Zone touristique identifiée — cadre d'implantation hôtelière")
    if inv.get("regional_development"):
        opps.append("Éligibilité potentielle aux dispositifs de développement régional")
    return opps


def _city_infrastructure(city: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    transport = city.get("transport") or {}
    if transport.get("international_airport"):
        lines.append("Aéroport international")
    elif transport.get("airport"):
        lines.append("Aéroport")
    if transport.get("port"):
        lines.append("Port / accès maritime")
    if transport.get("highway"):
        lines.append("Accès autoroutier")
    if transport.get("railway"):
        lines.append("Gare ferroviaire")
    dist = transport.get("distance_airport_km")
    if dist and not transport.get("airport"):
        lines.append(f"Distance aéroport le plus proche : {dist} km")
    return lines


def _city_climate(city: Dict[str, Any]) -> List[str]:
    climate = city.get("climate") or {}
    lines: List[str] = []
    if climate.get("sunshine_hours") is not None:
        lines.append(f"Ensoleillement : {climate['sunshine_hours']:.0f} h/an")
    if climate.get("rainfall_mm") is not None:
        lines.append(f"Pluviométrie : {climate['rainfall_mm']:.0f} mm/an")
    if climate.get("average_temp_c") is not None:
        lines.append(f"Température moyenne : {climate['average_temp_c']:.0f} °C")
    return lines


def compute_city_project_score(city: Dict[str, Any], project_type: str) -> float:
    """Score 0–100 pour une ville et un type de projet."""
    tourism = city.get("tourism") or {}
    climate = city.get("climate") or {}
    transport = city.get("transport") or {}
    inv = city.get("investment") or {}

    if project_type == "tourism":
        base = float(tourism.get("score") or 5.0) * 10.0
        if transport.get("international_airport"):
            base += 5
        if tourism.get("beach"):
            base += 3
        if inv.get("tourist_zone"):
            base += 2
        return min(100.0, base)

    if project_type in ("photovoltaic", "wind"):
        hours = float(climate.get("sunshine_hours") or 2800)
        base = min(100.0, (hours / 3400.0) * 85.0)
        if inv.get("regional_development"):
            base += 5
        return min(100.0, base)

    if project_type in ("industry", "textile"):
        base = 50.0
        if inv.get("industrial_zone"):
            base += 25
        if transport.get("port"):
            base += 10
        if transport.get("highway"):
            base += 5
        return min(100.0, base)

    if project_type == "agriculture":
        base = 45.0
        features = city.get("features") or {}
        if features.get("oasis"):
            base += 20
        rain = climate.get("rainfall_mm")
        if rain and rain > 300:
            base += 10
        return min(100.0, base)

    return float(tourism.get("score") or 5.0) * 10.0


def build_geographic_brief_with_city(
    project_type: str,
    governorate: str,
    city_name_or_id: Optional[str] = None,
    *,
    city_record: Optional[Dict[str, Any]] = None,
) -> GeographicBrief:
    """Brief gouvernorat + surcouche ville."""
    brief = build_geographic_brief(project_type, governorate)
    city = city_record or (resolve_city(city_name_or_id) if city_name_or_id else None)
    if not city:
        return brief

    city_features = merged_city_features(city)
    merged_attrs = dict(brief.attributes or {})
    merged_attrs.update({k: v for k, v in city_features.items() if v is not None})
    merged_attrs["city_record"] = city

    city_score = compute_city_project_score(city, project_type)
    blended_score = round(brief.score * 0.35 + city_score * 0.65, 1)

    city_forces = _city_forces(city, project_type)
    city_weaknesses = _city_weaknesses(city, project_type)
    city_opps = _city_opportunities(city, project_type)
    city_infra = _city_infrastructure(city)
    city_climate = _city_climate(city)

    return GeographicBrief(
        governorate=brief.governorate,
        project_type=brief.project_type,
        project_label=brief.project_label,
        score=blended_score,
        forces=(city_forces or brief.forces)[:6],
        weaknesses=(city_weaknesses + brief.weaknesses)[:6],
        constraints=list(brief.constraints),
        opportunities=(city_opps + brief.opportunities)[:6],
        infrastructures=(city_infra or brief.infrastructures)[:6],
        climate=(city_climate or brief.climate)[:6],
        natural_risks=list(brief.natural_risks),
        is_low_score=blended_score < 40.0,
        alternatives=list(brief.alternatives),
        attributes=merged_attrs,
        coherence_result=brief.coherence_result,
        explanation=brief.explanation,
        city=city_display_name(city),
        city_id=str(city.get("id") or ""),
    )


def format_city_context_block(city: Dict[str, Any], project_type: str) -> str:
    """Bloc contexte ville pour le prompt SLM."""
    name = city_display_name(city)
    gov = city.get("governorate", "")
    tourism = city.get("tourism") or {}
    transport = city.get("transport") or {}
    economy = city.get("economy") or {}
    score = compute_city_project_score(city, project_type)

    lines = [
        "=== CONTEXTE VILLE (base territoriale indexée) ===",
        f"Ville analysée : {name}",
        f"Gouvernorat : {gov}",
        f"Score territorial ({project_type}) : {score:.0f}/100",
    ]
    if tourism.get("score"):
        lines.append(f"Score touristique : {float(tourism['score']):.1f}/10")
    if tourism.get("types"):
        lines.append(f"Types de tourisme : {', '.join(tourism['types'])}")
    if tourism.get("attractions"):
        lines.append("Attraits : " + ", ".join(tourism["attractions"][:5]))
    if transport.get("international_airport"):
        lines.append("Aéroport international : oui")
    elif transport.get("airport"):
        lines.append("Aéroport : oui")
    if economy.get("competition"):
        lines.append(f"Concurrence hôtelière : {economy.get('competition') or tourism.get('competition')}")
    if tourism.get("occupancy_rate"):
        lines.append(f"Occupation hôtelière estimée : {float(tourism['occupancy_rate']) * 100:.0f} %")
    if economy.get("land_cost"):
        lines.append(f"Coût foncier : {economy['land_cost']}")
    pop = city.get("population")
    if pop:
        lines.append(f"Population : {int(pop):,}".replace(",", " "))
    lines.extend(_city_climate(city))
    return "\n".join(lines)
