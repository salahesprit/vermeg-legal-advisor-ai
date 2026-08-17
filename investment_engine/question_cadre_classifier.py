"""Question → cadre lexical proposal for RetrievalPlanner (P20).

Used only when clarification guidance leaves cadre_key unknown.
Clarification answers and KnowledgeState.legal_object always outrank this layer.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Literal, Tuple

CadreConfidence = Literal["HIGH", "MEDIUM", "LOW", "NONE"]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass(frozen=True)
class QuestionCadreProposal:
    cadre_key: str
    confidence: CadreConfidence
    matched_keywords: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_actionable(self) -> bool:
        """HIGH/MEDIUM may fill unknown cadre; LOW/NONE do not."""
        return self.confidence in ("HIGH", "MEDIUM") and bool(
            self.cadre_key
        ) and self.cadre_key != "unknown"


# Priority order: vat > exchange > export > import > company > investment >
# business_fiscal > employment
_CADRE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "vat",
        re.compile(
            r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajoutee|taux\s+reduit|"
            r"franchise\s+(?:de\s+)?tva|suspension\s+(?:de\s+)?tva|"
            r"exoneration\s+(?:de\s+)?tva",
            re.I,
        ),
    ),
    (
        "exchange",
        re.compile(
            r"compte\s+en\s+devises|compte\s+devises|code\s+des\s+changes|"
            r"\bbct\b|banque\s+centrale|"
            r"rapatriement|compte\s+convertible|"
            r"operation(?:s)?\s+de\s+change|controle\s+des\s+changes|"
            r"transfert\s+de\s+devises|"
            r"(?<![a-z])devises?(?![a-z])",
            re.I,
        ),
    ),
    (
        "export",
        re.compile(
            r"totalement\s+exportatrice|entreprise\s+totally?\s+exportatrice|"
            r"entreprise\s+(?:totalement\s+)?exportatrice|"
            r"\bexportateur(?:s)?\b|regime\s+export|avantages?\s+export|"
            r"\bexportation\b",
            re.I,
        ),
    ),
    (
        "import",
        re.compile(
            r"\bdouane(?:s)?\b|importation|droits?\s+de\s+douane|"
            r"tarif\s+douanier|\bimporter\b",
            re.I,
        ),
    ),
    (
        "company",
        re.compile(
            r"\bsarl\b|\bsuarl\b|"
            r"constitution\s+(?:de\s+)?societe|"
            r"creation\s+(?:d[' ]?une?\s+)?societe|"
            r"creation\s+d[' ]?entreprise|"
            r"registre\s+(?:de\s+|du\s+)?commerce|\brne\b|"
            r"code\s+des\s+societes",
            re.I,
        ),
    ),
    (
        "investment",
        re.compile(
            r"\binvestissement\b|\binvestisseur(?:s)?\b|loi\s+2016[- ]?71|"
            r"declaration\s+(?:d[' ]?)?investissement|"
            r"prime(?:s)?\s+(?:d[' ]?)?investissement|"
            r"zone(?:s)?\s+de\s+developpement\s+regional|\bzdr\b|"
            r"developpement\s+regional|"
            r"prime(?:s)?\s+(?:de\s+)?developpement\s+regional|"
            r"decret\s+2017[- ]?389|loi\s+de\s+l[' ]?investissement",
            re.I,
        ),
    ),
    (
        "business_fiscal",
        re.compile(
            r"\bpme\b|\btpe\b|\bstartup(?:s)?\b|"
            r"petites?\s+(?:et\s+)?moyennes?\s+entreprises?|"
            r"impot\s+sur\s+les\s+societes|"
            r"benefice\s+imposable|"
            r"regime\s+fiscal\s+(?:des\s+)?(?:entreprises?|societes?)|"
            r"fiscalite\s+(?:des\s+)?entreprises?",
            re.I,
        ),
    ),
    (
        "employment",
        re.compile(
            r"\bsalarie(?:s)?\b|\bemployeur(?:s)?\b|\bcnss\b|"
            r"\birpp\b|securite\s+sociale|"
            r"revenus?\s+salariaux|contrat\s+de\s+travail",
            re.I,
        ),
    ),
)

_WEAK_FISCAL_RE = re.compile(
    r"avantages?\s+fiscaux?|exoneration(?:s)?\s+fiscale?|"
    r"\bfiscal(?:ite)?\b|loi\s+de\s+finances?",
    re.I,
)

_BUSINESS_ANCHOR_RE = re.compile(
    r"\bpme\b|\btpe\b|entreprise(?:s)?|societe(?:s)?|startup|"
    r"impot\s+sur\s+les\s+societes|investisseur(?:s)?|investissement(?:s)?|projet",
    re.I,
)


def classify_question_cadre(original_question: str) -> QuestionCadreProposal:
    """Infer a cadre proposal from the user question text alone."""
    q = _normalize(original_question or "")
    if not q:
        return QuestionCadreProposal("unknown", "NONE", ())

    chosen = "unknown"
    hits: List[str] = []

    for cadre_key, pattern in _CADRE_PATTERNS:
        matches = list(pattern.finditer(q))
        if matches:
            chosen = cadre_key
            hits = [m.group(0) for m in matches]
            break

    # Compound: avantages fiscaux + business anchor → business_fiscal
    # when nothing higher-priority matched
    if chosen == "unknown" and _WEAK_FISCAL_RE.search(q) and _BUSINESS_ANCHOR_RE.search(q):
        chosen = "business_fiscal"
        hits = [m.group(0) for m in _WEAK_FISCAL_RE.finditer(q)]
        hits += [m.group(0) for m in _BUSINESS_ANCHOR_RE.finditer(q)]

    # Regional primes without the word investissement
    if chosen == "unknown" and re.search(
        r"prime(?:s)?.{0,48}regional|regional.{0,48}prime", q
    ):
        chosen = "investment"
        hits = ["prime", "regional"]

    if chosen == "unknown":
        if _WEAK_FISCAL_RE.search(q):
            weak_hits = [m.group(0) for m in _WEAK_FISCAL_RE.finditer(q)]
            return QuestionCadreProposal(
                "unknown", "LOW", tuple(dict.fromkeys(weak_hits))
            )
        return QuestionCadreProposal("unknown", "NONE", ())

    distinct = tuple(dict.fromkeys(h.lower().strip() for h in hits if h))
    n = len(distinct)

    if chosen == "business_fiscal":
        has_pme = bool(
            re.search(r"\bpme\b|petites?\s+(?:et\s+)?moyennes?|startup|\btpe\b", q)
        )
        has_fiscal = bool(
            _WEAK_FISCAL_RE.search(q)
            or re.search(r"impot|exoneration|benefice\s+imposable", q)
        )
        if (has_pme and has_fiscal) or re.search(r"impot\s+sur\s+les\s+societes", q):
            conf: CadreConfidence = "HIGH"
        elif n >= 2:
            conf = "HIGH"
        else:
            conf = "MEDIUM"
    elif n >= 2:
        conf = "HIGH"
    else:
        conf = "MEDIUM"

    return QuestionCadreProposal(chosen, conf, distinct)


def question_cadre_classifier(original_question: str) -> QuestionCadreProposal:
    """Task-facing alias for ``classify_question_cadre``."""
    return classify_question_cadre(original_question)
