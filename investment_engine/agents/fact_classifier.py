"""Classification, scoring contextuel et enrichissement des faits juridiques."""

from __future__ import annotations

import re
import unicodedata
from enum import Enum
from typing import List, Literal, Optional, Tuple

from investment_engine.agents.base import LegalFactEntry
from investment_engine.domain_detection import LegalDomain

MIN_WORDS = 6
MIN_DISPLAY_QUESTION_SCORE = 0.35

QuestionFocus = Literal["advantages", "obligations", "conditions", "sanctions", "general"]


class FactType(str, Enum):
    ADVANTAGE = "advantage"
    CONDITION = "condition"
    OBLIGATION = "obligation"
    PROHIBITION = "prohibition"
    SANCTION = "sanction"
    DEADLINE = "deadline"
    BENEFICIARY = "beneficiary"
    DEFINITION = "definition"
    DESCRIPTION = "description"
    PROCEDURE = "procedure"
    RESTRICTION = "restriction"
    LOSS_OF_BENEFITS = "loss_of_benefits"
    OTHER = "other"


_INCOMPLETE_PREFIXES = (
    "dans les conditions",
    "sous réserve",
    "sous reserve",
    "conformément",
    "conformement",
    "selon les dispositions",
    "selon",
    "au sens",
    "en vertu de",
    "en vertu des",
    "nonobstant",
    "sans préjudice",
    "sans prejudice",
    "par dérogation",
    "par derogation",
    "à condition que",
    "a condition que",
    "tel que défini",
    "tel que defini",
    "aux fins de",
    "pour les besoins de",
)

_WITHDRAWAL_RE = re.compile(
    r"retrait|perte.{0,30}b[ée]n[ée]fice|cessation|arr[êe]t.{0,30}(?:activit|projet)|"
    r"annulation.{0,30}avantage|caducit|d[ée]ch[ée]ance|remise\s+en\s+cause|"
    r"manquement.{0,40}condition|non[- ]?respect.{0,40}obligation",
    re.I,
)

_SANCTION_RE = re.compile(
    r"infraction|tentative\s+d['']?infraction|r[ée]pression|sanction\s+p[ée]nale|"
    r"poursuites?\s+p[ée]nales?|contrevenant|amende\s+p[ée]nale|peine\s+d['']?emprisonnement",
    re.I,
)

_ADVANTAGE_RE = re.compile(
    r"exon[ée]ration|abattement|franchise\s+fiscale|prime\s+d|prime\s+de|"
    r"cr[ée]dit\s+bonifi|r[ée]duction\s+d['']?imp|r[ée]duction\s+fiscale|"
    r"subvention|incitation|avantage\s+fiscal|b[ée]n[ée]ficier",
    re.I,
)

_OBLIGATION_RE = re.compile(
    r"domiciliation|domicili|rapatriement|justificatif|tenu\s+de|obligation|"
    r"doiv?ent?\s+être|devra(?:ient)?\s+être|soumis\s+à|compte\s+en\s+devise",
    re.I,
)

_CONDITION_RE = re.compile(
    r"condition|éligib|eligib|agrément|respect\s+des|critères?\s+d['']?éligibilit",
    re.I,
)

_REAL_CONDITION_RE = re.compile(
    r"à\s+condition\s+de|a\s+condition\s+de|"
    r"sous\s+r[ée]serve\s+de|sous\s+reserve\s+de|"
    r"subordonn[ée]?\s+[àa]|"
    r"uniquement\s+si|"
    r"lorsque|"
    r"apr[eè]s\s+obtention|"
    r"sur\s+pr[ée]sentation\s+de|"
    r"conform[ée]ment\s+[àa]|conformement\s+a|"
    r"apr[eè]s\s+autorisation|"
    r"est\s+exig[ée]|sont\s+exig[ée]s|"
    r"est\s+obligatoire|sont\s+obligatoires|"
    r"\bdoit\b|\bdoivent\b|"
    r"est\s+tenu\s+de|sont\s+tenus\s+de",
    re.I,
)

