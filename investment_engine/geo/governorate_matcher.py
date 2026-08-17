"""Matching profil projet ↔ gouvernorats."""

from knowledge.geographic_reasoner import (
    compare_all_governorates,
    load_all_governorate_names,
    load_governorate_features,
)

from investment_engine.geo.kb_loader import load_governorate_attributes


def is_governorate_valid(governorate: str) -> bool:
    return load_governorate_attributes(governorate) is not None


def find_best_governorates_for_project(
    project_type: str,
    top_n: int = 10,
) -> list:
    results = compare_all_governorates(project_type, top_n=0)
    ranked = [(r.governorate, r.coherence_score) for r in results]
    return ranked[:top_n] if top_n else ranked


# Alias compatibilité anciens tests
def find_best_governorates_for_phenomena(phenomena: list, top_n: int = 10) -> list:
    """Déprécié — utiliser find_best_governorates_for_project."""
    return []


def get_governorates_for_phenomenon(phenomenon: str) -> list:
    """Déprécié — les phénomènes juridiques ne servent plus au score."""
    return []


def get_phenomena_for_governorate(governorate: str) -> list:
    """Déprécié."""
    return []


__all__ = [
    "find_best_governorates_for_project",
    "find_best_governorates_for_phenomena",
    "get_governorates_for_phenomenon",
    "get_phenomena_for_governorate",
    "is_governorate_valid",
    "load_all_governorate_names",
    "load_governorate_features",
]
