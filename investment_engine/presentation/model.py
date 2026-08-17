"""Presentation Layer — modèles d'affichage purs (aucune logique métier)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

DisplayType = Literal[
    "fiche",
    "cards",
    "sections",
    "table",
    "steps",
    "pipeline",
    "checklist",
    "callout",
    "hybrid",
]

DisplayStyle = Literal[
    "card",
    "list",
    "table",
    "steps",
    "pipeline",
    "checklist",
    "callout",
    "summary",
    "references",
    "context",
    "prose",
]


@dataclass
class PresentationItem:
    """Unité d'affichage — contenu déjà préparé, zéro logique métier."""

    title: str
    subtitle: str = ""
    description: str = ""
    badges: List[str] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    # Lignes d'affichage secondaires (conditions, exceptions…) déjà formatées
    detail_lines: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "description": self.description,
            "badges": list(self.badges),
            "references": list(self.references),
            "detail_lines": list(self.detail_lines),
        }


@dataclass
class PresentationSection:
    """Bloc ordonné de la réponse."""

    title: str
    summary: str = ""
    items: List[PresentationItem] = field(default_factory=list)
    display_style: str = "card"
    priority: int = 50
    children: List["PresentationSection"] = field(default_factory=list)
    # Pour display_style == "table" : en-têtes + lignes déjà préparées
    table_headers: List[str] = field(default_factory=list)
    table_rows: List[List[str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "summary": self.summary,
            "items": [i.to_dict() for i in self.items],
            "display_style": self.display_style,
            "priority": self.priority,
            "children": [c.to_dict() for c in self.children],
            "table_headers": list(self.table_headers),
            "table_rows": [list(r) for r in self.table_rows],
        }


@dataclass
class PresentationModel:
    """Modèle unique consommé par le renderer passif."""

    title: str = "Réponse"
    subtitle: str = ""
    introduction: str = ""
    display_type: str = "sections"
    ordered_blocks: List[PresentationSection] = field(default_factory=list)
    summary: str = ""
    references: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    footer: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def has_content(self) -> bool:
        if (self.summary or "").strip() or (self.introduction or "").strip():
            return True
        if self.references or self.notes or (self.footer or "").strip():
            return True
        return any(
            (b.title or b.summary or b.items or b.table_rows or b.children)
            for b in self.ordered_blocks
        )

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "introduction": self.introduction,
            "display_type": self.display_type,
            "ordered_blocks": [b.to_dict() for b in self.ordered_blocks],
            "summary": self.summary,
            "references": list(self.references),
            "notes": list(self.notes),
            "footer": self.footer,
            "metadata": dict(self.metadata),
            "has_content": self.has_content,
        }


__all__ = [
    "DisplayStyle",
    "DisplayType",
    "PresentationItem",
    "PresentationModel",
    "PresentationSection",
]
