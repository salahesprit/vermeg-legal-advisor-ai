#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Génère des zones géographiques homogènes à partir de geographic_features.csv.

Lit ``knowledge/geographic_features.csv`` (ou ``geographic_knowledge_base.csv`` en repli)
et regroupe les gouvernorats partageant la même signature booléenne.

Usage:
    python generate_geographic_zones.py
    python generate_geographic_zones.py --verbose
    python generate_geographic_zones.py --rag-index
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
KNOWLEDGE_FEATURES = ROOT / "knowledge" / "geographic_features.csv"
LEGACY_FEATURES = ROOT / "geographic_knowledge_base.csv"
DEFAULT_OUTPUT = ROOT / "geographic_zones.json"

BOOLEAN_FEATURES = (
    "coastal",
    "mountain",
    "mountainous",
    "desert",
    "oasis",
    "forest",
    "development_region",
)

LOGGER = logging.getLogger("generate_geographic_zones")


def _parse_bool(value: str) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "oui"}


def _resolve_input_path(explicit: Optional[str]) -> Path:
    if explicit:
        return Path(explicit)
    if KNOWLEDGE_FEATURES.exists():
        return KNOWLEDGE_FEATURES
    if LEGACY_FEATURES.exists():
        return LEGACY_FEATURES
    raise FileNotFoundError(
        f"Aucun fichier d'entrée trouvé. Attendu : {KNOWLEDGE_FEATURES} ou {LEGACY_FEATURES}"
    )


def _load_governorates(csv_path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            name = (raw.get("governorate") or "").strip()
            if not name:
                continue
            signature = tuple(_parse_bool(raw.get(feature, "")) for feature in BOOLEAN_FEATURES)
            active_features = [BOOLEAN_FEATURES[i] for i, active in enumerate(signature) if active]
            rows.append(
                {
                    "governorate": name,
                    "signature": signature,
                    "active_features": active_features,
                }
            )
    return rows


def _build_zones(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[Tuple[bool, ...], List[str]] = defaultdict(list)
    feature_map: Dict[Tuple[bool, ...], List[str]] = {}

    for row in rows:
        grouped[row["signature"]].append(row["governorate"])
        feature_map[row["signature"]] = row["active_features"]

    zones: Dict[str, Dict[str, Any]] = {}
    sorted_groups = sorted(grouped.items(), key=lambda item: (-len(item[1]), item[1][0]))

    for index, (signature, governorates) in enumerate(sorted_groups):
        zone_id = f"Zone_{chr(65 + index)}"
        zones[zone_id] = {
            "zone_id": zone_id,
            "features": feature_map[signature],
            "governorates": sorted(governorates),
            "governorate_count": len(governorates),
        }
    return zones


def _add_rag_index(zones: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for zone_id, zone_data in zones.items():
        for governorate in zone_data.get("governorates", []):
            index[governorate] = zone_id
    zones["_governorate_index"] = index
    return index


def find_zone_for_governorate(
    governorate: str,
    zones_path: Path = DEFAULT_OUTPUT,
) -> Optional[str]:
    if not zones_path.exists():
        return None
    data = json.loads(zones_path.read_text(encoding="utf-8"))
    index = data.get("_governorate_index")
    if isinstance(index, dict):
        return index.get(governorate)
    for zone_id, zone_data in data.items():
        if zone_id.startswith("_"):
            continue
        if governorate in zone_data.get("governorates", []):
            return zone_id
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Génération des zones géographiques homogènes")
    parser.add_argument("--input", default=None, help="CSV d'entrée (défaut : knowledge/geographic_features.csv)")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--rag-index", action="store_true", help="Ajoute _governorate_index pour le RAG")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    input_path = _resolve_input_path(args.input)
    rows = _load_governorates(input_path)
    zones = _build_zones(rows)

    if args.rag_index:
        _add_rag_index(zones)

    output_path = Path(args.output)
    output_path.write_text(json.dumps(zones, ensure_ascii=False, indent=2), encoding="utf-8")

    LOGGER.info("Entrée : %s (%d gouvernorats)", input_path, len(rows))
    LOGGER.info("Sortie : %s (%d zones)", output_path, sum(1 for k in zones if k.startswith("Zone_")))
    if args.verbose:
        for zone_id, zone_data in zones.items():
            if zone_id.startswith("_"):
                continue
            LOGGER.debug(
                "%s : %s -> %s",
                zone_id,
                zone_data.get("features"),
                ", ".join(zone_data.get("governorates", [])),
            )


if __name__ == "__main__":
    main()
