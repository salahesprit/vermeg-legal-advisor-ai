"""Résolution gouvernorat -> zone homogène (geographic_zones.json)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


DEFAULT_ZONES_PATH = Path(__file__).resolve().parents[2] / "geographic_zones.json"


@lru_cache(maxsize=1)
def _load_zones(zones_path: str) -> Dict[str, Dict[str, Any]]:
    path = Path(zones_path)
    if not path.exists():
        raise FileNotFoundError(f"Fichier de zones introuvable : {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _build_governorate_index(zones: Dict[str, Dict[str, Any]]) -> Dict[str, Tuple[str, Dict[str, Any]]]:
    index: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    for zone_id, zone_data in zones.items():
        if not zone_id.startswith("Zone_"):
            continue
        for governorate in zone_data.get("governorates", []):
            index[governorate.casefold()] = (zone_id, zone_data)
    return index


_FEATURE_FR: Dict[str, str] = {
    "desert": "désertique",
    "oasis": "oasis",
    "coastal": "côtière",
    "mountain": "montagneuse",
    "mountainous": "montagneuse",
    "forest": "forestière",
    "development_region": "de développement régional",
}

_FEATURE_PRIORITY: Tuple[str, ...] = (
    "desert",
    "oasis",
    "coastal",
    "mountain",
    "mountainous",
    "forest",
    "development_region",
)


def zone_short_id(zone_id: str) -> str:
    """Zone_A → Zone A."""
    return zone_id.replace("_", " ").strip()


def zone_recommendation_label(governorate: str) -> str:
    """Libellé de recommandation géographique — zone homogène, pas le gouvernorat."""
    info = resolve_zone(governorate)
    if not info:
        return f"la zone géographique adaptée (à la place de {governorate})"

    zone_id = zone_short_id(str(info.get("zone_id") or ""))
    features = list(info.get("features") or [])

    # Ordre du référentiel geographic_zones.json (caractéristique dominante de la zone)
    for feat in features:
        adjective = _FEATURE_FR.get(feat)
        if adjective:
            return f"la zone {adjective} ({zone_id})"

    # Fallback si aucune caractéristique reconnue
    for feat in _FEATURE_PRIORITY:
        if feat in features:
            adjective = _FEATURE_FR.get(feat, feat.replace("_", " "))
            return f"la zone {adjective} ({zone_id})"

    label = str(info.get("zone_label") or zone_id)
    return f"la zone {label}" if label else zone_id


def _friendly_zone_label(zone_id: str, features: list) -> str:
    """Libellé lisible pour le rapport (ex: Zone_Desert_Oasis)."""
    if not features:
        return zone_id
    dominant = "_".join(f.replace("development_region", "dev") for f in features[:3])
    return f"{zone_id}_{dominant}"


def resolve_zone(
    governorate: str,
    zones_path: Path = DEFAULT_ZONES_PATH,
) -> Optional[Dict[str, Any]]:
    """Retrouve la zone homogène d'un gouvernorat."""
    zones = _load_zones(str(zones_path.resolve()))
    index = _build_governorate_index(zones)

    entry = index.get(governorate.casefold())
    if not entry:
        return None

    zone_id, zone_data = entry
    features = list(zone_data.get("features", []))
    return {
        "zone_id": zone_id,
        "zone_label": _friendly_zone_label(zone_id, features),
        "features": features,
        "governorates": list(zone_data.get("governorates", [])),
    }
