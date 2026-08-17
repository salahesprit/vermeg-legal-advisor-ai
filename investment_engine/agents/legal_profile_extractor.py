"""Étape 1 — extraction du profil juridique depuis la question (indépendant du RAG)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass
class LegalUserProfile:
    """Profil juridique extrait uniquement de la question / clarifications."""

    tre: bool = False
    resident: bool = False
    non_resident: bool = False
    natural_person: bool = False
    legal_entity: bool = False
    sme: bool = False
    large_company: bool = False
    student: bool = False
    employee: bool = False
    retiree: bool = False
    investor: bool = False
    entrepreneur: bool = False
    association: bool = False
    export_company: bool = False

    labels: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, bool]:
        return {
            "tre": self.tre,
            "resident": self.resident,
            "non_resident": self.non_resident,
            "natural_person": self.natural_person,
            "legal_entity": self.legal_entity,
            "sme": self.sme,
            "large_company": self.large_company,
            "student": self.student,
            "employee": self.employee,
            "retiree": self.retiree,
            "investor": self.investor,
            "entrepreneur": self.entrepreneur,
            "association": self.association,
            "export_company": self.export_company,
        }


def extract_legal_profile(question: str, project: Optional[Any] = None) -> LegalUserProfile:
    """Extrait le profil utilisateur — aucune inférence d'activité économique."""
    q = question or ""
    qn = _normalize(q)
    traits = [str(t) for t in (getattr(project, "traits", None) or [])]
    traits_n = _normalize(" ".join(traits))
    labels: List[str] = []

    from knowledge.person_type_extraction import is_tre_person_question
    from knowledge.multi_query_retrieval import is_tre_context

    tre = bool(
        is_tre_person_question(q)
        or is_tre_context(q)
        or "tre" in traits_n
        or "resident a l'etranger" in traits_n
    )
    if tre:
        labels.append("TRE")

    resident = bool(re.search(r"\bresid(?:ent|ant)?(?:e)?\s+(?:en\s+)?tunisie\b", qn))
    non_resident = bool(re.search(r"\bnon[- ]?resid", qn))
    student = bool(re.search(r"\betudiant|\b[ée]tudiant", qn))
    employee = bool(re.search(r"\bsalari[eé]|\bemploy[eé]", qn))
    retiree = bool(re.search(r"\bretrait[eé]|\bpension\b", qn))
    sme = bool(re.search(r"\bpme\b|petites\s+et\s+moyennes", qn))
    large_company = bool(re.search(r"\bgrande\s+entreprise|\bSA\b|\bmultinationale\b", qn))
    entrepreneur = bool(re.search(r"\bentrepreneur|\bcreateur\s+d['']?entreprise\b", qn))
    investor = bool(re.search(r"\binvestisseur\b|\binvestir\b", qn))
    association = bool(re.search(r"\bassociation\b|\bONG\b", qn))
    export_company = bool(re.search(r"exportatric|exportateur|totalement\s+exportatric", qn))
    legal_entity = bool(
        re.search(r"personne\s+morale|societe|entreprise|\bSARL\b|\bSA\b", qn)
        or sme
        or large_company
        or export_company
    )
    natural_person = bool(
        tre
        or employee
        or retiree
        or student
        or re.search(r"personne\s+physique|particulier", qn)
    )

    if student:
        labels.append("Étudiant")
    if employee:
        labels.append("Salarié")
    if retiree:
        labels.append("Retraité")
    if sme:
        labels.append("PME")
    if entrepreneur:
        labels.append("Entrepreneur")
    if investor:
        labels.append("Investisseur")

    return LegalUserProfile(
        tre=tre,
        resident=resident,
        non_resident=non_resident,
        natural_person=natural_person,
        legal_entity=legal_entity,
        sme=sme,
        large_company=large_company,
        student=student,
        employee=employee,
        retiree=retiree,
        investor=investor,
        entrepreneur=entrepreneur,
        association=association,
        export_company=export_company,
        labels=labels,
    )
