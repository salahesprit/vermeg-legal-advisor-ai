"""Raisonnement spécifique Code des changes — obligations, procédures, autorisations."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Set

from investment_engine.agents.base import DomainKnowledge, LegalFactEntry, LegalEvidence
from investment_engine.agents.legal_intent import LegalIntent, extract_legal_intent


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


_EXCHANGE_TRIGGER_RE = re.compile(
    r"devise|devises|etranger|etrangers|\btre\b|resid.{0,10}etranger|"
    r"import|export|transfert|banque|paiement\s+international|"
    r"code\s+des\s+changes|domiciliation|rapatriement",
    re.I,
)

_CATEGORY_PATTERNS = {
    "obligations": re.compile(
        r"domiciliation|rapatriement|obligation|tenu|declar|justificatif|"
        r"compte\s+en\s+devise|declaration\s+des\s+changes",
        re.I,
    ),
    "prohibitions": re.compile(r"interdit|interdiction|interdite|ne\s+peut\s+pas", re.I),
    "authorizations": re.compile(
        r"autorisation|agree|agrement|agreee|faculte|permis", re.I
    ),
    "procedures": re.compile(
        r"procedure|demande|transfert|declaration|formalite|soumission", re.I
    ),
    "documents": re.compile(
        r"justificatif|document|piece|attestation|facture|contrat|dossier", re.I
    ),
}


@dataclass
class ExchangeReasoning:
    """Extraction structurée des règles de change applicables à la question."""

    active: bool = False
    summary: str = ""
    obligations: List[str] = field(default_factory=list)
    prohibitions: List[str] = field(default_factory=list)
    authorizations: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    documents: List[str] = field(default_factory=list)
    entries: List[LegalFactEntry] = field(default_factory=list)
    evidence: List[LegalEvidence] = field(default_factory=list)

    def has_content(self) -> bool:
        return bool(
            self.obligations
            or self.prohibitions
            or self.authorizations
            or self.procedures
            or self.documents
            or self.entries
        )

    def to_dict(self):
        return {
            "active": self.active,
            "summary": self.summary,
            "obligations": list(self.obligations),
            "prohibitions": list(self.prohibitions),
            "authorizations": list(self.authorizations),
            "procedures": list(self.procedures),
            "documents": list(self.documents),
            "evidence": [e.to_dict() for e in self.evidence],
        }


def should_activate_exchange_reasoning(question: str, intent: Optional[LegalIntent] = None) -> bool:
    intent = intent or extract_legal_intent(question)
    qn = _normalize(question or "")
    if intent.code_changes or intent.exchange or intent.own_foreign_currency or intent.import_activity:
        return True
    if intent.tre and re.search(r"devise|import|export|transfert|change", qn):
        return True
    return bool(_EXCHANGE_TRIGGER_RE.search(qn))


def _entry_text(entry: LegalFactEntry) -> str:
    return " ".join(
        p for p in (entry.label, entry.text, entry.description, entry.nature) if p
    ).strip()


def _is_exchange_fact(entry: LegalFactEntry) -> bool:
    if not entry:
        return False
    if "exchange" in (entry.domains or []):
        return True
    text_n = _normalize(_entry_text(entry))
    return bool(
        re.search(
            r"code\s+des\s+changes|domiciliation|rapatriement|devise|transfert|"
            r"banque\s+agreee|declaration\s+des\s+changes|change",
            text_n,
        )
    )


def _classify_exchange_text(text: str) -> Optional[str]:
    for category, pattern in _CATEGORY_PATTERNS.items():
        if pattern.search(text):
            return category
    return "obligations"


def _add_unique(target: List[str], value: str, seen: Set[str]) -> None:
    value = (value or "").strip().rstrip(".")
    if not value:
        return
    key = value.casefold()
    if key in seen:
        return
    seen.add(key)
    target.append(value)


def _dedupe_entries(entries: Iterable[LegalFactEntry]) -> List[LegalFactEntry]:
    seen: Set[str] = set()
    out: List[LegalFactEntry] = []
    for entry in entries or []:
        if not entry:
            continue
        key = _normalize(_entry_text(entry))[:120]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(entry)
    return out


def _collect_exchange_entries(
    domain_views: Iterable[DomainKnowledge],
    regulatory_obligations: Iterable[LegalFactEntry],
    ancillary_obligations: Iterable[LegalFactEntry],
) -> List[LegalFactEntry]:
    collected: List[LegalFactEntry] = []
    for view in domain_views or []:
        for bucket in (
            view.obligations or [],
            view.restrictions or [],
            view.advantages or [],
            view.conditions or [],
        ):
            for entry in bucket:
                if _is_exchange_fact(entry):
                    collected.append(entry)
    for entry in list(regulatory_obligations or []) + list(ancillary_obligations or []):
        if _is_exchange_fact(entry):
            collected.append(entry)
    return _dedupe_entries(collected)


def build_exchange_reasoning(
    question: str,
    domain_views: Iterable[DomainKnowledge],
    *,
    regulatory_obligations: Optional[Iterable[LegalFactEntry]] = None,
    ancillary_obligations: Optional[Iterable[LegalFactEntry]] = None,
    intent: Optional[LegalIntent] = None,
) -> ExchangeReasoning:
    """Construit le raisonnement change à partir des faits déjà extraits (pas de RAG)."""
    intent = intent or extract_legal_intent(question)
    active = should_activate_exchange_reasoning(question, intent)
    reasoning = ExchangeReasoning(active=active)

    if not active:
        return reasoning

    entries = _collect_exchange_entries(
        domain_views,
        regulatory_obligations or [],
        ancillary_obligations or [],
    )
    reasoning.entries = entries[:12]

    seen: Set[str] = set()
    for entry in entries:
        text = _entry_text(entry)
        if not text:
            continue
        label = (entry.label or text).strip().rstrip(".")
        category = _classify_exchange_text(text)
        bucket = getattr(reasoning, category, reasoning.obligations)
        _add_unique(bucket, label, seen)
        for src in (entry.sources or [])[:2]:
            reasoning.evidence.append(
                LegalEvidence(citation=src, supports=label, domain="exchange")
            )

    if intent.own_foreign_currency and not reasoning.obligations:
        _add_unique(
            reasoning.obligations,
            "Respect des règles de transfert et de justification des devises propres",
            seen,
        )
    if intent.import_activity and intent.tre:
        _add_unique(
            reasoning.procedures,
            "Formalités d'importation et de change pour les TRE investisseurs",
            seen,
        )

    if reasoning.has_content():
        reasoning.summary = (
            "Des obligations ou procédures du Code des changes paraissent pertinentes "
            "compte tenu de l'importation, des devises ou du statut TRE mentionnés."
        )
    elif active:
        reasoning.summary = (
            "La question relève du Code des changes, mais aucune obligation détaillée "
            "n'a été identifiée dans les extraits consultés."
        )

    return reasoning