_DESCRIPTION_RE = re.compile(
    r"^\s*(?:"
    r"b[ée]n[ée]ficiaires?\s*:|"
    r"objet\s*:|"
    r"champ\s+d['’]application\s*:|"
    r"port[ée]e\s*:|"
    r"conditions?\s+de\s+leur\s+octroi|"
    r"le\s+pr[ée]sent\s+article|"
    r"le\s+r[ée]gime\s+concerne|"
    r"les?\s+tunisiens?\s+r[ée]sidents?\s+[àa]\s+l['’]?[ée]tranger"
    r")",
    re.I,
)

_PROCEDURE_RE = re.compile(
    r"proc[ée]dure|dossier\s+à\s+d[ée]poser|formulaire|demande\s+d['']?agrément|"
    r"pièces?\s+à\s+fournir|d[ée]claration\s+pr[ée]alable",
    re.I,
)

_DEADLINE_RE = re.compile(
    r"d[ée]lai|dans\s+un\s+d[ée]lai|au\s+plus\s+tard|avant\s+le\s+\d|échéance|echeance",
    re.I,
)

_BENEFICIARY_RE = re.compile(
    r"b[ée]n[ée]ficiaires?|entreprises?\s+éligibles?|entreprises?\s+eligibles?|"
    r"peuvent\s+b[ée]n[ée]ficier|ont\s+droit",
    re.I,
)

_QUESTION_ADVANTAGE_RE = re.compile(
    r"avantages?\s+fiscaux?|quels?\s+(?:sont\s+les\s+)?avantages|les\s+avantages|"
    r"\bavantages?\b|incitations?|primes?\s+d['']?investissement|"
    r"b[ée]n[ée]ficier\s+d['']?avantages|r[ée]ductions?\s+fiscales?",
    re.I,
)

_QUESTION_OBLIGATION_RE = re.compile(
    r"obligations?|code\s+des\s+changes|domiciliation|devise|rapatriement",
    re.I,
)

_QUESTION_SANCTION_RE = re.compile(
    r"sanctions?|infractions?|p[ée]nalit[ée]s?|r[ée]pression",
    re.I,
)

_TRAIT_LABELS = {
    "totally_exporting_company": "Entreprise totalement exportatrice",
    "totally_exporting": "Entreprise totalement exportatrice",
    "export_company": "Entreprise exportatrice",
    "zdr": "Zone de développement régional",
    "regional_development_zone": "Zone de développement régional",
}

_OBLIGATION_SUMMARY_RULES = (
    (re.compile(r"domicili", re.I), "Domiciliation bancaire des recettes en devises"),
    (re.compile(r"rapatriement", re.I), "Rapatriement des recettes de change"),
    (re.compile(r"justificatif", re.I), "Justificatifs des opérations de commerce extérieur"),
    (re.compile(r"compte\s+en\s+devise|devise\s+convertible", re.I), "Obligations relatives aux comptes en devises"),
    (re.compile(r"export", re.I), "Règles applicables aux opérations d'exportation"),
)

_FOCUS_PREFERRED: dict[QuestionFocus, Tuple[FactType, ...]] = {
    "advantages": (FactType.ADVANTAGE, FactType.BENEFICIARY, FactType.CONDITION),
    "obligations": (FactType.OBLIGATION, FactType.PROCEDURE, FactType.RESTRICTION),
    "conditions": (FactType.CONDITION, FactType.BENEFICIARY),
    "sanctions": (FactType.SANCTION, FactType.RESTRICTION),
    "general": tuple(FactType),
}

