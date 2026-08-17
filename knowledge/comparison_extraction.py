"""Détection et extraction des comparaisons à deux sujets (A vs B)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

_COMPARISON_KEYWORDS = re.compile(
    r"\b(?:"
    r"diff[ée]rence|difference|"
    r"compar(?:er|ez|ons|aison|[ée]e?s?)|"
    r"versus|\bvs\.?\b|"
    r"qu['']est[- ]ce qui diff[èe]re|"
    r"meilleur|plus avantageux|lequel|laquelle"
    r")\b",
    re.I,
)

_SUBJECT_PATTERNS: List[re.Pattern] = [
    re.compile(
        r"^compar(?:er|ez|ons)\s+(?:les?\s+|l['']?\s*)?(.+?)\s+et\s+(?:les?\s+|l['']?\s*|aux?\s+)?(.+?)\??\s*$",
        re.I,
    ),
    re.compile(
        r"(?:quelle?\s+est\s+)?(?:la\s+)?(?:diff[ée]rence|comparaison)\s+entre\s+(.+?)\s+et\s+(.+?)\??\s*$",
        re.I,
    ),
    re.compile(
        r"(?:compar(?:er|aison)\s+(?:de|du|des|entre)\s+)?(.+?)\s+(?:vs\.?|versus)\s+(.+?)\??\s*$",
        re.I,
    ),
    re.compile(
        r"(?:diff[ée]rence|comparaison)\s+(?:de|du|des|entre)\s+(.+?)\s+et\s+(.+?)\??\s*$",
        re.I,
    ),
    re.compile(
        r"(?:quelle?\s+est\s+)?(?:la\s+)?(?:diff[ée]rence|comparaison)\s+d[''](.+?)\s+et\s+d[''](.+?)\??\s*$",
        re.I,
    ),
]

_YEAR_TOKEN = re.compile(r"\b(20\d{2})\b")

_GOVERNORATE_COMPARISON = re.compile(
    r"\b(?:gouvernorat|r[ée]gion|ville|commune)\b|"
    r"\b(?:tozeur|kebili|djerba|hammamet|sfax|sousse|monastir|nabeul|bizerte|kairouan)\b",
    re.I,
)


@dataclass(frozen=True)
class DualComparisonSubjects:
    subject_a: str
    subject_b: str
    label_a: str
    label_b: str


def _clean_subject(raw: str) -> str:
    s = re.sub(r"\s+", " ", (raw or "").strip(" ?.,;"))
    s = re.sub(r"\baug\s+mentation\b", "augmentation", s, flags=re.I)
    s = re.sub(r"\bdeveloppe\s+ment\b", "developpement", s, flags=re.I)
    s = re.sub(r"^(?:les?|la|le|l['']|des|du|de|d['']|un|une)\s+", "", s, flags=re.I)
    s = re.sub(
        r"\s+selon\s+(?:le\s+)?code\s+des\s+changes.*$",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\s+(?:au\s+regard\s+de|selon|en\s+vertu\s+de|dans\s+le\s+cadre\s+de)\s+"
        r"(?:la\s+)?(?:loi\s+sur\s+l['']?investissement|loi\s+de\s+finances?|"
        r"code\s+des\s+changes|code\s+de\s+l['']?investissement).*$",
        "",
        s,
        flags=re.I,
    )
    return s.strip()


def _short_label(subject: str, *, max_len: int = 48) -> str:
    s = _clean_subject(subject)
    s = s[0].upper() + s[1:] if s else s
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def has_comparison_keyword(question: str) -> bool:
    return bool(_COMPARISON_KEYWORDS.search(question or ""))


def is_year_comparison(question: str, intent: Optional[dict] = None) -> bool:
    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    if is_cumulative_benefits_question(question):
        return False
    years = list((intent or {}).get("years") or [])
    if len(years) >= 2:
        return True
    found = sorted({int(y) for y in _YEAR_TOKEN.findall(question or "")})
    return len(found) >= 2


def extract_dual_comparison_subjects(
    question: str,
    *,
    intent: Optional[dict] = None,
) -> Optional[DualComparisonSubjects]:
    """Extrait les deux sujets comparés (hors comparaison inter-années)."""
    q = (question or "").strip()
    if not q or not has_comparison_keyword(q):
        return None
    if is_year_comparison(q, intent):
        return None

    for pattern in _SUBJECT_PATTERNS:
        match = pattern.search(q)
        if not match:
            continue
        raw_a, raw_b = match.group(1).strip(), match.group(2).strip()
        subject_a = _clean_subject(raw_a)
        subject_b = _clean_subject(raw_b)
        if len(subject_a) < 4 or len(subject_b) < 4:
            continue
        if subject_a.casefold() == subject_b.casefold():
            continue
        # Évite les comparaisons géographiques (pipeline dédié gouvernorats / villes)
        if _GOVERNORATE_COMPARISON.search(q) and not re.search(
            r"prime|tva|imp[ôo]t|d[ée]cret|loi|compte|devise|sarl|sa\b|import|export",
            q,
            re.I,
        ):
            return None
        return DualComparisonSubjects(
            subject_a=subject_a,
            subject_b=subject_b,
            label_a=_short_label(subject_a),
            label_b=_short_label(subject_b),
        )

    return None


@dataclass(frozen=True)
class ComparisonProjectSide:
    """Un côté de comparaison — sujet textuel + profil métier résolu."""

    subject: str
    label: str
    project_type: Optional[str] = None


def detect_comparison_projects(
    subjects: DualComparisonSubjects,
) -> Tuple[ComparisonProjectSide, ComparisonProjectSide]:
    """Résout les deux profils métier (tourism, photovoltaic, …) depuis les sujets A/B."""
    from knowledge.comparison_retrieval import (
        filter_legal_facts_by_subject,
        label_for_comparison_subject,
        resolve_comparison_measure_type,
        resolve_subject_project_type,
    )

    refined = refine_comparison_labels(subjects)

    def _side(subject: str, fallback_label: str) -> ComparisonProjectSide:
        ptype = resolve_subject_project_type(subject) or resolve_comparison_measure_type(subject)
        label = label_for_comparison_subject(subject) or fallback_label
        return ComparisonProjectSide(subject=subject, label=label, project_type=ptype)

    return (
        _side(refined.subject_a, refined.label_a),
        _side(refined.subject_b, refined.label_b),
    )


def refine_comparison_labels(subjects: DualComparisonSubjects) -> DualComparisonSubjects:
    """Libellés courts issus des profils métier (ex. « Hôtel / projet touristique »)."""
    from knowledge.comparison_retrieval import label_for_comparison_subject

    la = label_for_comparison_subject(subjects.subject_a) or subjects.label_a
    lb = label_for_comparison_subject(subjects.subject_b) or subjects.label_b
    return DualComparisonSubjects(
        subject_a=subjects.subject_a,
        subject_b=subjects.subject_b,
        label_a=la,
        label_b=lb,
    )


def build_subject_retrieval_query(subject: str) -> str:
    """Requête de recherche ciblée pour un sujet de comparaison."""
    s = _clean_subject(subject)
    extras: List[str] = []
    low = s.casefold()
    if "developpement regional" in low.replace("é", "e").replace("è", "e") or "développement régional" in low:
        extras.extend(["prime de développement régional", "zones de développement régional", "décret 2017-389"])
    if "valeur ajout" in low or "augmentation" in low:
        extras.extend(["prime augmentation valeur ajoutée", "prime de compétitivité", "loi investissement article 19"])
    if "tva" in low or "valeur ajoutée" in low:
        extras.append("taxe sur la valeur ajoutée taux exonération")
    if "douane" in low:
        extras.extend(["droits de douane exonération importation", "douane importation"])
    if re.search(r"personne\s+residente?\b", low) and "non" not in re.split(r"non[- ]?resident", low)[0]:
        extras.extend([
            "personne résidente définition",
            "TITRE II DEFINITIONS",
            "Code des changes personne résidente",
        ])
    if re.search(r"non[- ]?resident", low):
        extras.extend([
            "personne non-résidente définition",
            "régime non-résident",
            "TITRE II DEFINITIONS",
            "Code des changes personne non-résidente",
        ])
    if "bancaire" in low or re.search(r"compte\s+bancaire", low):
        extras.extend([
            "banque",
            "établissement bancaire",
            "ouverture compte bancaire",
            "circulaire BCT",
            "compte bancaire résident",
            "compte bancaire non résident",
        ])
    elif "compte" in low and "devise" in low:
        extras.extend(["circulaire BCT 2019-01", "ouverture compte devises"])
    if "convertible" in low or "dinar convertible" in low:
        extras.extend(["compte dinars convertibles", "BCT"])
    if "import" in low:
        extras.append("importation réglementation changes")
    if "export" in low:
        extras.append("exportation recettes devises")
    if "tourist" in low or "hôtel" in low or "hotel" in low:
        extras.extend(["incitations fiscales tourisme", "loi investissement hôtellerie"])
    if "photovolta" in low or "solaire" in low or "pv" in low:
        extras.extend(["incitations fiscales photovoltaïque", "énergies renouvelables"])
    if extras:
        return f"{s} {' '.join(extras[:4])}"
    return s


def is_pure_legal_investment_question(question: str) -> bool:
    """Cas 3 — avantages / primes / conditions sans localisation géographique."""
    from investment_engine.geo.city_extractor import extract_city_record
    from investment_engine.geo.governorate_extractor import extract_governorate

    q = question or ""
    if has_comparison_keyword(q) or is_year_comparison(q):
        return False
    if extract_governorate(q) or extract_city_record(q):
        return False
    return bool(
        re.search(
            r"\b(?:"
            r"prime(?:s)?|aide(?:s)?|subvention(?:s)?|incitation(?:s)?(?:\s+fiscale)?|avantage(?:s)?|"
            r"exon[ée]ration|loi.{0,25}investissement|"
            r"conditions?.{0,25}(?:obtention|[ée]ligib|b[ée]n[ée]ficier)|"
            r"puis[- ]?je\s+b[ée]n[ée]ficier|peut[- ]?on\s+b[ée]n[ée]ficier|"
            r"ai[- ]?je\s+droit|droit\s+[àa]|"
            r"quels?\s+sont\s+les\s+(?:avantages|incitations|primes|dispositifs)|"
            r"comment\s+obtenir|cadre\s+juridique|dispositif(?:s)?\s+d['']?investissement|"
            r"crit[èe]res?\s+d['']?[ée]ligibilit[ée]|"
            r"[ée]nergies?\s+renouvelables?"
            r")\b",
            q,
            re.I,
        )
    )


def investment_requires_geography(question: str, extraction: Any = None) -> bool:
    """True si la question exige une analyse géographique (ville / gouvernorat)."""
    from investment_engine.domain_detection import _INVESTMENT_VIABILITY_RE
    from investment_engine.geo.city_extractor import extract_city_record
    from investment_engine.geo.governorate_extractor import extract_governorate
    from knowledge.project_profile_loader import detect_project_type, get_project_profile

    q = question or ""
    governorate = extract_governorate(q)
    city_record = extract_city_record(q)
    if governorate or city_record:
        return True

    if extraction is not None:
        if getattr(extraction, "recommend_city", False) or getattr(extraction, "recommend_location", False):
            return True
        if getattr(extraction, "compare_governorates", False):
            return True

    project_type = detect_project_type(q)
    profile = get_project_profile(project_type) if project_type else None
    if project_type and profile and _INVESTMENT_VIABILITY_RE.search(q):
        return True

    return False


def is_legal_comparison_question(question: str, intent: Optional[dict] = None) -> bool:
    """Cas 4 — comparaison juridique A vs B ou inter-années (tous domaines)."""
    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    if is_cumulative_benefits_question(question):
        return False
    if is_year_comparison(question, intent):
        return True
    if extract_dual_comparison_subjects(question, intent=intent) is not None:
        return True
    return False


__all__ = [
    "ComparisonProjectSide",
    "DualComparisonSubjects",
    "build_subject_retrieval_query",
    "detect_comparison_projects",
    "extract_dual_comparison_subjects",
    "has_comparison_keyword",
    "is_year_comparison",
    "is_pure_legal_investment_question",
    "investment_requires_geography",
    "is_legal_comparison_question",
    "refine_comparison_labels",
]
