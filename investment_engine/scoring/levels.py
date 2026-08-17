"""Conversion score numérique -> niveau de compatibilité."""

from __future__ import annotations


def score_to_level(score: int) -> str:
    """Convertit un score 0-100 en niveau qualitatif."""
    if score >= 85:
        return "Très élevée"
    if score >= 70:
        return "Élevée"
    if score >= 55:
        return "Bonne"
    if score >= 40:
        return "Moyenne"
    if score >= 25:
        return "Faible"
    return "Très faible"
