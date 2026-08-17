"""Chargement des attributs géographiques depuis knowledge/geographic_features.csv."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE_FEATURES = ROOT / "knowledge" / "geographic_features.csv"
LEGACY_KB_PATH = ROOT / "geographic_knowledge_base.csv"

# Seuils pour critères dérivés (règles explicables, pas de ML)
COASTAL_PROXIMITY_KM = 120.0
INDUSTRIAL_ZONES_MIN = 20
WATER_RESOURCES_MIN = 15


def _default_csv_path() -> Path:
    if KNOWLEDGE_FEATURES.exists():
        return KNOWLEDGE_FEATURES
    return LEGACY_KB_PATH


DEFAULT_KB_PATH = _default_csv_path()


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


@lru_cache(maxsize=1)
def _load_all_rows(csv_path: str) -> Dict[str, Dict[str, Any]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Base géographique introuvable : {path}")

    rows: Dict[str, Dict[str, Any]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            name = (raw.get("governorate") or "").strip()
            if not name:
                continue
            rows[name] = _enrich_row(raw)
    return rows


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
    railway = _parse_bool(raw.get("railway", ""))
    highway = _parse_bool(raw.get("highway", ""))
    international_airport = _parse_bool(raw.get("international_airport", ""))

    distance_port = _parse_float(raw.get("distance_to_nearest_port_km", ""))
    industrial_zones = _parse_int(raw.get("industrial_zones", ""))
    water_resources = _parse_int(raw.get("water_resources", ""))
    sunshine = _parse_float(raw.get("annual_sunshine_hours", ""))
    rainfall = _parse_float(raw.get("annual_rainfall_mm", ""))
    renewable = _parse_bool(raw.get("renewable_energy_potential", ""))

    coastal_proximity = coastal or (
        distance_port is not None and distance_port <= COASTAL_PROXIMITY_KM
    )
    industrial_presence = industrial_zones is not None and industrial_zones >= INDUSTRIAL_ZONES_MIN
    water_availability = water_resources is not None and water_resources >= WATER_RESOURCES_MIN
    low_water_availability = (
        (water_resources is not None and water_resources < WATER_RESOURCES_MIN)
        or (rainfall is not None and rainfall < 200)
        or (desert and not water_availability)
    )
    high_sunshine = (
        renewable
        or (sunshine is not None and sunshine >= 2800)
        or desert
    )
    transport_access = highway or railway or international_airport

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
        "latitude": _parse_float(raw.get("latitude", "")),
        "longitude": _parse_float(raw.get("longitude", "")),
        "average_altitude_m": _parse_float(raw.get("average_altitude_m", "")),
        "distance_to_nearest_port_km": distance_port,
        "industrial_zones": industrial_zones,
        "water_resources": water_resources,
        "annual_sunshine_hours": sunshine,
        "annual_rainfall_mm": rainfall,
        "reference": raw.get("reference", ""),
    }


def load_governorate_attributes(
    governorate: str,
    csv_path: Path = DEFAULT_KB_PATH,
) -> Optional[Dict[str, Any]]:
    """Retourne les attributs enrichis d'un gouvernorat."""
    rows = _load_all_rows(str(csv_path.resolve()))
    for name, attrs in rows.items():
        if name.casefold() == governorate.casefold():
            return dict(attrs)
    return None


def load_all_governorate_names(csv_path: Path = DEFAULT_KB_PATH) -> List[str]:
    """Retourne la liste ordonnée des gouvernorats."""
    rows = _load_all_rows(str(csv_path.resolve()))
    from knowledge.governorate_seed_data import TUNISIAN_GOVERNORATES

    ordered = [g for g in TUNISIAN_GOVERNORATES if g in rows]
    remaining = sorted(name for name in rows if name not in ordered)
    return ordered + remaining


def is_feature_active(attributes: Dict[str, Any], feature: str) -> bool:
    """Vérifie si un critère (direct ou dérivé) est actif pour le gouvernorat."""
    return bool(attributes.get(feature, False))
