"""Détection des questions liées à un projet d'investissement."""

from investment_engine.detector.investment_detector import (
    analyze_investment_question,
    detect_project_type,
    is_investment_question,
)

__all__ = [
    "analyze_investment_question",
    "detect_project_type",
    "is_investment_question",
]
