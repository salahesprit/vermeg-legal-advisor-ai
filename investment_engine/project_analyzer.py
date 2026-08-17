"""Analyse investissement adaptée au type de projet (secteur métier)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from investment_engine.geo_brief import GeographicBrief

_SOUTHERN_REFERENCE_HOURS = 3400.0


@dataclass(frozen=True)
class SectorAnalyzer:
    project_type: str
    sector_label: str
    comparison_label: str
    climate_section_title: str
    weights: Tuple[float, float, float]  # legal, sector, feasibility
    compute_sector_score: Callable[[GeographicBrief], float]
    compute_feasibility: Callable[[GeographicBrief], float]
    build_nuance_sentence: Callable[[GeographicBrief], str]
    build_conclusion: Callable[[GeographicBrief, float, float, float], str]
    build_recommendation: Callable[[GeographicBrief, float, float, float], str]
    vigilance_points: Tuple[str, ...]
    territorial_focus: Tuple[str, ...]


def _round_score(value: float) -> float:
    return round(max(1.0, min(10.0, value)), 1)


def _attrs(brief: GeographicBrief) -> dict:
    return brief.attributes or {}


def _place_label(brief: GeographicBrief) -> str:
    """Libellé territorial affiché — ville si connue, sinon gouvernorat."""
    city = (getattr(brief, "city", None) or "").strip()
    if city:
        return city
    return brief.governorate


def _score_from_coherence(brief: GeographicBrief, *, bonus: float = 0.0, penalty: float = 0.0) -> float:
    base = brief.score / 10.0
    return _round_score(base + bonus - penalty)


def _compute_pv_sector_score(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    hours = attrs.get("annual_sunshine_hours")
    try:
        hours_f = float(hours) if hours is not None else None
    except (TypeError, ValueError):
        hours_f = None

    if hours_f:
        base = (hours_f / _SOUTHERN_REFERENCE_HOURS) * 10.0
    else:
        base = brief.score / 10.0

    penalty = len(brief.constraints or []) * 0.35
    rainfall = attrs.get("annual_rainfall_mm")
    try:
        if rainfall and float(rainfall) > 500:
            penalty += 0.4
    except (TypeError, ValueError):
        pass
    return _round_score(base - penalty)


def _compute_tourism_sector_score(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    bonus = 0.0
    penalty = 0.0
    if attrs.get("oasis"):
        bonus += 1.2
    if attrs.get("desert"):
        bonus += 0.8
    if attrs.get("development_region"):
        bonus += 0.5
    if attrs.get("international_airport"):
        bonus += 0.8
    elif attrs.get("highway") or attrs.get("railway"):
        bonus += 0.4
    if attrs.get("coastal") or attrs.get("coastal_proximity"):
        bonus += 0.6
    water = attrs.get("water_resources")
    try:
        if water is not None and float(water) < 15:
            penalty += 0.5
    except (TypeError, ValueError):
        pass
    penalty += len(brief.constraints or []) * 0.15
    return _score_from_coherence(brief, bonus=bonus, penalty=penalty)


def _compute_industry_sector_score(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    bonus = 0.0
    if attrs.get("industrial_zone") or attrs.get("industrial_zones"):
        bonus += 1.0
    if attrs.get("electric_grid"):
        bonus += 0.6
    if attrs.get("port_access") or attrs.get("coastal"):
        bonus += 0.4
    return _score_from_coherence(brief, bonus=bonus, penalty=len(brief.constraints or []) * 0.2)


def _compute_agriculture_sector_score(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    bonus = 0.0
    penalty = 0.0
    if attrs.get("oasis") or attrs.get("agriculture"):
        bonus += 1.0
    if attrs.get("water_availability"):
        bonus += 0.8
    if attrs.get("desert") and not attrs.get("oasis"):
        penalty += 0.8
    return _score_from_coherence(brief, bonus=bonus, penalty=penalty)


def _compute_generic_sector_score(brief: GeographicBrief) -> float:
    return _score_from_coherence(brief, penalty=len(brief.constraints or []) * 0.2)


def _compute_pv_feasibility(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    score = 6.0 if attrs.get("electric_grid") else 4.0
    if attrs.get("electric_grid"):
        score += 1.5
    if attrs.get("highway"):
        score += 0.5
    if attrs.get("railway"):
        score += 0.3
    if attrs.get("industrial_zones"):
        score += 0.2
    score -= len(brief.natural_risks or []) * 0.2
    return _round_score(score)


def _compute_tourism_feasibility(brief: GeographicBrief) -> float:
    attrs = _attrs(brief)
    score = 5.5
    if attrs.get("international_airport"):
        score += 1.5
    if attrs.get("highway"):
        score += 0.8
    if attrs.get("railway"):
        score += 0.5
    if attrs.get("development_region"):
        score += 0.5
    water = attrs.get("water_resources")
    try:
        if water is not None and float(water) < 15:
            score -= 0.8
    except (TypeError, ValueError):
        pass
    if attrs.get("desert") and not attrs.get("oasis"):
        score -= 0.3
    score -= len(brief.natural_risks or []) * 0.15
    return _round_score(score)


def _compute_industry_feasibility(brief: GeographicBrief) -> float:
    return _compute_pv_feasibility(brief)


def _format_governorate_list(governorates: List[str]) -> str:
    names = [g for g in governorates if g]
    if not names:
        return "Kebili et Tataouine"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" et {names[-1]}"


def _peer_pv_governorates(brief: GeographicBrief, *, limit: int = 3) -> List[str]:
    """Meilleurs gouvernorats PV — exclut le gouvernorat analysé."""
    from knowledge.geographic_reasoner import compare_all_governorates

    ranked = compare_all_governorates(brief.project_type or "photovoltaic", top_n=10)
    peers: List[str] = []
    gov_key = brief.governorate.casefold()
    for item in ranked:
        if item.governorate.casefold() == gov_key:
            continue
        peers.append(item.governorate)
        if len(peers) >= limit:
            break
    return peers


def _is_excellent_pv_site(brief: GeographicBrief, sector_score: float = 0.0) -> bool:
    """Site parmi les meilleurs emplacements PV (score géo élevé ou potentiel solaire ≥ 9)."""
    if sector_score >= 9.0:
        return True
    if brief.score >= 85:
        return True
    from knowledge.geographic_reasoner import compare_all_governorates

    ranked = compare_all_governorates(brief.project_type or "photovoltaic", top_n=5)
    for item in ranked[:5]:
        if item.governorate.casefold() == brief.governorate.casefold():
            return True
    return False


def _build_pv_nuance(brief: GeographicBrief) -> str:
    place = _place_label(brief)
    gov = brief.governorate
    attrs = _attrs(brief)
    hours = attrs.get("annual_sunshine_hours")
    hours_txt = f"{float(hours):.0f} h/an" if hours is not None else "un excellent ensoleillement"
    sector = _compute_pv_sector_score(brief)

    if _is_excellent_pv_site(brief, sector):
        peers = _peer_pv_governorates(brief)
        peers_txt = _format_governorate_list(peers)
        return (
            f"{place} bénéficie d'un excellent ensoleillement ({hours_txt}). "
            f"Son potentiel photovoltaïque est comparable à celui de {peers_txt}, "
            f"qui comptent parmi les meilleurs gouvernorats de Tunisie pour ce type de projet."
        )

    if brief.is_low_score and brief.alternatives:
        alts = [
            a.governorate for a in brief.alternatives
            if a.governorate.casefold() != gov.casefold()
        ][:3]
        southern_txt = _format_governorate_list(alts)
        return (
            f"{place} bénéficie d'un ensoleillement correct ({hours_txt}), mais son potentiel "
            f"photovoltaïque est généralement inférieur à celui de {southern_txt}, "
            f"qui disposent d'un climat plus sec et d'un ensoleillement plus élevé."
        )

    return (
        f"{place} présente un profil solaire favorable ({hours_txt}) pour une centrale "
        f"photovoltaïque, sous réserve de valider le raccordement réseau et le foncier."
    )


def _build_tourism_nuance(brief: GeographicBrief) -> str:
    place = _place_label(brief)
    gov = brief.governorate
    attrs = _attrs(brief)
    assets: List[str] = []
    if attrs.get("oasis"):
        assets.append("oasis")
    if attrs.get("desert"):
        assets.append("tourisme saharien")
    if attrs.get("development_region"):
        assets.append("zone de développement régional")
    if attrs.get("international_airport"):
        assets.append("accès aérien")
    elif attrs.get("highway"):
        assets.append("accès routier")
    if attrs.get("coastal") or attrs.get("coastal_proximity"):
        assets.append("littoral")

    if gov.casefold() == "tozeur":
        assets.extend(["patrimoine régional", "tourisme international"])

    assets_txt = ", ".join(dict.fromkeys(assets)) or "atouts touristiques régionaux"
    return (
        f"{place} présente un potentiel touristique notable grâce à {assets_txt}. "
        f"Un projet hôtelier doit toutefois tenir compte de la saisonnalité, "
        f"de la concurrence locale et des contraintes en eau et en accès."
    )


def _build_industry_nuance(brief: GeographicBrief) -> str:
    place = _place_label(brief)
    attrs = _attrs(brief)
    points: List[str] = []
    if attrs.get("industrial_zone"):
        points.append("zones industrielles disponibles")
    if attrs.get("electric_grid"):
        points.append("accès au réseau électrique")
    if attrs.get("port_access"):
        points.append("proximité portuaire")
    points_txt = ", ".join(points) or "infrastructures à confirmer"
    return (
        f"{place} offre {points_txt} pour un projet industriel. "
        f"Une étude de raccordement, d'approvisionnement en eau et de logistique reste nécessaire."
    )


def _build_generic_nuance(brief: GeographicBrief) -> str:
    place = _place_label(brief)
    if getattr(brief, "city", None):
        return (
            f"{place} présente un score de cohérence territoriale "
            f"de {brief.score:.0f}/100 pour ce type de projet."
        )
    return (
        f"Le gouvernorat de {brief.governorate} présente un score de cohérence géographique "
        f"de {brief.score:.0f}/100 pour ce type de projet."
    )


def _build_pv_conclusion(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    gov = brief.governorate

    if _is_excellent_pv_site(brief, sector):
        return (
            f"Conclusion : {place} fait partie des meilleurs emplacements en Tunisie pour une "
            f"centrale photovoltaïque. Le projet est juridiquement envisageable, avec un "
            f"potentiel solaire de {sector}/10 et une faisabilité de {feasibility}/10."
        )

    alts = brief.alternatives or []
    if brief.is_low_score and alts:
        peers = [
            a.governorate for a in alts
            if a.governorate.casefold() != gov.casefold()
        ][:3]
        southern_txt = _format_governorate_list(peers)
        return (
            f"Conclusion : Le projet est réalisable juridiquement, mais son rendement sera "
            f"généralement inférieur à celui d'une installation située dans les gouvernorats "
            f"du sud ({southern_txt}). Si le choix du site est flexible, ces régions offrent "
            f"un meilleur potentiel photovoltaïque."
        )

    return (
        f"Conclusion : Le projet est juridiquement envisageable à {place}. "
        f"Le profil géographique (potentiel solaire {sector}/10) "
        f"doit être confronté aux contraintes du site et à une étude de faisabilité complète."
    )


def _build_tourism_conclusion(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    return (
        f"Conclusion : Le projet hôtelier est juridiquement envisageable à {place}. "
        f"Le site présente un potentiel touristique de {sector}/10, sous réserve d'analyser "
        f"la saisonnalité, la concurrence hôtelière et la disponibilité en eau et en main-d'œuvre."
    )


def _build_industry_conclusion(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    return (
        f"Conclusion : Le projet industriel est juridiquement envisageable à {place}. "
        f"Le profil du site (score sectoriel {sector}/10) doit être validé par une étude "
        f"d'implantation, de raccordement et d'approvisionnement."
    )


def _build_generic_conclusion(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    return (
        f"Conclusion : Le projet est juridiquement envisageable à {place} "
        f"avec un potentiel sectoriel de {sector}/10 et une faisabilité de {feasibility}/10."
    )


def _build_pv_recommendation(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    if _is_excellent_pv_site(brief, sector):
        lead = (
            f"Le projet est recommandé à {place} : le site combine un excellent "
            f"potentiel solaire ({sector}/10) et un cadre juridique favorable, sous réserve "
            f"de confirmer le raccordement électrique et le foncier."
        )
        return f"Recommandation IA :\n{lead}"

    alts = brief.alternatives or []
    if brief.is_low_score and alts:
        peers = [
            a.governorate for a in alts
            if a.governorate.casefold() != brief.governorate.casefold()
        ][:3]
        southern_txt = _format_governorate_list(peers)
        lead = (
            "Le projet peut être envisagé juridiquement, mais le site analysé présente "
            "des limites géographiques pour maximiser le rendement photovoltaïque."
        )
        tail = (
            f" Si le choix de l'emplacement reste ouvert, un gouvernorat du sud "
            f"({southern_txt}) offrira généralement un meilleur rendement énergétique."
        )
        return f"Recommandation IA :\n{lead}{tail}"

    if feasibility >= 7.0 and sector >= 7.0:
        lead = (
            "Le projet est recommandé si le terrain bénéficie d'une bonne exposition solaire "
            "et d'un raccordement au réseau électrique."
        )
    else:
        lead = (
            "Le projet est envisageable sous réserve de confirmer l'exposition solaire du terrain, "
            "le raccordement électrique et les autorisations nécessaires."
        )
    return f"Recommandation IA :\n{lead}"


def _build_tourism_recommendation(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    if sector >= 7.5:
        lead = (
            f"Le projet hôtelier est favorable à {place} compte tenu du potentiel touristique identifié, "
            f"sous réserve d'une étude de marché (taux d'occupation, concurrence, saisonnalité)."
        )
    else:
        lead = (
            f"Le projet hôtelier peut être envisagé à {place}, mais une étude de marché approfondie "
            f"est nécessaire (saisonnalité, concurrence, accès et ressources en eau)."
        )
    return f"Recommandation IA :\n{lead}"


def _build_industry_recommendation(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    lead = (
        f"Le projet industriel peut être poursuivi à {place} après validation "
        f"du raccordement, de l'approvisionnement en eau et de la disponibilité foncière."
    )
    return f"Recommandation IA :\n{lead}"


def _build_generic_recommendation(brief: GeographicBrief, legal: float, sector: float, feasibility: float) -> str:
    place = _place_label(brief)
    return (
        f"Recommandation IA :\n"
        f"Le projet peut être envisagé à {place} sous réserve de confirmer "
        f"les conditions d'implantation et d'éligibilité juridique."
    )


_ANALYZERS: Dict[str, SectorAnalyzer] = {
    "photovoltaic": SectorAnalyzer(
        project_type="photovoltaic",
        sector_label="Potentiel solaire",
        comparison_label="potentiel solaire / climat",
        climate_section_title="Profil climatique et solaire",
        weights=(0.30, 0.40, 0.30),
        compute_sector_score=_compute_pv_sector_score,
        compute_feasibility=_compute_pv_feasibility,
        build_nuance_sentence=_build_pv_nuance,
        build_conclusion=_build_pv_conclusion,
        build_recommendation=_build_pv_recommendation,
        vigilance_points=(
            "Réaliser une étude de raccordement au réseau électrique.",
            "Vérifier la disponibilité foncière et les autorisations environnementales.",
        ),
        territorial_focus=("annual_sunshine_hours", "annual_rainfall_mm", "desert", "electric_grid"),
    ),
    "wind": SectorAnalyzer(
        project_type="wind",
        sector_label="Potentiel éolien",
        comparison_label="potentiel éolien / ENR",
        climate_section_title="Profil énergétique",
        weights=(0.25, 0.45, 0.30),
        compute_sector_score=_compute_generic_sector_score,
        compute_feasibility=_compute_pv_feasibility,
        build_nuance_sentence=_build_pv_nuance,
        build_conclusion=_build_pv_conclusion,
        build_recommendation=_build_pv_recommendation,
        vigilance_points=("Étude de vent et de raccordement au réseau.",),
        territorial_focus=("renewable_energy_potential", "coastal", "electric_grid"),
    ),
    "tourism": SectorAnalyzer(
        project_type="tourism",
        sector_label="Potentiel touristique",
        comparison_label="potentiel touristique",
        climate_section_title="Profil touristique et territorial",
        weights=(0.30, 0.45, 0.25),
        compute_sector_score=_compute_tourism_sector_score,
        compute_feasibility=_compute_tourism_feasibility,
        build_nuance_sentence=_build_tourism_nuance,
        build_conclusion=_build_tourism_conclusion,
        build_recommendation=_build_tourism_recommendation,
        vigilance_points=(
            "Saisonnalité touristique et taux d'occupation prévisionnels.",
            "Concurrence hôtelière existante sur le marché local.",
            "Disponibilité de la main-d'œuvre qualifiée.",
            "Accès aérien et routier des clientèles cibles.",
            "Consommation d'eau et contraintes hydriques du site.",
            "Éloignement des grands centres économiques.",
        ),
        territorial_focus=("oasis", "desert", "international_airport", "highway", "development_region", "water_resources"),
    ),
    "industry": SectorAnalyzer(
        project_type="industry",
        sector_label="Potentiel industriel",
        comparison_label="potentiel industriel / logistique",
        climate_section_title="Profil industriel et logistique",
        weights=(0.30, 0.40, 0.30),
        compute_sector_score=_compute_industry_sector_score,
        compute_feasibility=_compute_industry_feasibility,
        build_nuance_sentence=_build_industry_nuance,
        build_conclusion=_build_industry_conclusion,
        build_recommendation=_build_industry_recommendation,
        vigilance_points=(
            "Disponibilité foncière en zone industrielle ou constructible.",
            "Raccordement électrique et approvisionnement en eau.",
            "Accès transport et logistique.",
        ),
        territorial_focus=("industrial_zones", "electric_grid", "highway", "port_access"),
    ),
    "textile": SectorAnalyzer(
        project_type="textile",
        sector_label="Potentiel industriel",
        comparison_label="potentiel industriel / logistique",
        climate_section_title="Profil industriel et logistique",
        weights=(0.30, 0.40, 0.30),
        compute_sector_score=_compute_industry_sector_score,
        compute_feasibility=_compute_industry_feasibility,
        build_nuance_sentence=_build_industry_nuance,
        build_conclusion=_build_industry_conclusion,
        build_recommendation=_build_industry_recommendation,
        vigilance_points=(
            "Disponibilité en eau et main-d'œuvre.",
            "Accès transport pour l'export.",
        ),
        territorial_focus=("industrial_zones", "water_resources", "highway"),
    ),
    "agriculture": SectorAnalyzer(
        project_type="agriculture",
        sector_label="Potentiel agricole",
        comparison_label="potentiel agricole / hydrique",
        climate_section_title="Profil agricole et climatique",
        weights=(0.30, 0.45, 0.25),
        compute_sector_score=_compute_agriculture_sector_score,
        compute_feasibility=_compute_tourism_feasibility,
        build_nuance_sentence=_build_generic_nuance,
        build_conclusion=_build_generic_conclusion,
        build_recommendation=_build_generic_recommendation,
        vigilance_points=(
            "Disponibilité et qualité de l'eau d'irrigation.",
            "Qualité des sols et rendements attendus.",
            "Accès aux marchés et à la logistique.",
        ),
        territorial_focus=("water_resources", "oasis", "annual_rainfall_mm", "agriculture"),
    ),
    "desalination": SectorAnalyzer(
        project_type="desalination",
        sector_label="Faisabilité littorale",
        comparison_label="accès littoral / ressources",
        climate_section_title="Profil littoral et hydrique",
        weights=(0.30, 0.40, 0.30),
        compute_sector_score=_compute_generic_sector_score,
        compute_feasibility=_compute_pv_feasibility,
        build_nuance_sentence=_build_generic_nuance,
        build_conclusion=_build_generic_conclusion,
        build_recommendation=_build_generic_recommendation,
        vigilance_points=("Accès au littoral et autorisations environnementales.",),
        territorial_focus=("coastal", "port_access", "water_resources"),
    ),
}

_DEFAULT_ANALYZER = SectorAnalyzer(
    project_type="generic",
    sector_label="Potentiel du secteur",
    comparison_label="adéquation géographique",
    climate_section_title="Profil territorial",
    weights=(0.30, 0.40, 0.30),
    compute_sector_score=_compute_generic_sector_score,
    compute_feasibility=_compute_tourism_feasibility,
    build_nuance_sentence=_build_generic_nuance,
    build_conclusion=_build_generic_conclusion,
    build_recommendation=_build_generic_recommendation,
    vigilance_points=("Confirmer les conditions d'implantation et d'éligibilité.",),
    territorial_focus=tuple(),
)


def get_project_analyzer(project_type: Optional[str]) -> SectorAnalyzer:
    if project_type and project_type in _ANALYZERS:
        return _ANALYZERS[project_type]
    return _DEFAULT_ANALYZER


__all__ = ["SectorAnalyzer", "get_project_analyzer"]
