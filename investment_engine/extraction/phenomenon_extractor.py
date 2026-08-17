"""Couche d'extraction — réexporte le module knowledge."""

from knowledge.phenomenon_extractor import (
    extract_phenomena_from_articles,
    extract_phenomena_from_text,
    get_unique_phenomena,
)

__all__ = [
    "extract_phenomena_from_articles",
    "extract_phenomena_from_text",
    "get_unique_phenomena",
]
