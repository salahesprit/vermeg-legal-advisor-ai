"""FormatSelector — choisit le display_type (présentation pure, zéro droit)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional, Sequence

_COMPARE_RE = re.compile(
    r"\bcompar|\bdifference|\bdifferenc|\bversus\b|\bvs\b|\bentre\b.+\bet\b|"
    r"\btableau\b",
    re.I,
)
_PROCEDURE_RE = re.compile(
    r"\b(?:comment|procedure|demarche|etapes?|marche\s+a\s+suivre|"
    r"comment\s+faire|comment\s+obtenir|comment\s+importer|"
    r"comment\s+creer|comment\s+declarer|comment\s+transfer|"
    r"comment\s+benefic)",
    re.I,
)
_PIPELINE_HINT_RE = re.compile(
    r"\b(?:puis|ensuite|apres|avant|etape|phase|depot|autorisation|controle)\b",
    re.I,
)
_OBLIGATION_RE = re.compile(
    r"\b(?:obligation|dois[- ]?je|faut[- ]?il|requis|formalit)",
    re.I,
)
_RISK_RE = re.compile(
    r"\b(?:risque|sanction|penalit|retrait|perte\s+d)",
    re.I,
)
_ADVANTAGE_RE = re.compile(
    r"\b(?:avantage|incitation|prime|exoneration|privilege|benefic)",
    re.I,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def select_display_type(
    question: str = "",
    *,
    theme_count: int = 0,
    has_procedure_items: bool = False,
    sequential_procedure: bool = False,
    response_format: Optional[str] = None,
    unified_intent: Optional[str] = None,
    force_comparison: bool = False,
) -> str:
    """Retourne un display_type PresentationModel (aucune règle juridique)."""
    q = question or ""
    qn = _normalize(q)

    if force_comparison or (response_format or "") == "table":
        return "table"
    if (unified_intent or "") == "comparison" or _COMPARE_RE.search(qn):
        return "table"

    if has_procedure_items or (unified_intent or "") == "procedure" or _PROCEDURE_RE.search(qn):
        if sequential_procedure or _PIPELINE_HINT_RE.search(qn):
            return "pipeline"
        return "steps"

    if (response_format or "") == "steps":
        return "steps"

    if _RISK_RE.search(qn) and not _ADVANTAGE_RE.search(qn):
        return "callout"

    if _OBLIGATION_RE.search(qn) and not _ADVANTAGE_RE.search(qn):
        return "checklist"

    if theme_count >= 2:
        return "hybrid"

    if _ADVANTAGE_RE.search(qn) or (unified_intent or "") == "advantages":
        return "cards"

    if theme_count == 1:
        return "fiche"

    return "sections"


def procedure_items_look_sequential(labels: Sequence[str]) -> bool:
    """Heuristique présentation : libellés suggèrent un enchaînement."""
    if len(labels) < 2:
        return False
    sequential_hits = 0
    for lab in labels:
        if _PIPELINE_HINT_RE.search(_normalize(lab or "")):
            sequential_hits += 1
        if re.match(r"^\s*\d+[\).\s-]", lab or ""):
            sequential_hits += 1
    return sequential_hits >= max(1, len(labels) // 2)


__all__ = [
    "procedure_items_look_sequential",
    "select_display_type",
]
