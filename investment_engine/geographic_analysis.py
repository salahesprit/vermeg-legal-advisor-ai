"""Geographic Investment Analysis — post-legal enrichment for the investment pipeline.

Receives InvestmentExtraction, loads territorial features, scores suitability by
project type (configuration / strategy registry), and renders an append-only
section. Does not alter ControlPlane, RetrievalPlan, Router, Dispatcher, or RAG.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple

from investment_engine.geo.kb_loader import load_governorate_attributes
from investment_engine.query_extraction import InvestmentExtraction

# ---------------------------------------------------------------------------
# Public contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CriterionResult:
    """One evaluated geographic criterion."""

    key: str
    label: str
    weight: float
    score: float  # 0–100
    stars: int  # 0–5
    value_display: str
    verdict: str
    available: bool = True


@dataclass(frozen=True)
class GeographicAnalysis:
    """Structured geographic suitability result (enrichment only)."""

    location: str
    governorate: str
    project_type: str
    project_label: str
    criteria: Tuple[CriterionResult, ...] = ()
    overall_score: float = 0.0
    confidence: float = 0.0
    advantages: Tuple[str, ...] = ()
    constraints: Tuple[str, ...] = ()
    recommendation: str = ""
    data_source: str = "knowledge/geographic_features.csv"
    attributes: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "location": self.location,
            "governorate": self.governorate,
            "project_type": self.project_type,
            "project_label": self.project_label,
            "overall_score": self.overall_score,
            "confidence": self.confidence,
            "advantages": list(self.advantages),
            "constraints": list(self.constraints),
            "recommendation": self.recommendation,
            "data_source": self.data_source,
            "criteria": [
                {
                    "key": c.key,
                    "label": c.label,
                    "weight": c.weight,
                    "score": c.score,
                    "stars": c.stars,
                    "value_display": c.value_display,
                    "verdict": c.verdict,
                    "available": c.available,
                }
                for c in self.criteria
            ],
        }


class ProjectGeoStrategy(Protocol):
    """Strategy: maps attributes → scored criteria for one project family."""

    project_type: str

    def evaluate(self, attributes: Mapping[str, Any]) -> Sequence[CriterionResult]:
        ...


# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------

ScoreFn = Callable[[Mapping[str, Any]], Tuple[float, str, str, bool]]
# returns (score_0_100, value_display, verdict, available)


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _stars(score: float) -> int:
    if score >= 90:
        return 5
    if score >= 75:
        return 4
    if score >= 55:
        return 3
    if score >= 35:
        return 2
    if score >= 15:
        return 1
    return 0


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _linear_score(
    value: Optional[float],
    *,
    low: float,
    high: float,
    higher_is_better: bool = True,
) -> Optional[float]:
    if value is None:
        return None
    if high == low:
        return 50.0
    t = (value - low) / (high - low)
    t = _clamp(t, 0.0, 1.0)
    if not higher_is_better:
        t = 1.0 - t
    return t * 100.0


def _bool_score(flag: bool, *, true_score: float = 95.0, false_score: float = 35.0) -> float:
    return true_score if flag else false_score


# ---------------------------------------------------------------------------
# Criterion evaluators (reusable building blocks)
# ---------------------------------------------------------------------------


def _eval_sunshine(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    hours = _as_float(attrs.get("annual_sunshine_hours"))
    if hours is None:
        if attrs.get("high_sunshine") or attrs.get("desert") or attrs.get("renewable_energy_potential"):
            return 80.0, "élevé (proxy)", "Bon potentiel solaire (indicateur dérivé).", True
        return 50.0, "n/d", "Ensoleillement non renseigné.", False
    score = _linear_score(hours, low=2400, high=3400) or 50.0
    if hours >= 3200:
        verdict = "Excellent."
    elif hours >= 2900:
        verdict = "Très favorable."
    elif hours >= 2700:
        verdict = "Convenable."
    else:
        verdict = "Modéré — vérifier le productible."
    return score, f"{hours:.0f} h/an", verdict, True


def _eval_rainfall_for_pv(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    rain = _as_float(attrs.get("annual_rainfall_mm"))
    if rain is None:
        return 50.0, "n/d", "Pluviométrie non renseignée.", False
    # Low rainfall favors PV (clear skies / arid sites)
    score = _linear_score(rain, low=50, high=600, higher_is_better=False) or 50.0
    if rain < 150:
        verdict = "Très faible — adapté au solaire."
    elif rain < 350:
        verdict = "Convenable."
    else:
        verdict = "Élevée — vigilance nébulosité / nettoyage."
    return score, f"{rain:.0f} mm/an", verdict, True


def _eval_terrain(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    if attrs.get("mountain") or attrs.get("mountainous"):
        return 35.0, "montagneux", "Contraintes d'implantation.", True
    if attrs.get("desert"):
        return 95.0, "plat / désertique", "Excellent.", True
    alt = _as_float(attrs.get("average_altitude_m"))
    if alt is not None and alt > 500:
        return 45.0, f"altitude ~{alt:.0f} m", "Relief contraignant.", True
    return 70.0, "modéré", "Compatible.", True


def _eval_grid(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    if attrs.get("electric_grid"):
        return 85.0, "accès réseau (proxy)", "Bon.", True
    if attrs.get("industrial_presence") or attrs.get("highway") or attrs.get("railway"):
        return 65.0, "proxy infrastructure", "Convenable — étude STEG requise.", True
    return 40.0, "limité (proxy)", "Raccordement à confirmer.", True


def _eval_accessibility(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    score = 40.0
    bits: List[str] = []
    if attrs.get("highway"):
        score += 25
        bits.append("autoroute")
    if attrs.get("railway"):
        score += 15
        bits.append("voie ferrée")
    if attrs.get("international_airport"):
        score += 15
        bits.append("aéroport")
    port = _as_float(attrs.get("distance_to_nearest_port_km"))
    if port is not None:
        if port <= 80:
            score += 10
            bits.append(f"port {port:.0f} km")
        elif port <= 200:
            score += 5
            bits.append(f"port {port:.0f} km")
        else:
            bits.append(f"port {port:.0f} km")
    score = _clamp(score)
    display = ", ".join(bits) if bits else "accès limité"
    verdict = "Bon." if score >= 70 else ("Moyen." if score >= 50 else "Contraint.")
    return score, display, verdict, True


def _eval_water(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    water = _as_float(attrs.get("water_resources"))
    if attrs.get("water_availability"):
        return 80.0, f"indice {water:.0f}" if water is not None else "disponible", "Disponible.", True
    if attrs.get("low_water_availability") or attrs.get("desert"):
        return 55.0, "faible", "Faible — acceptable pour PV / industrie sèche.", True
    if water is None:
        return 50.0, "n/d", "Ressources hydriques non renseignées.", False
    score = _linear_score(water, low=5, high=60) or 50.0
    return score, f"indice {water:.0f}", "Évalué.", True


def _eval_port_distance(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    port = _as_float(attrs.get("distance_to_nearest_port_km"))
    if port is None:
        return 50.0, "n/d", "Distance port non renseignée.", False
    score = _linear_score(port, low=5, high=350, higher_is_better=False) or 50.0
    if port <= 50:
        verdict = "Excellent pour l'export."
    elif port <= 150:
        verdict = "Convenable."
    else:
        verdict = "Coût logistique à intégrer."
    return score, f"{port:.0f} km", verdict, True


def _eval_industrial_zone(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    zones = _as_float(attrs.get("industrial_zones"))
    if attrs.get("industrial_presence"):
        display = f"{int(zones)} zones" if zones is not None else "présence industrielle"
        return 90.0, display, "Fort tissu industriel.", True
    if zones is not None:
        score = _linear_score(zones, low=5, high=40) or 50.0
        return score, f"{int(zones)} zones", "Modéré.", True
    return 40.0, "faible", "Peu de zones industrielles recensées.", True


def _eval_coastal_tourism(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    if attrs.get("coastal") or attrs.get("coastal_proximity"):
        return 92.0, "littoral", "Atout balnéaire majeur.", True
    if attrs.get("oasis"):
        return 88.0, "oasis", "Atout tourisme saharien.", True
    if attrs.get("desert"):
        return 75.0, "désert", "Tourisme saharien possible.", True
    if attrs.get("mountain") or attrs.get("forest"):
        return 70.0, "nature / montagne", "Tourisme vert.", True
    return 40.0, "limité", "Peu d'atouts touristiques marqués.", True


def _eval_airport(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    if attrs.get("international_airport"):
        return 95.0, "aéroport international", "Excellent.", True
    return 45.0, "pas d'aéroport international", "Accessibilité aérienne limitée.", True


def _eval_wind_proxy(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    # wind_speed not in CSV — coastal / altitude / mountain as weak proxies
    if attrs.get("coastal"):
        return 70.0, "proxy littoral", "Potentiel éolien plausible (proxy).", True
    if attrs.get("mountain") or attrs.get("mountainous"):
        return 65.0, "proxy relief", "Potentiel à confirmer par atlas éolien.", True
    return 45.0, "n/d (pas de vent mesuré)", "Donnée vent absente — étude requise.", False


def _eval_agriculture_water(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    if attrs.get("oasis"):
        return 85.0, "oasis", "Irrigation / nappe favorable.", True
    if attrs.get("water_availability"):
        return 80.0, "eau disponible", "Favorable.", True
    if attrs.get("desert") or attrs.get("low_water_availability"):
        return 25.0, "aridité", "Contrainte hydrique forte.", True
    rain = _as_float(attrs.get("annual_rainfall_mm"))
    if rain is not None:
        score = _linear_score(rain, low=200, high=700) or 50.0
        return score, f"{rain:.0f} mm/an", "Basé sur la pluviométrie.", True
    return 50.0, "n/d", "Eau non renseignée.", False


def _eval_temperature_proxy(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    # No average_temperature in CSV — aridité / désert as proxy for PV heat
    rain = _as_float(attrs.get("annual_rainfall_mm"))
    if attrs.get("desert"):
        return 75.0, "climat aride (proxy)", "Chaleur élevée — dérating modules à prévoir.", True
    if rain is not None and rain < 200:
        return 70.0, "aridité (proxy)", "Températures élevées probables.", True
    if rain is not None and rain > 500:
        return 60.0, "climat plus humide (proxy)", "Moins de stress thermique.", True
    return 55.0, "n/d", "Température moyenne absente du référentiel.", False


def _eval_rainfall_agriculture(attrs: Mapping[str, Any]) -> Tuple[float, str, str, bool]:
    rain = _as_float(attrs.get("annual_rainfall_mm"))
    if rain is None:
        return 50.0, "n/d", "Pluviométrie non renseignée.", False
    score = _linear_score(rain, low=150, high=700, higher_is_better=True) or 50.0
    if rain >= 500:
        verdict = "Favorable aux cultures pluviales."
    elif rain >= 300:
        verdict = "Convenable avec irrigation d'appoint."
    else:
        verdict = "Faible — irrigation indispensable."
    return score, f"{rain:.0f} mm/an", verdict, True


# ---------------------------------------------------------------------------
# Configuration-driven strategies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CriterionSpec:
    key: str
    label: str
    weight: float
    evaluate: ScoreFn


@dataclass(frozen=True)
class ConfiguredProjectStrategy:
    """Project-type strategy defined by weighted criterion specs."""

    project_type: str
    label: str
    criteria: Tuple[CriterionSpec, ...]

    def evaluate(self, attributes: Mapping[str, Any]) -> Sequence[CriterionResult]:
        results: List[CriterionResult] = []
        for spec in self.criteria:
            score, display, verdict, available = spec.evaluate(attributes)
            results.append(
                CriterionResult(
                    key=spec.key,
                    label=spec.label,
                    weight=spec.weight,
                    score=_clamp(score),
                    stars=_stars(score) if available else 0,
                    value_display=display,
                    verdict=verdict,
                    available=available,
                )
            )
        return results


def _normalize_weights(specs: Sequence[CriterionSpec]) -> Tuple[CriterionSpec, ...]:
    total = sum(s.weight for s in specs) or 1.0
    return tuple(
        CriterionSpec(s.key, s.label, s.weight / total, s.evaluate) for s in specs
    )


_STRATEGIES: Dict[str, ConfiguredProjectStrategy] = {
    "photovoltaic": ConfiguredProjectStrategy(
        project_type="photovoltaic",
        label="Photovoltaïque",
        criteria=_normalize_weights(
            (
                CriterionSpec("sunshine", "Ensoleillement", 0.40, _eval_sunshine),
                CriterionSpec("grid", "Réseau électrique", 0.20, _eval_grid),
                CriterionSpec("terrain", "Relief / terrain", 0.15, _eval_terrain),
                CriterionSpec("temperature", "Température", 0.10, _eval_temperature_proxy),
                CriterionSpec("accessibility", "Accessibilité", 0.10, _eval_accessibility),
                CriterionSpec("water", "Eau", 0.05, _eval_water),
            )
        ),
    ),
    "wind": ConfiguredProjectStrategy(
        project_type="wind",
        label="Parc éolien",
        criteria=_normalize_weights(
            (
                CriterionSpec("wind", "Vent (proxy)", 0.45, _eval_wind_proxy),
                CriterionSpec("terrain", "Relief / terrain", 0.20, _eval_terrain),
                CriterionSpec("grid", "Réseau électrique", 0.25, _eval_grid),
                CriterionSpec("accessibility", "Accessibilité", 0.10, _eval_accessibility),
            )
        ),
    ),
    "agriculture": ConfiguredProjectStrategy(
        project_type="agriculture",
        label="Agriculture",
        criteria=_normalize_weights(
            (
                CriterionSpec("water", "Eau / irrigation", 0.40, _eval_agriculture_water),
                CriterionSpec("rainfall", "Pluviométrie", 0.25, _eval_rainfall_agriculture),
                CriterionSpec("temperature", "Climat", 0.15, _eval_temperature_proxy),
                CriterionSpec("terrain", "Relief", 0.10, _eval_terrain),
                CriterionSpec("accessibility", "Accessibilité", 0.10, _eval_accessibility),
            )
        ),
    ),
    "industry": ConfiguredProjectStrategy(
        project_type="industry",
        label="Industrie",
        criteria=_normalize_weights(
            (
                CriterionSpec("industrial", "Zones industrielles", 0.30, _eval_industrial_zone),
                CriterionSpec("port", "Proximité port", 0.25, _eval_port_distance),
                CriterionSpec("airport", "Aéroport", 0.15, _eval_airport),
                CriterionSpec("accessibility", "Routes / fer", 0.20, _eval_accessibility),
                CriterionSpec("grid", "Réseau électrique", 0.10, _eval_grid),
            )
        ),
    ),
    "textile": ConfiguredProjectStrategy(
        project_type="textile",
        label="Textile",
        criteria=_normalize_weights(
            (
                CriterionSpec("industrial", "Zones industrielles", 0.30, _eval_industrial_zone),
                CriterionSpec("port", "Proximité port", 0.20, _eval_port_distance),
                CriterionSpec("accessibility", "Accessibilité", 0.25, _eval_accessibility),
                CriterionSpec("airport", "Aéroport", 0.10, _eval_airport),
                CriterionSpec("grid", "Réseau électrique", 0.15, _eval_grid),
            )
        ),
    ),
    "tourism": ConfiguredProjectStrategy(
        project_type="tourism",
        label="Tourisme",
        criteria=_normalize_weights(
            (
                CriterionSpec("attraction", "Atouts territoriaux", 0.40, _eval_coastal_tourism),
                CriterionSpec("airport", "Aéroport", 0.25, _eval_airport),
                CriterionSpec("accessibility", "Accessibilité", 0.20, _eval_accessibility),
                CriterionSpec("water", "Eau", 0.15, _eval_water),
            )
        ),
    ),
    "export": ConfiguredProjectStrategy(
        project_type="export",
        label="Export / logistique",
        criteria=_normalize_weights(
            (
                CriterionSpec("port", "Proximité port", 0.40, _eval_port_distance),
                CriterionSpec("airport", "Aéroport", 0.20, _eval_airport),
                CriterionSpec("accessibility", "Routes / fer", 0.25, _eval_accessibility),
                CriterionSpec("industrial", "Zones industrielles", 0.15, _eval_industrial_zone),
            )
        ),
    ),
    "desalination": ConfiguredProjectStrategy(
        project_type="desalination",
        label="Dessalement",
        criteria=_normalize_weights(
            (
                CriterionSpec("coastal", "Littoral", 0.40, _eval_coastal_tourism),
                CriterionSpec("grid", "Réseau électrique", 0.25, _eval_grid),
                CriterionSpec("port", "Proximité port", 0.15, _eval_port_distance),
                CriterionSpec("accessibility", "Accessibilité", 0.20, _eval_accessibility),
            )
        ),
    ),
}

_DEFAULT_STRATEGY = ConfiguredProjectStrategy(
    project_type="generic",
    label="Projet d'investissement",
    criteria=_normalize_weights(
        (
            CriterionSpec("accessibility", "Accessibilité", 0.30, _eval_accessibility),
            CriterionSpec("grid", "Réseau électrique", 0.25, _eval_grid),
            CriterionSpec("terrain", "Relief", 0.20, _eval_terrain),
            CriterionSpec("industrial", "Tissu industriel", 0.15, _eval_industrial_zone),
            CriterionSpec("water", "Eau", 0.10, _eval_water),
        )
    ),
)

_ALIASES: Dict[str, str] = {
    "pv": "photovoltaic",
    "solar": "photovoltaic",
    "photovoltaique": "photovoltaic",
    "éolien": "wind",
    "eolien": "wind",
    "hotel": "tourism",
    "tourisme": "tourism",
    "usine": "industry",
    "industriel": "industry",
}


def resolve_strategy(project_type: str) -> ConfiguredProjectStrategy:
    key = (project_type or "").strip().casefold()
    key = _ALIASES.get(key, key)
    return _STRATEGIES.get(key, _DEFAULT_STRATEGY)


def register_strategy(strategy: ConfiguredProjectStrategy) -> None:
    """Extension point for new project types (tests / plugins)."""
    _STRATEGIES[strategy.project_type] = strategy


# ---------------------------------------------------------------------------
# Aggregation & recommendation
# ---------------------------------------------------------------------------


def _weighted_score(criteria: Sequence[CriterionResult]) -> Tuple[float, float]:
    """Return (overall_0_100, confidence_0_1) from available criteria."""
    usable = [c for c in criteria if c.available]
    if not usable:
        # Fall back to all criteria with reduced confidence
        usable = list(criteria)
        if not usable:
            return 0.0, 0.0
        conf = 0.35
    else:
        conf = len(usable) / max(1, len(criteria))

    weight_sum = sum(c.weight for c in usable) or 1.0
    overall = sum(c.score * (c.weight / weight_sum) for c in usable)
    return round(_clamp(overall), 1), round(_clamp(conf, 0.0, 1.0), 2)


def _build_advantages(criteria: Sequence[CriterionResult]) -> Tuple[str, ...]:
    out: List[str] = []
    for c in criteria:
        if c.available and c.score >= 75:
            out.append(f"{c.label} : {c.value_display} — {c.verdict}")
    return tuple(out)


def _build_constraints(criteria: Sequence[CriterionResult]) -> Tuple[str, ...]:
    out: List[str] = []
    for c in criteria:
        if not c.available:
            out.append(f"{c.label} : donnée manquante — {c.verdict}")
        elif c.score < 45:
            out.append(f"{c.label} : {c.value_display} — {c.verdict}")
    return tuple(out)


def _build_recommendation(
    *,
    location: str,
    strategy: ConfiguredProjectStrategy,
    overall: float,
    constraints: Sequence[str],
) -> str:
    label = strategy.label
    if overall >= 85:
        base = (
            f"{location} est **fortement recommandé** pour un investissement "
            f"{label.lower()} (score géographique {overall:.0f}/100)."
        )
    elif overall >= 70:
        base = (
            f"{location} est **recommandé** pour un projet {label.lower()} "
            f"(score {overall:.0f}/100), sous réserve des études de détail."
        )
    elif overall >= 50:
        base = (
            f"{location} présente un potentiel **moyen** pour un projet "
            f"{label.lower()} (score {overall:.0f}/100). Des alternatives "
            f"territoriales peuvent être comparées."
        )
    else:
        base = (
            f"{location} apparaît **peu adapté** à un projet {label.lower()} "
            f"sur la base des critères géographiques (score {overall:.0f}/100)."
        )
    if constraints and overall >= 70:
        focus = constraints[0]
        return f"{base} Point de vigilance principal : {focus}"
    return base


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze_geographic_investment(
    extraction: InvestmentExtraction,
    *,
    attributes: Optional[Mapping[str, Any]] = None,
) -> Optional[GeographicAnalysis]:
    """Run geographic suitability analysis from InvestmentExtraction.

    Returns None when location or project type is insufficient.
    """
    governorate = (extraction.governorate or "").strip()
    city = (getattr(extraction, "city", None) or "").strip()
    project_type = (extraction.project_type or "").strip()
    if not governorate or not project_type:
        return None

    attrs: Dict[str, Any]
    if attributes is not None:
        attrs = dict(attributes)
    else:
        loaded = load_governorate_attributes(governorate)
        if loaded is None:
            return GeographicAnalysis(
                location=city or governorate,
                governorate=governorate,
                project_type=project_type,
                project_label=extraction.project_label or project_type,
                recommendation=(
                    f"Données géographiques introuvables pour « {governorate} ». "
                    "L'analyse territoriale n'a pas pu être calculée."
                ),
                confidence=0.0,
            )
        attrs = loaded

    strategy = resolve_strategy(project_type)
    criteria = tuple(strategy.evaluate(attrs))
    overall, confidence = _weighted_score(criteria)
    advantages = _build_advantages(criteria)
    constraints = _build_constraints(criteria)
    location = city or governorate
    recommendation = _build_recommendation(
        location=location,
        strategy=strategy,
        overall=overall,
        constraints=constraints,
    )

    return GeographicAnalysis(
        location=location,
        governorate=governorate,
        project_type=project_type,
        project_label=extraction.project_label or strategy.label,
        criteria=criteria,
        overall_score=overall,
        confidence=confidence,
        advantages=advantages,
        constraints=constraints,
        recommendation=recommendation,
        attributes=attrs,
    )


def format_geographic_analysis_section(analysis: GeographicAnalysis) -> str:
    """Markdown section appended after the legal answer (does not replace it)."""
    lines: List[str] = [
        "",
        "## Geographic Analysis",
        "",
        f"**Location:** {analysis.location}",
        f"**Project:** {analysis.project_label or analysis.project_type}",
        "",
    ]

    if analysis.criteria:
        lines.append("### Criteria")
        lines.append("")
        for c in analysis.criteria:
            stars = "★" * c.stars + "☆" * (5 - c.stars)
            lines.append(f"**{c.label}**  {stars}")
            lines.append(f"{c.value_display}")
            lines.append(f"{c.verdict}")
            lines.append("")

    lines.append(f"**Overall Geographic Score:** {analysis.overall_score:.0f}/100")
    if analysis.confidence:
        lines.append(f"**Confidence:** {analysis.confidence:.0%}")
    lines.append("")

    if analysis.advantages:
        lines.append("### Advantages")
        lines.append("")
        for item in analysis.advantages:
            lines.append(f"- {item}")
        lines.append("")

    if analysis.constraints:
        lines.append("### Constraints")
        lines.append("")
        for item in analysis.constraints:
            lines.append(f"- {item}")
        lines.append("")

    lines.append("### Recommendation")
    lines.append("")
    lines.append(analysis.recommendation)
    lines.append("")
    return "\n".join(lines)


def append_geographic_analysis_to_answer(
    legal_answer: str,
    extraction: InvestmentExtraction,
) -> Tuple[str, Optional[GeographicAnalysis]]:
    """Append geographic section to an existing legal answer. Legal text unchanged."""
    analysis = analyze_geographic_investment(extraction)
    if analysis is None:
        return legal_answer, None
    section = format_geographic_analysis_section(analysis)
    base = (legal_answer or "").rstrip()
    if not base:
        return section.lstrip(), analysis
    return f"{base}\n{section}", analysis
