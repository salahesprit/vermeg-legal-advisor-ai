"""Classification des phénomènes — réexporte le module knowledge."""

from knowledge.phenomenon_extractor import (
    classify_phenomenon,
    load_taxonomy,
    normalize_phenomenon,
)

__all__ = ["classify_phenomenon", "load_taxonomy", "normalize_phenomenon"]
