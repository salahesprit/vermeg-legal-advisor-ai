"""Transport DTO — procedural metadata from retrieval articles to ProcedureFlow.

Only ProcedurePayload.from_article() may read Qdrant / article payload field names.
Domain agents (e.g. company_agent.build_procedure_payloads) own business extraction
by calling from_article(s). fact_fusion only transports the resulting DTOs.

ProcedurePayload is ephemeral transport: not a KnowledgeGraph channel.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


def _strip(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def _legal_basis_from_article(article: Dict[str, Any]) -> List[str]:
    raw = article.get("legal_basis")
    out: List[str] = []
    if isinstance(raw, (list, tuple)):
        out.extend(str(x).strip() for x in raw if str(x or "").strip())
    else:
        one = _strip(raw)
        if one:
            out.append(one)
    if out:
        return list(dict.fromkeys(out))
    try:
        from investment_engine.legal_references import compact_source_citation

        cite = compact_source_citation(article)
    except Exception:  # pragma: no cover
        cite = None
    if cite:
        return [str(cite).strip()]
    return []


@dataclass
class ProcedurePayload:
    """Structured procedural transport — no reasoning, no persistence."""

    procedure_step: Optional[str] = None
    administrative_action: Optional[str] = None
    authority: Optional[str] = None
    required_document: Optional[str] = None
    deadline: Optional[str] = None
    company_type: Optional[str] = None
    condition: Optional[str] = None
    procedure_type: Optional[str] = None
    legal_basis: List[str] = field(default_factory=list)

    def display_title(self) -> str:
        """Human title for a step — derived for display only."""
        if self.procedure_step:
            return self.procedure_step
        bits: List[str] = []
        if self.administrative_action:
            bits.append(self.administrative_action)
        if self.required_document:
            bits.append(self.required_document)
        if self.authority:
            bits.append(f"auprès de {self.authority}")
        if bits:
            return " ".join(bits)
        return (self.procedure_type or "").strip()

    def notes(self) -> str:
        parts: List[str] = []
        if self.required_document:
            parts.append(f"Document : {self.required_document}")
        if self.deadline:
            parts.append(f"Délai : {self.deadline}")
        if self.company_type:
            parts.append(f"Forme : {self.company_type}")
        return " | ".join(parts)

    def has_administrative_step(self) -> bool:
        return bool(self.procedure_step or self.administrative_action)

    @classmethod
    def from_article(cls, article: Dict[str, Any]) -> Optional["ProcedurePayload"]:
        """Map one retrieval article. Sole reader of Qdrant procedural keys."""
        if not isinstance(article, dict):
            return None
        step = _strip(article.get("procedure_step"))
        action = _strip(article.get("administrative_action"))
        condition = _strip(article.get("condition"))
        procedure_type = _strip(article.get("procedure_type"))
        if not (step or action or condition):
            return None
        basis = _legal_basis_from_article(article)
        if not basis:
            return None
        return cls(
            procedure_step=step,
            administrative_action=action,
            authority=_strip(article.get("authority")),
            required_document=_strip(article.get("required_document")),
            deadline=_strip(article.get("deadline")),
            company_type=_strip(article.get("company_type")),
            condition=condition,
            procedure_type=procedure_type,
            legal_basis=basis,
        )

    @classmethod
    def from_articles(
        cls, articles: Optional[Sequence[Dict[str, Any]]]
    ) -> List["ProcedurePayload"]:
        """Map articles → payloads; drop empties; dedupe identical transport rows."""
        out: List[ProcedurePayload] = []
        seen: set = set()
        for article in articles or []:
            payload = cls.from_article(article)
            if payload is None:
                continue
            key = (
                (payload.procedure_step or "").casefold(),
                (payload.administrative_action or "").casefold(),
                (payload.authority or "").casefold(),
                (payload.condition or "").casefold(),
                tuple(sorted(b.casefold() for b in payload.legal_basis)),
            )
            if key in seen:
                continue
            seen.add(key)
            out.append(payload)
        return out


__all__ = ["ProcedurePayload"]
