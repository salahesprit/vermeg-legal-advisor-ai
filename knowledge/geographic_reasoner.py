"""Calcul de cohérence : profil métier du projet VS caractéristiques réelles du gouvernorat.

Le score géographique ne dépend PAS des textes juridiques.
Il compare uniquement :
  - knowledge/project_profiles.json  (besoins métier du projet)
  - knowledge/geographic_features.csv (données réelles des gouvernorats)
"""

from __future__ import annotations

import csv
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from knowledge.governorate_seed_data import TUNISIAN_GOVERNORATES
from knowledge.project_profile_loader import get_project_profile, load_project_profiles

KNOWLEDGE_DIR = Path(__file__).resolve().parent
DEFAULT_FEATURES_PATH = KNOWLEDGE_DIR / "geographic_features.csv"

# Seuils dérivés (règles explicables)
COASTAL_PROXIMITY_KM = 120.0
INDUSTRIAL_ZONES_MIN = 20
WATER_RESOURCES_MIN = 15
HIGH_SUNSHINE_HOURS = 2800
LOW_RAINFALL_MM = 200
PORT_PROXIMITY_KM = 80.0


def _parse_bool(value: str) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "oui"}


def _parse_float(value: str) -> Optional[float]:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_int(value: str) -> Optional[int]:
    parsed = _parse_float(value)
    return int(parsed) if parsed is not None else None


def _enrich_row(raw: Dict[str, str]) -> Dict[str, Any]:
    """Enrichit une ligne CSV avec des critères dérivés explicables."""
    coastal = _parse_bool(raw.get("coastal", ""))
    desert = _parse_bool(raw.get("desert", ""))
    oasis = _parse_bool(raw.get("oasis", ""))
    forest = _parse_bool(raw.get("forest", ""))
    mountain = _parse_bool(raw.get("mountain", ""))
    mountainous = _parse_bool(raw.get("mountainous", ""))
    snowfall = _parse_bool(raw.get("snowfall", ""))
    development_region = _parse_bool(raw.get("development_region", ""))
    renewable = _parse_bool(raw.get("renewable_energy_potential", ""))
    railway = _parse_bool(raw.get("railway", ""))
    highway = _parse_bool(raw.get("highway", ""))
    international_airport = _parse_bool(raw.get("international_airport", ""))

    distance_port = _parse_float(raw.get("distance_to_nearest_port_km", ""))
    industrial_zones = _parse_int(raw.get("industrial_zones", ""))
    water_resources = _parse_int(raw.get("water_resources", ""))
    sunshine = _parse_float(raw.get("annual_sunshine_hours", ""))
    rainfall = _parse_float(raw.get("annual_rainfall_mm", ""))

    coastal_proximity = coastal or (
        distance_port is not None and distance_port <= COASTAL_PROXIMITY_KM
    )
    industrial_presence = industrial_zones is not None and industrial_zones >= INDUSTRIAL_ZONES_MIN
    water_availability = water_resources is not None and water_resources >= WATER_RESOURCES_MIN
    low_water_availability = (
        (water_resources is not None and water_resources < WATER_RESOURCES_MIN)
        or (rainfall is not None and rainfall < LOW_RAINFALL_MM)
        or (desert and not water_availability)
    ) and not coastal
    high_sunshine = (
        renewable
        or (sunshine is not None and sunshine >= HIGH_SUNSHINE_HOURS)
        or desert
    )
    transport_access = highway or railway or international_airport
    agriculture = (not desert and water_availability) or oasis
    beach_resort = coastal and (
        (not desert and water_resources is not None and water_resources >= 30)
        or international_airport
    )
    major_tourism_hub = coastal and international_airport
    sahara_tourism = (oasis or desert) and transport_access and not coastal

    # Features métier normalisées (noms du project_profiles.json)
    high_solar = high_sunshine
    electric_grid = railway or highway or industrial_presence
    dry_climate = low_water_availability or desert
    large_available_land = desert or (
        not forest and not mountain and not mountainous
        and (rainfall is None or rainfall < 350)
    )
    industrial_zone = industrial_presence
    port_access = coastal or (
        distance_port is not None and distance_port <= PORT_PROXIMITY_KM
    )

    return {
        "governorate": raw.get("governorate", "").strip(),
        "coastal": coastal,
        "desert": desert,
        "oasis": oasis,
        "forest": forest,
        "mountain": mountain,
        "mountainous": mountainous,
        "snowfall": snowfall,
        "development_region": development_region,
        "renewable_energy_potential": renewable,
        "coastal_proximity": coastal_proximity,
        "industrial_presence": industrial_presence,
        "water_availability": water_availability,
        "low_water_availability": low_water_availability,
        "high_sunshine": high_sunshine,
        "transport_access": transport_access,
        "agriculture": agriculture,
        "beach_resort": beach_resort,
        "major_tourism_hub": major_tourism_hub,
        "sahara_tourism": sahara_tourism,
        "high_solar": high_solar,
        "electric_grid": electric_grid,
        "dry_climate": dry_climate,
        "large_available_land": large_available_land,
        "industrial_zone": industrial_zone,
        "port_access": port_access,
        "railway": railway,
        "highway": highway,
        "international_airport": international_airport,
        "distance_to_nearest_port_km": distance_port,
        "industrial_zones": industrial_zones,
        "water_resources": water_resources,
        "annual_sunshine_hours": sunshine,
        "annual_rainfall_mm": rainfall,
        "reference": raw.get("reference", ""),
    }


