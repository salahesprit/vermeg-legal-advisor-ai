"""Presentation Layer — organisation d'affichage (hors moteur juridique).

Architecture :
    LegalReport (Business, gelé)
            ↓
    FormatSelector + Composer
            ↓
    PresentationModel
            ↓
    display(model)  ← renderer passif
"""

from __future__ import annotations

from typing import Any, Optional

from investment_engine.presentation.composer import (
    compose_from_knowledge,
    compose_presentation,
)
from investment_engine.presentation.format_selector import select_display_type
from investment_engine.presentation.markdown_renderer import display
from investment_engine.presentation.model import (
    PresentationItem,
    PresentationModel,
    PresentationSection,
)


def present_legal_report(
    report: Any,
    *,
    question: str = "",
    response_format: Optional[str] = None,
    unified_intent: Optional[str] = None,
    force_comparison: bool = False,
) -> Optional[str]:
    """Compose + display. None si rien à afficher."""
    model = compose_presentation(
        report,
        question=question,
        response_format=response_format,
        unified_intent=unified_intent,
        force_comparison=force_comparison,
    )
    if model is None or not model.has_content:
        return None
    return display(model)


def present_knowledge_graph(kg: Any) -> Optional[str]:
    """Compose depuis kg.legal_reasoning.legal_report puis display."""
    model = compose_from_knowledge(kg)
    if model is None or not model.has_content:
        return None
    body = display(model)
    if not getattr(kg, "has_exploitable_content", True):
        body = (
            "### Réponse\n\n"
            "Les extraits consultés ne contiennent pas d'information suffisamment "
            "précise pour répondre sur tous les aspects de la question.\n\n"
            + body.split("### Réponse", 1)[-1].strip()
        )
    return body


__all__ = [
    "PresentationItem",
    "PresentationModel",
    "PresentationSection",
    "compose_from_knowledge",
    "compose_presentation",
    "display",
    "present_knowledge_graph",
    "present_legal_report",
    "select_display_type",
]
