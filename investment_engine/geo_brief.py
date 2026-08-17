"""Brief géographique structuré pour le pipeline investissement."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from knowledge.geographic_reasoner import (
    CoherenceResult,
    calculate_coherence,
    compare_all_governorates,
    load_governorate_features,
)

# Score en dessous duquel on enrichit le retrieval + propose des alternatives
LOW_GEO_SCORE_THRESHOLD = 40.0
ALTERNATIVE_TOP_N = 5


@dataclass
class GovernorateAlternative:
    governorate: str
    score: float
    required_matched: List[str] = field(default_factory=list)
    preferred_matched: List[str] = field(default_factory=list)


@dataclass
class GeographicBrief:
    """Analyse géographique complète (avant retrieval juridique)."""

    governorate: str
    project_type: str
    project_label: str
    score: float
    forces: List[str] = field(default_factory=list)
    weaknesses: List[str] = field(default_factory=list)
    constraints: List[str] = field(default_factory=list)
    opportunities: List[str] = field(default_factory=list)
    infrastructures: List[str] = field(default_factory=list)
    climate: List[str] = field(default_factory=list)
    natural_risks: List[str] = field(default_factory=list)
    is_low_score: bool = False
    alternatives: List[GovernorateAlternative] = field(default_factory=list)
    attributes: Dict[str, Any] = field(default_factory=dict)
    coherence_result: Optional[CoherenceResult] = None
    explanation: str = ""
    city: str = ""
    city_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "governorate": self.governorate,
            "project_type": self.project_type,
            "project_label": self.project_label,
            "score": self.score,
            "forces": list(self.forces),
            "weaknesses": list(self.weaknesses),
            "constraints": list(self.constraints),
            "opportunities": list(self.opportunities),
            "infrastructures": list(self.infrastructures),
            "climate": list(self.climate),
            "natural_risks": list(self.natural_risks),
            "is_low_score": self.is_low_score,
            "alternatives": [
                {
                    "governorate": a.governorate,
                    "score": a.score,
                    "required_matched": a.required_matched,
                    "preferred_matched": a.preferred_matched,
                }
                for a in self.alternatives
            ],
        }
        if self.city:
            out["city"] = self.city
            out["city_id"] = self.city_id
        return out


def _infra_lines(attrs: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    if attrs.get("highway"):
        lines.append("Accès autoroutier")
    if attrs.get("railway"):
        lines.append("Réseau ferroviaire")
    if attrs.get("international_airport"):
        lines.append("Aéroport international")
    if attrs.get("port_access") or attrs.get("coastal"):
        lines.append("Accès portuaire / littoral")
    zones = attrs.get("industrial_zones")
    if zones:
        lines.append(f"Zones industrielles : {zones}")
    if attrs.get("electric_grid"):
        lines.append("Accès au réseau électrique / transport")
    if attrs.get("development_region"):
        lines.append("Zone de développement régional")
    return lines


def _climate_lines(attrs: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    sunshine = attrs.get("annual_sunshine_hours")
    rainfall = attrs.get("annual_rainfall_mm")
    if sunshine is not None:
        lines.append(f"Ensoleillement annuel : {sunshine:.0f} heures")
    if rainfall is not None:
        lines.append(f"Pluviométrie annuelle : {rainfall:.0f} mm")
    if attrs.get("desert"):
        lines.append("Climat désertique")
    if attrs.get("dry_climate"):
        lines.append("Climat sec / faible disponibilité hydrique")
    if attrs.get("oasis"):
        lines.append("Présence d'oasis")
    if attrs.get("high_solar") or attrs.get("renewable_energy_potential"):
        lines.append("Fort potentiel solaire / énergies renouvelables")
    return lines


def _natural_risks(attrs: Dict[str, Any], excluded: List[str]) -> List[str]:
    risks: List[str] = list(excluded)
    if attrs.get("snowfall") and "Neige en hiver" not in risks:
        risks.append("Neige en hiver")
    if attrs.get("forest") and "Forêt" not in risks:
        risks.append("Couverture forestière (contraintes foncières / environnementales)")
    if attrs.get("mountain") or attrs.get("mountainous"):
        if "Relief montagneux" not in risks:
            risks.append("Relief montagneux")
    return risks


def build_geographic_brief(
    project_type: str,
    governorate: str,
    *,
    low_score_threshold: float = LOW_GEO_SCORE_THRESHOLD,
) -> GeographicBrief:
    """Calcule le score et structure forces / contraintes / alternatives."""
    result = calculate_coherence(project_type, governorate)
    attrs = dict(result.governorate_attributes or load_governorate_features(governorate) or {})

    forces = list(result.required_matched) + list(result.preferred_matched) + list(result.optional_matched)
    weaknesses = list(result.required_missing) + list(result.preferred_missing)
    constraints = list(result.excluded_present)
    opportunities: List[str] = []
    if attrs.get("development_region"):
        opportunities.append("Éligibilité potentielle aux dispositifs de développement régional")
    if project_type in ("photovoltaic", "wind") and (
        attrs.get("renewable_energy_potential") or attrs.get("high_solar")
    ):
        opportunities.append("Potentiel énergies renouvelables")
    if project_type == "tourism":
        if attrs.get("oasis"):
            opportunities.append("Attractivité touristique liée aux oasis")
        if attrs.get("desert"):
            opportunities.append("Potentiel tourisme saharien")
        if attrs.get("international_airport") or attrs.get("highway"):
            opportunities.append("Accessibilité pour clientèles touristiques")
    if project_type in ("industry", "textile") and attrs.get("industrial_zone"):
        opportunities.append("Tissu industriel local")

    is_low = result.coherence_score < low_score_threshold
    alternatives: List[GovernorateAlternative] = []
    if is_low:
        ranked = compare_all_governorates(project_type, top_n=ALTERNATIVE_TOP_N + 3)
        for item in ranked:
            if item.governorate.casefold() == governorate.casefold():
                continue
            alternatives.append(
                GovernorateAlternative(
                    governorate=item.governorate,
                    score=item.coherence_score,
                    required_matched=list(item.required_matched),
                    preferred_matched=list(item.preferred_matched),
                )
            )
            if len(alternatives) >= ALTERNATIVE_TOP_N:
                break

    from knowledge.explanation import generate_geographic_explanation

    return GeographicBrief(
        governorate=governorate,
        project_type=project_type,
        project_label=result.project_label,
        score=result.coherence_score,
        forces=forces,
        weaknesses=weaknesses,
        constraints=constraints,
        opportunities=opportunities,
        infrastructures=_infra_lines(attrs),
        climate=_climate_lines(attrs),
        natural_risks=_natural_risks(attrs, constraints),
        is_low_score=is_low,
        alternatives=alternatives,
        attributes=attrs,
        coherence_result=result,
        explanation=generate_geographic_explanation(result),
    )


def format_geographic_context_block(brief: GeographicBrief) -> str:
    """Bloc CONTEXTE GEOGRAPHIQUE pour le prompt LLM."""
    lines = [
        "=========================",
        "CONTEXTE GEOGRAPHIQUE",
        "=========================",
        f"Projet : {brief.project_label} ({brief.project_type})",
    ]
    if brief.city:
        lines.append("Base territoriale : knowledge/cities/tunisia_cities.json")
        lines.append(f"Ville analysée : {brief.city}")
        lines.append(f"Gouvernorat : {brief.governorate}")
    else:
        lines.append("Base territoriale : knowledge/geographic_features.csv")
        lines.append(f"Gouvernorat analysé : {brief.governorate}")
    lines.extend([
        f"Score de cohérence géographique : {brief.score:.0f}/100",
        "",
        "Forces :",
    ])
    lines.extend(f"- {x}" for x in (brief.forces or ["aucune"]))
    lines.append("")
    lines.append("Faiblesses :")
    lines.extend(f"- {x}" for x in (brief.weaknesses or ["aucune"]))
    lines.append("")
    lines.append("Contraintes / facteurs défavorables :")
    lines.extend(f"- {x}" for x in (brief.constraints or ["aucune"]))
    lines.append("")
    lines.append("Opportunités :")
    lines.extend(f"- {x}" for x in (brief.opportunities or ["aucune"]))
    lines.append("")
    lines.append("Infrastructures :")
    lines.extend(f"- {x}" for x in (brief.infrastructures or ["non renseigné"]))
    lines.append("")
    lines.append("Conditions climatiques :")
    lines.extend(f"- {x}" for x in (brief.climate or ["non renseigné"]))
    lines.append("")
    lines.append("Risques naturels / contraintes territoriales :")
    lines.extend(f"- {x}" for x in (brief.natural_risks or ["aucun identifié"]))

    if brief.alternatives:
        lines.append("")
        lines.append(
            f"Alternatives de gouvernorats (score < {LOW_GEO_SCORE_THRESHOLD:.0f}/100 "
            f"sur {brief.governorate}) :"
        )
        for alt in brief.alternatives:
            from investment_engine.geo.zone_resolver import zone_recommendation_label

            alt_zone = zone_recommendation_label(alt.governorate)
            lines.append(f"- {alt_zone} : {alt.score:.0f}/100")

    lines.append("")
    lines.append(f"Synthèse : {brief.explanation}")
    return "\n".join(lines)