_FOCUS_DEPRIORITIZED: dict[QuestionFocus, Tuple[FactType, ...]] = {
    "advantages": (
        FactType.SANCTION, FactType.DEADLINE, FactType.PROCEDURE,
        FactType.OBLIGATION, FactType.OTHER,
    ),
    "obligations": (FactType.ADVANTAGE, FactType.SANCTION, FactType.OTHER),
    "conditions": (FactType.SANCTION, FactType.DEADLINE, FactType.OTHER),
    "sanctions": (FactType.ADVANTAGE, FactType.OTHER),
    "general": (FactType.OTHER,),
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_incomplete_fragment(text: str, *, is_canonical: bool = False) -> bool:
    """Rejette les morceaux de phrase juridique sans sens autonome.
    
    Args:
        text: Texte à analyser
        is_canonical: Si True, le texte provient d'un pattern canonique et est considéré comme valide
    """
    # Les labels canoniques sont toujours valides (proviennent de _CANONICAL_PATTERNS)
    if is_canonical:
        return False
    
    raw = (text or "").strip()
    if not raw:
        return True
    lowered = raw.casefold()
    words = lowered.split()
    if len(words) < 4:
        return True
    for prefix in _INCOMPLETE_PREFIXES:
        if lowered.startswith(prefix):
            return True
    if re.match(r"^(dans|sous|selon|conformément|conformement|au sens|en vertu)\b", lowered):
        if not _ADVANTAGE_RE.search(raw) and not _OBLIGATION_RE.search(raw):
            return True
    if lowered.endswith((" de la", " du", " des", " de", " d'", " à la", " au")):
        return True
    if len(words) < MIN_WORDS:
        if (
            _ADVANTAGE_RE.search(raw)
            or _OBLIGATION_RE.search(raw)
            or _BENEFICIARY_RE.search(raw)
            or re.search(r"r[ée]gime\s+applicable|peuvent\s+b[ée]n[ée]ficier|éligib|eligib", raw, re.I)
        ):
            return False
        return True
    return False


def normalize_trait_label(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return raw
    key = _normalize(raw).replace(" ", "_")
    if key in _TRAIT_LABELS:
        return _TRAIT_LABELS[key]
    fixed = re.sub(r"\btotally\b", "totalement", raw, flags=re.I)
    fixed = re.sub(r"\bexporting\b", "exportatrice", fixed, flags=re.I)
    fixed = re.sub(r"\bcompany\b", "entreprise", fixed, flags=re.I)
    fixed = re.sub(r"\s+", " ", fixed).strip()
    if re.search(r"totalement\s+export", fixed, re.I) and "entreprise" not in fixed.casefold():
        return "Entreprise totalement exportatrice"
    return fixed


def detect_question_focus(question: str) -> QuestionFocus:
    q = question or ""
    asks_advantages = question_asks_advantages(q)
    asks_obligations = bool(_QUESTION_OBLIGATION_RE.search(q))
    asks_sanctions = bool(_QUESTION_SANCTION_RE.search(q))
    # « Quels sont les avantages et obligations… » → ne pas déprioriser les avantages
    if asks_advantages and asks_obligations:
        return "general"
    if asks_advantages:
        return "advantages"
    if asks_sanctions:
        return "sanctions"
    if asks_obligations:
        return "obligations"
    if re.search(r"conditions?\s+d['']?éligibilit|éligib", q, re.I):
        return "conditions"
    return "general"


def question_asks_advantages(question: str) -> bool:
    return bool(_QUESTION_ADVANTAGE_RE.search(question or ""))


def classify_fact_type(
    text: str,
    *,
    question: str = "",
    domain: Optional[LegalDomain] = None,
) -> FactType:
    raw = text or ""
    if is_incomplete_fragment(raw):
        return FactType.OTHER
    if _DESCRIPTION_RE.search(raw):
        return FactType.DESCRIPTION
    if _SANCTION_RE.search(raw):
        return FactType.SANCTION
    if _WITHDRAWAL_RE.search(raw):
        if domain == "exchange":
            pass  # ne pas classer cessation comme perte d'avantages en change
        else:
            return FactType.LOSS_OF_BENEFITS
    if _DEADLINE_RE.search(raw):
        return FactType.DEADLINE
    if _PROCEDURE_RE.search(raw):
        return FactType.PROCEDURE
    if _ADVANTAGE_RE.search(raw):
        return FactType.ADVANTAGE
    if _BENEFICIARY_RE.search(raw) and not _CONDITION_RE.search(raw):
        return FactType.BENEFICIARY
    if re.search(r"r[ée]gime\s+applicable", raw, re.I):
        return FactType.ADVANTAGE
    if domain == "exchange" and _OBLIGATION_RE.search(raw):
        return FactType.OBLIGATION
    if _OBLIGATION_RE.search(raw):
        return FactType.OBLIGATION
    if _CONDITION_RE.search(raw) and is_real_legal_condition(raw):
        return FactType.CONDITION
    if _CONDITION_RE.search(raw):
        return FactType.DESCRIPTION
    if re.search(r"restriction|interdiction|plafond|limite|prohiber", raw, re.I):
        return FactType.RESTRICTION
    return FactType.OTHER


def is_real_legal_condition(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    if _DESCRIPTION_RE.search(raw):
        return False
    return bool(_REAL_CONDITION_RE.search(raw))


# Alias rétrocompatible
def classify_fact(text: str, *, question: str = "", domain: Optional[LegalDomain] = None) -> str:
    mapping = {
        FactType.ADVANTAGE: "tax_advantage",
        FactType.BENEFICIARY: "financial_incentive",
        FactType.CONDITION: "condition",
        FactType.OBLIGATION: "obligation",
        FactType.SANCTION: "infraction",
        FactType.PROHIBITION: "restriction",
        FactType.LOSS_OF_BENEFITS: "withdrawal",
        FactType.RESTRICTION: "restriction",
        FactType.DEFINITION: "other",
        FactType.DESCRIPTION: "other",
        FactType.DEADLINE: "other",
        FactType.PROCEDURE: "other",
        FactType.OTHER: "other",
    }
    return mapping[classify_fact_type(text, question=question, domain=domain)]


def compute_fact_scores(
    text: str,
    fact_type: FactType,
    *,
    question: str = "",
    domain: Optional[LegalDomain] = None,
) -> Tuple[float, float, float]:
    """Retourne (question_score, importance, score)."""
    focus = detect_question_focus(question)
    question_score = 0.45
    importance = 0.5

    if fact_type in _FOCUS_PREFERRED.get(focus, ()):
        question_score += 0.35
    if fact_type in _FOCUS_DEPRIORITIZED.get(focus, ()):
        question_score -= 0.45

    if focus == "advantages" and fact_type == FactType.ADVANTAGE:
        question_score += 0.15
        importance = 0.85
    if focus == "advantages" and fact_type in (FactType.SANCTION, FactType.DEADLINE, FactType.PROCEDURE):
        question_score -= 0.35

    if domain == "exchange" and focus == "advantages" and fact_type == FactType.OBLIGATION:
        question_score -= 0.2

    q = _normalize(question)
    t = _normalize(text)
    if re.search(r"exportatric|exportation|devise|domiciliation|zdr|fiscal", q):
        if re.search(r"export|devise|domiciliation|zdr|fiscal|exon|prime", t):
            question_score += 0.12

    if len(text.split()) >= 10:
        importance += 0.08
    if fact_type == FactType.OTHER:
        question_score = 0.0
        importance = 0.0

    question_score = max(0.0, min(1.0, question_score))
    importance = max(0.0, min(1.0, importance))
    score = round(question_score * 0.6 + importance * 0.4, 3)
    return question_score, importance, score


def fact_matches_question(
    text: str,
    *,
    question: str = "",
    category: str = "other",
) -> bool:
    fact_type = classify_fact_type(text, question=question)
    q_score, _, _ = compute_fact_scores(text, fact_type, question=question)
    return q_score >= MIN_DISPLAY_QUESTION_SCORE


def should_discard_fact(
    text: str,
    *,
    question: str = "",
    category: str = "other",
    domain: Optional[LegalDomain] = None,
) -> bool:
    fact_type = classify_fact_type(text, question=question, domain=domain)
    if fact_type == FactType.OTHER:
        return True
    if fact_type == FactType.SANCTION and detect_question_focus(question) == "advantages":
        return True
    if domain == "exchange" and detect_question_focus(question) == "advantages":
        if re.search(r"ministre\s+peut\s+prohiber", text, re.I) and fact_type != FactType.OBLIGATION:
            return True
    q_score, _, _ = compute_fact_scores(text, fact_type, question=question, domain=domain)
    if fact_type == FactType.LOSS_OF_BENEFITS:
        return False
    if detect_question_focus(question) == "advantages" and fact_type in (
        FactType.SANCTION, FactType.DEADLINE, FactType.PROCEDURE,
    ):
        return True
    return q_score < 0.2


def score_fact_relevance(
    text: str,
    *,
    question: str = "",
    category: str = "other",
    domain: Optional[LegalDomain] = None,
) -> float:
    fact_type = classify_fact_type(text, question=question, domain=domain)
    _, _, score = compute_fact_scores(text, fact_type, question=question, domain=domain)
    return score


def is_displayable(entry: LegalFactEntry, *, section: str = "any") -> bool:
    if not entry.text or entry.fact_type == FactType.OTHER.value:
        return False
    min_score = 0.28 if section in ("obligation", "loss", "condition") else MIN_DISPLAY_QUESTION_SCORE
    if entry.question_score < min_score:
        if entry.fact_type not in (FactType.LOSS_OF_BENEFITS.value, FactType.CONDITION.value):
            if section not in ("obligation", "loss"):
                return False
    section_allowed = {
        "advantage": {FactType.ADVANTAGE.value, FactType.BENEFICIARY.value},
        "condition": {FactType.CONDITION.value},
        "obligation": {FactType.OBLIGATION.value, FactType.PROCEDURE.value},
        "restriction": {FactType.RESTRICTION.value},
        "loss": {FactType.LOSS_OF_BENEFITS.value},
        "sanction": {FactType.SANCTION.value},
        "any": {t.value for t in FactType if t != FactType.OTHER},
    }
    if section != "any" and entry.fact_type not in section_allowed.get(section, set()):
        return False
    return True


def enrich_fact_metadata(entry: LegalFactEntry) -> LegalFactEntry:
    """Enrichit label, nature et bénéficiaires pour un rendu structuré."""
    text = (entry.text or "").strip()
    if not text:
        return entry
    if not entry.label:
        entry.label = text.rstrip(".")
        if re.search(r"\bprime\b", text, re.I) and not re.search(r"prime de|prime d'", text, re.I):
            entry.label = re.sub(r"\bprime\b", "Prime de", text, count=1, flags=re.I).rstrip(".")
    if not entry.nature:
        if entry.fact_type == FactType.ADVANTAGE.value:
            if re.search(r"\bprime\b", text, re.I):
                entry.nature = "Prime d'investissement"
            elif re.search(r"exon|abattement|franchise", text, re.I):
                entry.nature = "Avantage fiscal"
            elif re.search(r"subvention|incitation", text, re.I):
                entry.nature = "Incitation financière"
            else:
                entry.nature = "Avantage ou incitation"
        elif entry.fact_type == FactType.BENEFICIARY.value and not entry.beneficiaries:
            entry.beneficiaries = [text]
    if entry.fact_type == FactType.BENEFICIARY.value and text not in entry.beneficiaries:
        if not entry.beneficiaries:
            entry.beneficiaries = [text]
    return entry


def build_fact_entry(
    text: str,
    domain: LegalDomain,
    sources: List[str],
    *,
    question: str = "",
    conditions: Optional[List[str]] = None,
) -> Optional[LegalFactEntry]:
    """Construit un fait métier via le parser juridique (jamais un fragment brut)."""
    from investment_engine.agents.legal_fact_parser import parse_legal_fact

    parsed = parse_legal_fact(
        text, domain=domain, sources=sources, question=question,
    )
    if parsed is None:
        return None

    try:
        ft = FactType(parsed.fact_type)
    except ValueError:
        ft = FactType.OTHER
    q_score, importance, score = compute_fact_scores(
        parsed.label or parsed.text,
        ft,
        question=question,
        domain=domain,
    )
    parsed.question_score = q_score
    parsed.importance = importance
    parsed.score = score
    parsed.relevance = score
    parsed.question_match = q_score >= MIN_DISPLAY_QUESTION_SCORE

    # Conditions propres au fait (filtrées)
    if conditions:
        clean_conds: List[str] = []
        for cond in conditions:
            cfact = parse_legal_fact(cond, domain=domain, question=question, forced_category=FactType.CONDITION)
            if cfact:
                clean_conds.append(cfact.label or cfact.text)
        if clean_conds:
            parsed.conditions = clean_conds[:3]
    return enrich_fact_metadata(parsed)


def rank_fact_entries(entries: List[LegalFactEntry], limit: int = 12) -> List[LegalFactEntry]:
    ranked = sorted(
        [e for e in entries if e.text and e.fact_type != FactType.OTHER.value],
        key=lambda e: (e.question_score, e.importance, e.score),
        reverse=True,
    )
    return ranked[:limit]


def compress_obligation_summary(text: str) -> str:
    for pattern, label in _OBLIGATION_SUMMARY_RULES:
        if pattern.search(text or ""):
            return label
    raw = re.sub(r"\s+", " ", (text or "").strip())
    return raw
