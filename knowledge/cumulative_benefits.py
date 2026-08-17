"""Questions de cumul d'avantages multi-corpus (investissement + LF + …).

Distinct des comparaisons inter-années (TVA 2024 vs 2026) ou A vs B.
"""

from __future__ import annotations

import re
import unicodedata
from typing import List

_CUMUL_RE = re.compile(
    r"\b(?:cumul(?:er|ation|able|s)?|combin(?:er|aison)|associer|concilier)\b",
    re.I,
)

_INVESTMENT_CORPUS_RE = re.compile(
    r"loi\s+(?:sur\s+l['']?)?investissement|"
    r"loi\s+d['']?investissement|"
    r"code\s+(?:de\s+l['']?)?investissement|"
    r"textes?\s+(?:de\s+)?(?:la\s+)?loi\s+(?:sur\s+l['']?)?investissement",
    re.I,
)

_FINANCE_CORPUS_RE = re.compile(
    r"loi(?:s)?\s+de\s+finances?|\blf\s*20|"
    r"avantages?\s+fiscaux?\s+pr[ée]vus\s+par\s+les\s+lois",
    re.I,
)

_EXPORT_RE = re.compile(
    r"entreprises?\s+totalement\s+exportatrices?|"
    r"totalement\s+exportatrice|"
    r"entreprises?\s+exportatrices?",
    re.I,
)

_ZDR_RE = re.compile(
    r"zone(?:s)?\s+de\s+d[ée]veloppement\s+r[ée]gional|\bzdr\b",
    re.I,
)

_CONDITIONS_LIMITS_RE = re.compile(
    r"\b(?:conditions?|limites?|plafonds?|restrictions?)\b",
    re.I,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def is_cumulative_benefits_question(question: str) -> bool:
    """Cumul explicite entre au moins deux corpus juridiques (investissement + LF…)."""
    q = question or ""
    norm = _normalize(q)

    has_cumul = bool(_CUMUL_RE.search(norm))
    has_investment = bool(_INVESTMENT_CORPUS_RE.search(q))
    has_finance = bool(_FINANCE_CORPUS_RE.search(q))

    # Cas typique : « cumuler loi investissement + LF 2025/2026 »
    if has_cumul and has_investment and has_finance:
        return True

    # Cumul + exportatrice + ZDR + conditions/limites (sans mot « cumul » parfois implicite)
    if has_cumul and has_investment and (
        _EXPORT_RE.search(q) or _ZDR_RE.search(q)
    ):
        return True

    # « peut-elle cumuler … avec les avantages … lois de finances »
    if has_cumul and has_finance and (
        _EXPORT_RE.search(q) or _ZDR_RE.search(q) or has_investment
    ):
        return True

    return False


def cumulative_retrieval_boost_terms(question: str) -> List[str]:
    """Termes additionnels pour orienter retrieval multi-corpus."""
    terms: List[str] = []
    q = question or ""
    if _INVESTMENT_CORPUS_RE.search(q) or is_cumulative_benefits_question(q):
        terms.extend([
            "loi investissement 2016-71",
            "décret 2017-389",
            "prime développement régional",
            "prime compétitivité",
            "article 19 loi investissement",
            "entreprise totalement exportatrice",
            "cumul primes plafond tiers coût",
        ])
    if _FINANCE_CORPUS_RE.search(q):
        terms.extend([
            "lois de finances avantages fiscaux",
            "exonération impôt sociétés",
            "cumul avantages fiscaux",
        ])
    if _EXPORT_RE.search(q):
        terms.extend([
            "entreprises totalement exportatrices incitations",
            "régime exportateur avantages",
        ])
    if _ZDR_RE.search(q):
        terms.extend([
            "zone développement régional prime",
            "incitations financières ZDR",
        ])
    if _CONDITIONS_LIMITS_RE.search(q):
        terms.extend(["conditions éligibilité", "plafond cumul primes", "limites cumul"])
    return terms


def enrich_cumulative_retrieval_query(question: str) -> str:
    """Requête enrichie pour agents finance + investissement."""
    if not is_cumulative_benefits_question(question):
        return question
    boost = cumulative_retrieval_boost_terms(question)
    if not boost:
        return question
    return f"{question.strip()} {' '.join(boost[:8])}"


__all__ = [
    "cumulative_retrieval_boost_terms",
    "enrich_cumulative_retrieval_query",
    "is_cumulative_benefits_question",
]