@lru_cache(maxsize=1)
def _load_features(csv_path: str) -> Dict[str, Dict[str, Any]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Fichier geographic_features.csv introuvable : {path}")

    rows: Dict[str, Dict[str, Any]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            name = (raw.get("governorate") or "").strip()
            if not name:
                continue
            rows[name] = _enrich_row(raw)
    return rows


def load_governorate_features(
    governorate: str,
    csv_path: Path = DEFAULT_FEATURES_PATH,
) -> Optional[Dict[str, Any]]:
    rows = _load_features(str(csv_path.resolve()))
    for name, attrs in rows.items():
        if name.casefold() == governorate.casefold():
            return dict(attrs)
    return None


def load_all_governorate_names(csv_path: Path = DEFAULT_FEATURES_PATH) -> List[str]:
    rows = _load_features(str(csv_path.resolve()))
    ordered = [g for g in TUNISIAN_GOVERNORATES if g in rows]
    remaining = sorted(name for name in rows if name not in ordered)
    return ordered + remaining


def is_feature_active(attributes: Dict[str, Any], feature: str) -> bool:
    value = attributes.get(feature)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return _parse_bool(value)
    return False


@dataclass
class FeatureEvaluation:
    feature: str
    label: str
    category: str  # required | preferred | optional | excluded
    weight: float
    active: bool
    points: float
    message: str = ""


@dataclass
class CoherenceResult:
    governorate: str
    project_type: str
    project_label: str
    coherence_score: float
    max_points: float
    earned_points: float
    penalty_points: float
    required_matched: List[str] = field(default_factory=list)
    required_missing: List[str] = field(default_factory=list)
    preferred_matched: List[str] = field(default_factory=list)
    preferred_missing: List[str] = field(default_factory=list)
    optional_matched: List[str] = field(default_factory=list)
    excluded_present: List[str] = field(default_factory=list)
    feature_evaluations: List[FeatureEvaluation] = field(default_factory=list)
    governorate_attributes: Dict[str, Any] = field(default_factory=dict)
    reference: str = ""

    # Compatibilité anciens tests / imports
    @property
    def matched_phenomena(self) -> List[str]:
        return self.required_matched + self.preferred_matched + self.optional_matched

    @property
    def missing_phenomena(self) -> List[str]:
        return self.required_missing + self.preferred_missing

    @property
    def phenomena(self) -> List[str]:
        evals = self.feature_evaluations
        return [e.label for e in evals if e.category != "excluded"]

    @property
    def phenomenon_details(self) -> Dict[str, Dict[str, Any]]:
        return {
            e.label: {
                "feature": e.feature,
                "category": e.category,
                "active": e.active,
                "points": e.points,
                "match_source": "geographic_features.csv",
            }
            for e in self.feature_evaluations
        }


def _evaluate_feature_rules(
    rules: List[Dict[str, Any]],
    category: str,
    attributes: Dict[str, Any],
    *,
    is_penalty: bool = False,
) -> tuple[float, float, List[FeatureEvaluation], List[str], List[str]]:
    """Évalue une liste de règles. Retourne points, max, evaluations, matched, missing."""
    earned = 0.0
    max_points = 0.0
    evaluations: List[FeatureEvaluation] = []
    matched: List[str] = []
    missing: List[str] = []

    for rule in rules:
        feature = rule["feature"]
        weight = float(rule.get("weight", 0))
        label = rule.get("label", feature)
        active = is_feature_active(attributes, feature)

        if is_penalty:
            points = -weight if active else 0.0
            max_points += 0  # pénalités hors base du score
        else:
            max_points += weight
            points = weight if active else 0.0
            if active:
                matched.append(label)
            else:
                missing.append(label)

        earned += points
        evaluations.append(
            FeatureEvaluation(
                feature=feature,
                label=label,
                category=category,
                weight=weight,
                active=active,
                points=points,
                message=rule.get("message", ""),
            )
        )

    return earned, max_points, evaluations, matched, missing


def calculate_coherence(
    project_type: str,
    governorate: str,
    csv_path: Path = DEFAULT_FEATURES_PATH,
) -> CoherenceResult:
    """Calcule la cohérence géographique profil métier VS gouvernorat."""
    profile = get_project_profile(project_type)
    if profile is None:
        return CoherenceResult(
            governorate=governorate,
            project_type=project_type,
            project_label=project_type,
            coherence_score=0.0,
            max_points=0.0,
            earned_points=0.0,
            penalty_points=0.0,
        )

    attributes = load_governorate_features(governorate, csv_path)
    if attributes is None:
        return CoherenceResult(
            governorate=governorate,
            project_type=project_type,
            project_label=profile.get("label", project_type),
            coherence_score=0.0,
            max_points=0.0,
            earned_points=0.0,
            penalty_points=0.0,
        )

    all_evaluations: List[FeatureEvaluation] = []

    req_earned, req_max, req_evals, req_matched, req_missing = _evaluate_feature_rules(
        profile.get("required_features", []), "required", attributes
    )
    pref_earned, pref_max, pref_evals, pref_matched, pref_missing = _evaluate_feature_rules(
        profile.get("preferred_features", []), "preferred", attributes
    )
    opt_earned, opt_max, opt_evals, opt_matched, _opt_missing = _evaluate_feature_rules(
        profile.get("optional_features", []), "optional", attributes
    )
    pen_earned, _, pen_evals, _, _ = _evaluate_feature_rules(
        profile.get("excluded_features", []), "excluded", attributes, is_penalty=True
    )

    all_evaluations.extend(req_evals + pref_evals + opt_evals + pen_evals)

    max_points = req_max + pref_max + opt_max
    earned_points = req_earned + pref_earned + opt_earned
    penalty_points = abs(pen_earned)
    net_points = max(0.0, earned_points + pen_earned)

    score = round((net_points / max_points) * 100, 1) if max_points > 0 else 0.0
    score = min(100.0, score)

    excluded_present = [e.label for e in pen_evals if e.active]

    return CoherenceResult(
        governorate=governorate,
        project_type=project_type,
        project_label=profile.get("label", project_type),
        coherence_score=score,
        max_points=max_points,
        earned_points=earned_points,
        penalty_points=penalty_points,
        required_matched=req_matched,
        required_missing=req_missing,
        preferred_matched=pref_matched,
        preferred_missing=pref_missing,
        optional_matched=opt_matched,
        excluded_present=excluded_present,
        feature_evaluations=all_evaluations,
        governorate_attributes=attributes,
        reference=str(attributes.get("reference", "")),
    )


def compare_all_governorates(
    project_type: str,
    top_n: int = 5,
    csv_path: Path = DEFAULT_FEATURES_PATH,
) -> List[CoherenceResult]:
    """Classe tous les gouvernorats par cohérence décroissante pour un type de projet."""
    results = [
        calculate_coherence(project_type, gov, csv_path)
        for gov in load_all_governorate_names(csv_path)
    ]
    results.sort(key=lambda item: (-item.coherence_score, item.governorate))
    if top_n and top_n > 0:
        return results[:top_n]
    return results


def list_project_types() -> List[str]:
    return list(load_project_profiles().keys())
