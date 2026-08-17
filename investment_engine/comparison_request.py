"""Détection du mode comparaison juridique — branche isolée (clarification).

Ne modifie pas les flux TRE / TVA exonération / investissement / import / change.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


# Indices d'intention comparative (hors « meilleur lieu » géographique)
_COMPARISON_SIGNAL_RE = re.compile(
    r"(?:"
    r"\bdiff[ée]rence\b|\bdifference\b|"
    r"\bcomparaison\b|\bcomparer\b|\bcompare\b|\bcomparons\b|\bcomparez\b|"
    r"\bversus\b|\bvs\.?\b|"
    r"\b[ée]volution\b|\bevolution\b|"
    r"\bchangement\b|\bmodifications?\b|"
    r"\bnouveaut[ée]s?\b|"
    r"qu['’]?\s*est[- ]ce\s+qui\s+(?:change|a\s+chang[ée])|"
    r"\bpar\s+rapport\s+(?:[àa]|aux?)\b|"
    r"\bentre\b.{0,80}\bet\b"
    r")",
    re.I | re.S,
)

_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_LAW_NUMBER_YEAR_RE = re.compile(r"\b(20\d{2})-\d+\b")
_ARTICLE_RE = re.compile(r"\bart(?:icle)?\.?\s*(\d+)\b", re.I)
_LF_RE = re.compile(r"\bloi\s+de\s+finances?\b|\blf\s*(?:20\d{2})?\b", re.I)

_NOVELTY_RE = re.compile(
    r"\bnouveaut[ée]s?\b|\b[ée]volution\b|\bchangement\b|\bmodifications?\b|"
    r"qu['’]?\s*est[- ]ce\s+qui\s+(?:change|a\s+chang[ée])",
    re.I,
)

_TOPIC_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("TVA", re.compile(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajoutee", re.I)),
    ("TRE", re.compile(r"\btre\b|residant\s+a\s+l['’]?\s*etranger", re.I)),
    (
        "retenues à la source",
        re.compile(r"retenues?\s+[àa]\s+la\s+source|retenue\s+[àa]\s+la\s+source", re.I),
    ),
    (
        "régimes d'investissement",
        re.compile(r"r[ée]gimes?\s+d['’]?\s*investissement|loi\s+sur\s+l['’]?\s*investissement", re.I),
    ),
    ("avantages fiscaux", re.compile(r"avantages?\s+fiscaux?", re.I)),
    ("investissement", re.compile(r"\binvestissement\b|\binvestir\b", re.I)),
)


@dataclass(frozen=True)
class ComparisonRequest:
    """Résultat de detect_comparison_request."""

    comparison_mode: bool
    years: List[int] = field(default_factory=list)
    articles: List[str] = field(default_factory=list)
    topic: str = "dispositions fiscales"
    implicit_prior_year: bool = False
    reason: str = ""


def _extract_years(question: str) -> List[int]:
    q = question or ""
    all_years = sorted({int(y) for y in _YEAR_RE.findall(q)})
    # LF2026 / lf 2026 collés
    all_years = sorted(
        set(all_years)
        | {int(y) for y in re.findall(r"\blf\s*(20\d{2})\b", q, re.I)}
        | {int(y) for y in re.findall(r"loi(?:s)?\s+de\s+finances?\s*(20\d{2})", q, re.I)}
    )
    law_number_years = {int(m.group(1)) for m in _LAW_NUMBER_YEAR_RE.finditer(q)}
    fiscal_explicit = {
        int(y) for y in re.findall(r"loi(?:s)?\s+de\s+finances?\s*(20\d{2})", q, re.I)
    }
    fiscal_explicit |= {int(y) for y in re.findall(r"\blf\s*(20\d{2})\b", q, re.I)}
    fiscal_explicit |= {int(y) for y in re.findall(r"finances?\s+(20\d{2})", q, re.I)}
    out: List[int] = []
    for y in all_years:
        if y in law_number_years and y not in fiscal_explicit:
            continue
        out.append(y)
    return out


def _extract_articles(question: str) -> List[str]:
    return list(dict.fromkeys(_ARTICLE_RE.findall(question or "")))


def _detect_topic(question: str) -> str:
    for label, pat in _TOPIC_PATTERNS:
        if pat.search(question or ""):
            return label
    return "dispositions fiscales"


def _has_comparison_signal(question: str) -> bool:
    return bool(_COMPARISON_SIGNAL_RE.search(question or ""))


def _has_dual_legal_refs(
    question: str,
    years: List[int],
    articles: List[str],
) -> Tuple[bool, bool]:
    """Retourne (has_dual, implicit_prior_year)."""
    if len(years) >= 2:
        return True, False
    if len(articles) >= 2:
        return True, False
    # Nouveautés / évolution d'une seule LF → comparaison implicite avec l'année N-1
    if _NOVELTY_RE.search(question or "") and len(years) == 1:
        return True, True
    # Deux mentions LF + signal comparatif déjà vérifié en amont
    if len(_LF_RE.findall(question or "")) >= 2 and len(years) >= 1:
        return True, False
    return False, False


def detect_comparison_request(question: str) -> Optional[ComparisonRequest]:
    """True-path comparaison juridique : signal comparatif + deux références légales.

    Retourne None si ce n'est pas une demande de comparaison (les autres flux
    clarification restent inchangés).
    """
    q = (question or "").strip()
    if not q:
        return None

    if not _has_comparison_signal(q):
        return None

    years = _extract_years(q)
    articles = _extract_articles(q)
    has_dual, implicit_prior = _has_dual_legal_refs(q, years, articles)
    if not has_dual:
        return None

    topic = _detect_topic(q)
    reason_parts = ["comparison_signal"]
    if len(years) >= 2:
        reason_parts.append(f"years:{years[0]}-{years[1]}")
    elif implicit_prior and years:
        reason_parts.append(f"novelty_year:{years[0]}")
    if len(articles) >= 2:
        reason_parts.append(f"articles:{','.join(articles[:4])}")

    return ComparisonRequest(
        comparison_mode=True,
        years=years,
        articles=articles,
        topic=topic,
        implicit_prior_year=implicit_prior,
        reason="+".join(reason_parts),
    )


def build_comparison_enriched_query(
    question: str,
    request: Optional[ComparisonRequest] = None,
) -> str:
    """Requête enrichie pour le RAG comparatif."""
    req = request or detect_comparison_request(question)
    if req is None or not req.comparison_mode:
        return (question or "").strip()

    topic = req.topic or "dispositions fiscales"
    years = list(req.years)
    if req.implicit_prior_year and len(years) == 1:
        y = years[0]
        years = [y - 1, y]

    if len(years) >= 2:
        y1, y2 = years[0], years[-1]
        body = (
            f"Comparer les dispositions relatives à {topic} entre la Loi de finances {y1} "
            f"et la Loi de finances {y2}. "
            "Identifier les articles concernés. "
            "Identifier les modifications. "
            "Identifier les suppressions. "
            "Identifier les nouvelles dispositions."
        )
    elif len(req.articles) >= 2:
        a1, a2 = req.articles[0], req.articles[1]
        body = (
            f"Comparer l'article {a1} et l'article {a2} concernant {topic}. "
            "Identifier les dispositions, modifications, suppressions et nouveautés."
        )
    else:
        body = (
            f"Comparer les dispositions relatives à {topic}. "
            "Identifier les articles concernés, modifications, suppressions et nouvelles dispositions."
        )

    original = (question or "").strip()
    if original and _normalize(original) not in _normalize(body):
        return f"{body} Question d'origine : {original}"
    return body


__all__ = [
    "ComparisonRequest",
    "build_comparison_enriched_query",
    "detect_comparison_request",
]
