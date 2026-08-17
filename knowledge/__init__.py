"""Moteur de cohérence géographique explicable (sans ML)."""

from knowledge.explanation import (
    generate_explanation,
    generate_full_explanation,
    generate_geographic_explanation,
    generate_legal_explanation,
)
from knowledge.geographic_reasoner import (
    CoherenceResult,
    FeatureEvaluation,
    calculate_coherence,
    compare_all_governorates,
    load_all_governorate_names,
    load_governorate_features,
)
from knowledge.legal_reasoner import LegalContext, search_legal_context
from knowledge.project_profile_loader import detect_project_type, get_project_profile, load_project_profiles

__all__ = [
    "CoherenceResult",
    "FeatureEvaluation",
    "LegalContext",
    "calculate_coherence",
    "compare_all_governorates",
    "detect_project_type",
    "generate_explanation",
    "generate_full_explanation",
    "generate_geographic_explanation",
    "generate_legal_explanation",
    "get_project_profile",
    "load_all_governorate_names",
    "load_governorate_features",
    "load_project_profiles",
    "search_legal_context",
]
