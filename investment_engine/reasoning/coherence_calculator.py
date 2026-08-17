"""Calcul de cohérence — réexporte le module knowledge."""

from knowledge.geographic_reasoner import (
    CoherenceResult,
    calculate_coherence,
    compare_all_governorates,
)

__all__ = ["CoherenceResult", "calculate_coherence", "compare_all_governorates"]
