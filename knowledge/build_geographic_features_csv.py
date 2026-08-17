#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Génère geographic_features.csv et profile_governorate_matrix.csv."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.geographic_reasoner import calculate_coherence, list_project_types
from knowledge.governorate_seed_data import (
    DEFAULT_REFERENCE,
    GOVERNORATE_PROFILES,
    TUNISIAN_GOVERNORATES,
    get_feature_columns,
)
from knowledge.project_profile_loader import load_project_profiles

KNOWLEDGE_DIR = Path(__file__).resolve().parent
FEATURES_PATH = KNOWLEDGE_DIR / "geographic_features.csv"
MATRIX_PATH = KNOWLEDGE_DIR / "profile_governorate_matrix.csv"


def build_features_rows() -> List[Dict[str, Any]]:
    feature_columns = get_feature_columns()
    rows: List[Dict[str, Any]] = []
    for governorate in TUNISIAN_GOVERNORATES:
        profile = GOVERNORATE_PROFILES.get(governorate, {})
        row: Dict[str, Any] = {"governorate": governorate}
        for col in feature_columns:
            value = profile.get(col, "")
            if isinstance(value, bool):
                row[col] = "true" if value else "false"
            else:
                row[col] = value
        row["reference"] = DEFAULT_REFERENCE
        rows.append(row)
    return rows


def write_features_csv(rows: List[Dict[str, Any]], output_path: Path) -> None:
    feature_columns = get_feature_columns()
    fieldnames = ["governorate"] + feature_columns + ["reference"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def build_profile_matrix(features_path: Path, output_path: Path) -> None:
    """Matrice profil métier × gouvernorat avec score de cohérence."""
    from knowledge.geographic_reasoner import _load_features

    _load_features.cache_clear()
    rows: List[Dict[str, Any]] = []
    for project_type in list_project_types():
        for governorate in TUNISIAN_GOVERNORATES:
            result = calculate_coherence(project_type, governorate, features_path)
            rows.append(
                {
                    "project_type": project_type,
                    "governorate": governorate,
                    "coherence_score": result.coherence_score,
                    "required_matched": ";".join(result.required_matched),
                    "required_missing": ";".join(result.required_missing),
                    "preferred_matched": ";".join(result.preferred_matched),
                    "excluded_present": ";".join(result.excluded_present),
                }
            )

    fieldnames = [
        "project_type", "governorate", "coherence_score",
        "required_matched", "required_missing", "preferred_matched", "excluded_present",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Génération des CSV géographiques")
    parser.add_argument("--output", default=str(FEATURES_PATH))
    parser.add_argument("--matrix-output", default=str(MATRIX_PATH))
    args = parser.parse_args()

    rows = build_features_rows()
    output_path = Path(args.output)
    write_features_csv(rows, output_path)
    build_profile_matrix(output_path, Path(args.matrix_output))

    print(f"geographic_features.csv : {len(rows)} gouvernorats -> {args.output}")
    print(f"profile_governorate_matrix.csv -> {args.matrix_output}")


if __name__ == "__main__":
    main()
