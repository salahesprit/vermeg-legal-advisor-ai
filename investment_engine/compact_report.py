"""Extraction de faits juridiques et rapport compact pour Ministral 8B.

Intervient après fusion des articles — ne modifie pas le retrieval ni le reranker.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Pattern, Tuple

from investment_engine.geo_brief import GeographicBrief, LOW_GEO_SCORE_THRESHOLD
from investment_engine.legal_references import compact_source_citation
from investment_engine.llm_context import format_chunk_display_label
from investment_engine.query_extraction import InvestmentExtraction

# Cible : rapport < 500 tokens (~4 caractères / token en français)
MAX_REPORT_CHARS = 2200
INVESTMENT_CONTEXT_MAX_CHARS = 3200
MAX_FACTS_PER_CATEGORY = 6
MAX_LEGAL_BULLETS = 14
MAX_MISSING = 6

# ---------------------------------------------------------------------------
# Faits juridiques structurés
# ---------------------------------------------------------------------------

FactCategory = str

CATEGORIES: Tuple[FactCategory, ...] = (
    "advantages",
    "conditions",
    "limits",
    "procedures",
    "financial_aids",
    "tax_benefits",
    "renewable_energy",
    "withdrawal_conditions",
    "withdrawal_effects",
    "exceptions",
    "deadlines",
    "required_documents",
    "sanctions",
    "beneficiaries",
    "missing_information",
)


@dataclass
class LegalFacts:
    """Faits déduits uniquement des articles fusionnés."""

    advantages: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    limits: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    financial_aids: List[str] = field(default_factory=list)
    tax_benefits: List[str] = field(default_factory=list)
    renewable_energy: List[str] = field(default_factory=list)
    withdrawal_conditions: List[str] = field(default_factory=list)
    withdrawal_effects: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    deadlines: List[str] = field(default_factory=list)
    required_documents: List[str] = field(default_factory=list)
    sanctions: List[str] = field(default_factory=list)
    beneficiaries: List[str] = field(default_factory=list)
    missing_information: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    # Provenance réelle : fait normalisé → source citation de l'article qui l'a produit
    fact_provenance: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantages": list(self.advantages),
            "conditions": list(self.conditions),
            "limits": list(self.limits),
            "procedures": list(self.procedures),
            "financial_aids": list(self.financial_aids),
            "tax_benefits": list(self.tax_benefits),
            "renewable_energy": list(self.renewable_energy),
            "withdrawal_conditions": list(self.withdrawal_conditions),
            "withdrawal_effects": list(self.withdrawal_effects),
            "exceptions": list(self.exceptions),
            "deadlines": list(self.deadlines),
            "required_documents": list(self.required_documents),
            "sanctions": list(self.sanctions),
            "beneficiaries": list(self.beneficiaries),
            "missing_information": list(self.missing_information),
            "sources": list(self.sources),
            "fact_provenance": dict(self.fact_provenance),
        }

    def has_exploitable_content(self) -> bool:
        """True si au moins une catégorie contient un fait utilisable pour une réponse."""
        return bool(
            self.advantages
            or self.conditions
            or self.limits
            or self.procedures
            or self.financial_aids
            or self.tax_benefits
            or self.renewable_energy
            or self.withdrawal_conditions
            or self.withdrawal_effects
            or self.exceptions
            or self.sanctions
        )

    def all_legal_bullets(self) -> List[str]:
        """Liste plate pour le rapport compact — préfère les libellés courts."""
        raw: List[str] = []
        seen: set = set()
        for cat in (
            "advantages",
            "financial_aids",
            "tax_benefits",
            "renewable_energy",
            "conditions",
            "limits",
            "withdrawal_conditions",
            "withdrawal_effects",
            "exceptions",
            "sanctions",
            "procedures",
        ):
            for item in getattr(self, cat, []):
                key = _normalize(item)
                if key and key not in seen:
                    seen.add(key)
                    raw.append(item)

        # Garder le libellé le plus court si un fait en contient un autre
        raw.sort(key=len)
        kept: List[str] = []
        kept_norm: List[str] = []
        for item in raw:
            norm = _normalize(item)
            if any(norm in kn and norm != kn for kn in kept_norm):
                continue
            kept.append(item)
            kept_norm.append(norm)
        return kept


def has_exploitable_legal_facts(facts: Optional[LegalFacts]) -> bool:
    if facts is None:
        return False
    return facts.has_exploitable_content()


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


# Phrases canoniques détectées dans le texte (libellé court → catégorie)
_CANONICAL_PATTERNS: List[Tuple[Pattern, str, FactCategory]] = [
    (re.compile(r"tunisien.{0,25}r[ée]sident.{0,25}[ée]tranger", re.I), "Exonérations et avantages fiscaux applicables aux Tunisiens résidents à l'étranger.", "advantages"),
    (re.compile(r"non[- ]?r[ée]sident", re.I), "régime non-résident", "conditions"),
    (re.compile(r"prime\s+de\s+comp[ée]titivit[ée]", re.I), "prime compétitivité", "financial_aids"),
    (re.compile(r"totalement\s+exportatrices?|entreprises?\s+exportatrices?", re.I), "incitations entreprises exportatrices", "financial_aids"),
    (re.compile(r"prime\s+de\s+d[ée]veloppement\s+durable", re.I), "prime développement durable", "financial_aids"),
    (
        re.compile(r"prise\s+en\s+charge.{0,120}diff[ée]rence.{0,120}taux", re.I),
        "Bonification des intérêts des crédits d'investissement des PME.",
        "financial_aids",
    ),
    (
        re.compile(r"ligne(s)?\s+de\s+financement.{0,120}petites?\s+et\s+moyennes?", re.I),
        "Création de lignes de financement dédiées aux PME.",
        "financial_aids",
    ),
    (
        re.compile(r"augmentation\s+du\s+capital.{0,120}(?:BFPME|banque de financement)", re.I),
        "Renforcement du capital de la BFPME.",
        "financial_aids",
    ),
    (re.compile(r"petites et moyennes entreprises|\bPME\b|BFPME", re.I), "dispositifs PME (fiscal et financier)", "advantages"),
    (re.compile(r"prise\s+en\s+charge\s+(?:des\s+)?(?:cotisations\s+)?CNSS", re.I), "prise en charge CNSS", "financial_aids"),
    (re.compile(r"cumul\s+des\s+primes", re.I), "cumul des primes limité (voir texte)", "limits"),
    (re.compile(r"tiers\s+du\s+co[uû]t", re.I), "cumul des primes limité au tiers du coût", "limits"),
    (re.compile(r"plafond\s+de\s+cinq\s+millions", re.I), "plafond de cinq millions de dinars", "limits"),
    (re.compile(r"plafond", re.I), "plafond financier mentionné", "limits"),
    (re.compile(r"suspension\s+(?:de\s+la\s+taxe\s+sur\s+la\s+valeur\s+ajout[ée]e|(?:de\s+)?TVA)", re.I), "Suspension de la taxe sur la valeur ajoutée (TVA)", "advantages"),
    (re.compile(r"exon[ée]ration\s+(?:de\s+la\s+taxe\s+sur\s+la\s+valeur\s+ajout[ée]e|(?:de\s+)?TVA)", re.I), "Exonération de la taxe sur la valeur ajoutée (TVA)", "advantages"),
    (re.compile(r"tableau\s+[«\"]?[AB][»\"]?\s+nouveau\s+annex[ée]\s+au\s+code\s+de\s+la\s+taxe\s+sur\s+la\s+valeur\s+ajout[ée]e", re.I), "Modification des tableaux de TVA (Tableau A / Tableau B)", "advantages"),
    (re.compile(r"exon[ée]ration", re.I), "exonération fiscale mentionnée", "tax_benefits"),
    (re.compile(r"abattement", re.I), "abattement fiscal mentionné", "tax_benefits"),
    (re.compile(r"franchise\s+fiscale", re.I), "franchise fiscale", "tax_benefits"),
    (re.compile(r"subvention", re.I), "subvention mentionnée", "financial_aids"),
    (re.compile(r"cr[ée]dit\s+bonifi[ée]", re.I), "crédit bonifié", "financial_aids"),
    (re.compile(r"financement", re.I), "dispositif de financement", "financial_aids"),
    (re.compile(r"photovolta[ïi]que", re.I), "technologies photovoltaïques mentionnées", "renewable_energy"),
    (re.compile(r"[ée]nergies?\s+renouvelables?", re.I), "énergies renouvelables visées", "renewable_energy"),
    (re.compile(r"centrale\s+solaire", re.I), "centrale solaire / solaire", "renewable_energy"),
    (re.compile(r"autoproduction\s+d['']?[ée]lectricit[ée]", re.I), "autoproduction d'électricité", "renewable_energy"),
    (re.compile(r"zone\s+de\s+d[ée]veloppement\s+r[ée]gional", re.I), "zone de développement régional", "advantages"),
    (re.compile(r"d[ée]veloppement\s+r[ée]gional", re.I), "dispositif développement régional", "advantages"),
    (re.compile(r"loi\s+d['']?investissement|loi\s+de\s+l['']investissement", re.I), "cadre loi d'investissement", "advantages"),
    (re.compile(r"instance\s+tunisienne\s+de\s+l[\s']investissement|\bITI\b", re.I), "Instance Tunisienne de l'Investissement (ITI)", "procedures"),
    (re.compile(r"agr[ée]ment", re.I), "agrément requis", "procedures"),
    (re.compile(r"autorisation\s+administrative", re.I), "autorisation administrative", "procedures"),
    (re.compile(r"d[ée]claration\s+d['']investissement", re.I), "déclaration d'investissement", "procedures"),
    (
        re.compile(
            r"tenus?\s+de\s+(?:pr[ée]senter|remettre|d[ée]poser)|"
            r"remettre\s+l['']attestation|attestations?\s+ponctuelles?",
            re.I,
        ),
        "Obligation de présenter les justificatifs ou attestations liés à l'avantage.",
        "procedures",
    ),
    (re.compile(r"\bconditions?\s+d[''][ée]ligibilit[ée]", re.I), "conditions d'éligibilité", "conditions"),
    (re.compile(r"nonobstant", re.I), "dispositions sous conditions (nonobstant)", "conditions"),
    (re.compile(r"abrog[ée]", re.I), "disposition abrogée ou modifiée", "limits"),
    (re.compile(r"annulation\s+des\s+avantages", re.I), "annulation d'avantages mentionnée", "limits"),
]

# Retrait des avantages — causes (fait canonique court, pas la phrase du texte)
_WITHDRAWAL_CONDITION_PATTERNS: List[Tuple[Pattern, str]] = [
    (
        re.compile(r"manquement.{0,60}conditions?", re.I),
        "Manquement à l'une des conditions d'octroi des avantages.",
    ),
    (
        re.compile(r"non[- ]?respect.{0,60}(?:conditions?|obligations?)", re.I),
        "Non-respect des conditions ou obligations prévues par les textes.",
    ),
    (
        re.compile(r"n[''']?\s?ayant\s+pas\s+respect[ée]", re.I),
        "Non-respect des conditions ou obligations prévues par les textes.",
    ),
    (
        # Apurement en cause de retrait seulement dans un contexte de manquement
        re.compile(
            r"(?:n[''']?\s?ayant\s+pas\s+respect[ée]|non[- ]?respect|manquement|d[ée]faut)"
            r".{0,80}apurement",
            re.I,
        ),
        "Manquement à l'obligation d'apurement des attestations ponctuelles.",
    ),
    (
        re.compile(r"violation.{0,50}(?:conditions?|obligations?|dispositions?)", re.I),
        "Violation des obligations prévues par les textes.",
    ),
    (
        re.compile(r"cessation.{0,40}activit|arr[êe]t.{0,30}(?:du\s+projet|de\s+l['']activit)", re.I),
        "Cessation ou arrêt de l'activité du projet.",
    ),
    (
        re.compile(r"changement.{0,40}(?:destination|objet)|d[ée]tournement.{0,40}objet", re.I),
        "Changement de la destination ou de l'objet de l'investissement.",
    ),
    (
        re.compile(r"fausses?\s+d[ée]clarations?|d[ée]clarations?\s+(?:inexactes?|frauduleuses?)", re.I),
        "Déclaration inexacte ou frauduleuse.",
    ),
]

# Une cause de retrait implique la condition positive à respecter
_MIRRORED_CONDITIONS: Dict[str, str] = {
    "Manquement à l'une des conditions d'octroi des avantages.":
        "Respect des conditions du bénéfice des avantages fiscaux.",
    "Manquement à l'obligation d'apurement des attestations ponctuelles.":
        "Apurement des attestations ponctuelles dans les délais impartis.",
    "Non-respect des conditions ou obligations prévues par les textes.":
        "Respect des obligations prévues par les textes.",
}

# Retrait des avantages — effets (ce que l'administration peut faire)
_WITHDRAWAL_EFFECT_PATTERNS: List[Tuple[Pattern, str]] = [
    (
        re.compile(r"r[ée]vis(?:er|e[rs]?|ion)", re.I),
        "Révision des avantages fiscaux par l'administration.",
    ),
    (
        re.compile(r"redress(?:er|e[rs]?|ement)", re.I),
        "Redressement fiscal possible.",
    ),
    (
        re.compile(r"retrait", re.I),
        "Retrait des avantages ou incitations accordés.",
    ),
    (
        re.compile(r"perte.{0,30}b[ée]n[ée]fice|perd(?:re|u|ue|ent).{0,40}b[ée]n[ée]fice", re.I),
        "Perte du bénéfice des avantages.",
    ),
    (
        re.compile(r"remboursement.{0,60}(?:primes?|avantages?|montants?|sommes?)", re.I),
        "Remboursement des primes ou montants perçus.",
    ),
    (
        re.compile(r"remise\s+en\s+cause", re.I),
        "Remise en cause de l'avantage accordé.",
    ),
    (
        re.compile(r"caducit|d[ée]ch[ée]ance", re.I),
        "Caducité ou déchéance de l'avantage.",
    ),
    (
        re.compile(r"annulation.{0,40}(?:avantages?|incitations?|fiscal)", re.I),
        "Annulation des avantages accordés.",
    ),
    (
        re.compile(r"suppression.{0,40}(?:avantages?|incitations?|primes?)", re.I),
        "Suppression de l'avantage accordé.",
    ),
]

# Extraction phrase courte autour d'un motif générique
_CATEGORY_REGEX: Dict[FactCategory, Tuple[str, ...]] = {
    "advantages": (r"\bavantages?\b", r"\bincitations?\b", r"\bprime(s)?\b"),
    "conditions": (r"\bconditions?\b", r"\b[ée]ligib", r"\bsous\s+reserve\b"),
    "limits": (r"\bplafond\b", r"\blimit[ée]", r"\binterdiction\b", r"\bexclu"),
    "procedures": (r"\bproc[ée]dure\b", r"\bd[ée]p[oô]t\b", r"\bdemande\b"),
    "financial_aids": (r"\baide(s)?\s+financ", r"\bprime(s)?\b", r"\bsubvention"),
    "tax_benefits": (r"\bexon[ée]ration\b", r"\bfiscal", r"\bTVA\b"),
    "renewable_energy": (r"\bsolaire\b", r"\b[ée]olien\b", r"\brenouvelable\b"),
}


def _sentence_around(text: str, start: int, max_len: int = 280) -> str:
    """Extrait une phrase courte contenant le motif."""
    left = max(
        text.rfind(". ", 0, start),
        text.rfind("\n", 0, start),
        text.rfind("; ", 0, start),
    )
    if left == -1:
        left = 0
    else:
        left += 1

    # Avancer left jusqu'au premier caractère alpha
    while left < start and left < len(text) and not text[left].isalnum() and text[left] not in "«\"'(":
        left += 1

    right = text.find(".", start)
    if right == -1:
        right = text.find("\n", start)
    if right == -1:
        right = min(len(text), start + max_len)
    else:
        right += 1

    snippet = text[left:right].strip()
    snippet = re.sub(r"\s+", " ", snippet)
    if len(snippet) > max_len:
        cut = snippet[: max_len - 1].rsplit(" ", 1)[0]
        cut = re.sub(r"\s+(?:d'|l'|c'|qu'|n'|s'|m'|t'|de|du|des|ou|et|la|le|les|un|une|par|pour|sur|dans|en|à|a)\s*$", "", cut, flags=re.I)
        snippet = cut.rstrip(" ,;:-'’") + "."
    return snippet


def _extract_withdrawal_facts(
    text: str,
    bucket: Dict[FactCategory, List[str]],
    seen: Dict[FactCategory, set],
) -> None:
    """Extrait des faits canoniques courts (causes / effets du retrait), jamais la phrase brute.

    Chaque motif est validé dans une fenêtre locale contenant un contexte
    « avantage / incitation / bénéfice / fiscal » pour éviter les faux positifs
    (ex. « réviser la liste des activités »).
    """
    from knowledge.incentive_loss_retrieval import WITHDRAWAL_BENEFIT_CONTEXT_RE

    if not text or not WITHDRAWAL_BENEFIT_CONTEXT_RE.search(text):
        return

    def _match_in_benefit_window(pattern: Pattern) -> bool:
        for match in pattern.finditer(text):
            start = max(0, match.start() - 120)
            end = min(len(text), match.end() + 120)
            if WITHDRAWAL_BENEFIT_CONTEXT_RE.search(text[start:end]):
                return True
        return False

    for pattern, canonical in _WITHDRAWAL_CONDITION_PATTERNS:
        if _match_in_benefit_window(pattern):
            _add_fact(bucket, seen, "withdrawal_conditions", canonical)
            mirror = _MIRRORED_CONDITIONS.get(canonical)
            if mirror:
                _add_fact(bucket, seen, "conditions", mirror)

    for pattern, canonical in _WITHDRAWAL_EFFECT_PATTERNS:
        if _match_in_benefit_window(pattern):
            _add_fact(bucket, seen, "withdrawal_effects", canonical)


# --- Couche IE riche : exclusions, délais, documents, sanctions, bénéficiaires ---

# La capture accepte les points numériques (« 87.01 ») mais s'arrête aux fins de phrase
_EXCLUSION_CAPTURE_RE = re.compile(
    r"(?:ne\s+b[ée]n[ée]ficien?t\s+pas\s+(?:de\s+ce\s+privil[èe]ge|de\s+cet?\s+avantage)?|"
    r"sont\s+exclus?\s+(?:du\s+privil[èe]ge(?:\s+fiscal)?(?:\s+accord[ée])?"
    r"|du\s+b[ée]n[ée]fice|de\s+l['']avantage)?)"
    r"[\s,]*((?:[^.;\n]|\.(?=\d)){0,140})",
    re.I,
)

_EXCEPTION_MARKER_RE = re.compile(
    r"[àa]\s+l['']exception\s+(?:de|du|des)\s+([^.;,\n]{3,70})",
    re.I,
)

_DEADLINE_PATTERNS: List[Pattern] = [
    re.compile(r"d[ée]lai\s+ne\s+d[ée]passant\s+pas\s+([^.;,\n]{3,90})", re.I),
    re.compile(r"dans\s+un\s+d[ée]lai\s+(?:maximum\s+)?de\s+([^.;,\n]{3,90})", re.I),
    re.compile(r"au\s+plus\s+tard\s+(le\s+[^.;,\n]{3,60})", re.I),
    re.compile(r"dans\s+les\s+(\d+\s+jours?)", re.I),
    re.compile(r"avant\s+l['''][ée]xpiration\s+(?:de\s+|du\s+|des\s+)?([^.;,\n]{3,90})", re.I),
]

_REQUIRED_DOCS_RE = re.compile(
    r"tenus?\s+de\s+(?:pr[ée]senter|remettre|fournir|produire|d[ée]poser)|"
    r"pr[ée]senter\s+(?:le\s+)?document|remettre\s+l['']attestation|"
    r"sur\s+(?:la\s+)?base\s+d['']attestations?|justificatifs?\s+(?:exig[ée]|requis)|"
    r"pi[èe]ces\s+justificatives|justifie\s+l[''']op[ée]ration",
    re.I,
)

_APUREMENT_RE = re.compile(
    r"apurement\s+des\s+attestations|attestations?\s+ponctuelles?",
    re.I,
)

_SANCTIONS_RE = re.compile(
    r"p[ée]nalit[ée]s?|amendes?|sanctions?\s+(?:fiscales?|pr[ée]vues?|applicables?)|"
    r"major(?:ation|[ée]e?s?)\s+(?:de\s+retard|fiscale)",
    re.I,
)

# Sanction réelle du texte (montant, nature) — prioritaire sur le fait générique
_SANCTION_DETAIL_PATTERNS: List[Pattern] = [
    re.compile(
        r"(?:est\s+)?puni(?:e|es|s)?\s+d[''](?:une\s+)?((?:[^.;\n]|\.(?=\d)){5,160})",
        re.I,
    ),
    re.compile(
        r"(amende(?:\s+fiscale)?(?:\s+administrative)?\s+[ée]gale\s+[àa]\s+"
        r"(?:[^.;\n]|\.(?=\d)){3,120})",
        re.I,
    ),
    re.compile(r"(p[ée]nalit[ée]s?\s+de\s+retard(?:[^.;,\n]{0,60})?)", re.I),
]

# La capture s'arrête au verbe (« sont tenus », « doivent »…), pas à une longueur fixe
_BENEFICIARIES_CAPTURE_RE = re.compile(
    r"(?:les\s+)?b[ée]n[ée]ficiaires\s+(?:de\s+la\s+|de\s+l['']|du\s+|des\s+)([^.;\n]{5,220})|"
    r"au\s+profit\s+des\s+([^.;]{5,120})",
    re.I,
)

_BENEFICIARY_VERB_STOP_RE = re.compile(
    r"\s+(?:sont\s+tenus?|sont\s+soumis|doivent|peuvent|b[ée]n[ée]ficient)\b",
    re.I,
)


def _clean_capture(text: str, max_len: int = 90) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip(" ,;:-")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return cleaned


def _fact_sentence(prefix: str, detail: str) -> str:
    """Assemble « prefix : detail. » sans double ponctuation après une troncature."""
    if detail.endswith("…"):
        return f"{prefix}{detail}"
    return f"{prefix}{detail}."


def _extract_rich_ie_facts(
    text: str,
    bucket: Dict[FactCategory, List[str]],
    seen: Dict[FactCategory, set],
) -> None:
    """Extraction IE : exclusions, délais, documents exigés, sanctions, bénéficiaires."""
    if not text:
        return

    # Exclusions du bénéfice — « ne bénéficient pas », « sont exclus »
    for match in _EXCLUSION_CAPTURE_RE.finditer(text):
        detail = _clean_capture(match.group(1) or "")
        fact = (
            _fact_sentence("Exclusion du bénéfice de l'avantage : ", detail)
            if len(detail) >= 8
            else "Certaines catégories sont exclues du bénéfice de l'avantage."
        )
        _add_fact(bucket, seen, "exceptions", fact)

    for match in _EXCEPTION_MARKER_RE.finditer(text):
        detail = _clean_capture(match.group(1) or "")
        if len(detail) >= 4:
            _add_fact(bucket, seen, "exceptions", _fact_sentence("Exception prévue : ", detail))

    # Délais
    for pattern in _DEADLINE_PATTERNS:
        for match in pattern.finditer(text):
            detail = _clean_capture(match.group(1) or "", max_len=80)
            if len(detail) >= 3:
                _add_fact(bucket, seen, "deadlines", _fact_sentence("Délai : ", detail))

    # Documents / attestations exigés
    if _REQUIRED_DOCS_RE.search(text):
        _add_fact(
            bucket,
            seen,
            "required_documents",
            "Présentation de justificatifs ou d'attestations exigée.",
        )
    if _APUREMENT_RE.search(text):
        _add_fact(
            bucket,
            seen,
            "required_documents",
            "Apurement des attestations ponctuelles (justificatifs de l'opération à produire).",
        )

    # Sanctions — la sanction réelle du texte d'abord, le fait générique en secours
    sanction_specific = False
    for pattern in _SANCTION_DETAIL_PATTERNS:
        match = pattern.search(text)
        if match:
            detail = _clean_capture(match.group(1) or "", max_len=140)
            if len(detail) >= 5:
                _add_fact(bucket, seen, "sanctions", _fact_sentence("Sanction : ", detail))
                sanction_specific = True
    if not sanction_specific and _SANCTIONS_RE.search(text):
        _add_fact(
            bucket,
            seen,
            "sanctions",
            "Sanctions ou pénalités prévues par le texte.",
        )

    # Bénéficiaires — phrase complète jusqu'au verbe (« sont tenus », « doivent »…)
    match = _BENEFICIARIES_CAPTURE_RE.search(text)
    if match:
        raw = match.group(1) or match.group(2) or ""
        raw = _BENEFICIARY_VERB_STOP_RE.split(raw)[0]
        detail = _clean_capture(raw, max_len=170)
        if len(detail) >= 5:
            if re.search(r"pme|petites|moyennes", detail, re.I):
                detail = "petites et moyennes entreprises (PME)"
            _add_fact(bucket, seen, "beneficiaries", _fact_sentence("Bénéficiaires : ", detail))


def _extract_financial_support_facts(
    text: str,
    bucket: Dict[FactCategory, List[str]],
    seen: Dict[FactCategory, set],
) -> None:
    """Extraction dédiée aux mécanismes de soutien financier (PME)."""
    if not text:
        return
    s = re.sub(r"\s+", " ", text).strip()

    if re.search(r"prise\s+en\s+charge.{0,120}diff[ée]rence.{0,120}taux", s, re.I):
        points = re.search(r"limite\s+de\s+(\w+)\s+points?", s, re.I)
        detail = "Bonification des intérêts des crédits d'investissement des PME."
        if points:
            detail = (
                "Bonification des intérêts des crédits d'investissement des PME "
                f"(limite: {points.group(1)} points)."
            )
            _add_fact(bucket, seen, "limits", f"Plafond de bonification: {points.group(1)} points.")
        _add_fact(bucket, seen, "financial_aids", detail)
        _add_fact(
            bucket, seen, "conditions",
            "Crédit ou financement d'investissement octroyé par une banque ou un établissement financier.",
        )

    if re.search(r"ligne(s)?\s+de\s+financement", s, re.I):
        _add_fact(
            bucket,
            seen,
            "financial_aids",
            "Création de lignes de financement destinées aux petites et moyennes entreprises.",
        )
    if re.search(r"augmentation\s+du\s+capital.{0,120}(?:BFPME|banque de financement)", s, re.I):
        _add_fact(
            bucket,
            seen,
            "financial_aids",
            "Renforcement du capital de la BFPME pour soutenir le financement des PME.",
        )

    for amount in re.findall(r"(\d+)\s+millions?\s+de\s+dinars", s, re.I):
        _add_fact(bucket, seen, "limits", f"Montant mentionné: {amount} millions de dinars.")

    if re.search(r"au\s+profit\s+des\s+petites|petites?\s+et\s+moyennes?\s+entreprises", s, re.I):
        _add_fact(bucket, seen, "beneficiaries", "Bénéficiaires : petites et moyennes entreprises (PME).")


def _add_fact(bucket: Dict[FactCategory, List[str]], seen: Dict[FactCategory, set], category: FactCategory, fact: str, *, is_canonical: bool = False) -> bool:
    """Ajoute un fait au bucket. Retourne True si le fait a été ajouté."""
    from investment_engine.agents.fact_quality import is_exploitable_fact

    fact = fact.strip()
    if not fact or not is_exploitable_fact(fact, is_canonical=is_canonical):
        return False
    key = _normalize(fact)
    if key in seen[category]:
        return False
    if len(bucket[category]) >= MAX_FACTS_PER_CATEGORY:
        return False
    seen[category].add(key)
    bucket[category].append(fact)
    return True


def _facts_from_tags(article: Dict[str, Any], bucket: Dict[FactCategory, List[str]], seen: Dict[FactCategory, set]) -> None:
    """Les tags seuls ne produisent plus de libellés génériques — extraction depuis le texte."""
    return


@dataclass
class ExchangeSummary:
    """Résumé métier droit des changes — sans contamination investissement."""

    topic: str = ""
    sources: List[str] = field(default_factory=list)
    articles_count: int = 0
    collections: List[str] = field(default_factory=list)
    advantages: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    restrictions: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, List[str] | int | str]:
        return {
            "topic": self.topic,
            "sources": list(self.sources),
            "articles_count": self.articles_count,
            "collections": list(self.collections),
            "advantages": list(self.advantages),
            "conditions": list(self.conditions),
            "restrictions": list(self.restrictions),
            "procedures": list(self.procedures),
        }


_EXCHANGE_ADVANTAGE_TAGS = frozenset({
    "avantages", "avantage", "incitation", "incitations",
    "avantages_fiscaux", "avantages_financiers", "exoneration_avantage_fiscal",
})
_EXCHANGE_CONDITION_TAGS = frozenset({
    "conditions", "condition", "eligibilite", "obligations", "autorisation",
})
_EXCHANGE_RESTRICTION_TAGS = frozenset({
    "restriction", "restrictions", "limite", "plafond", "interdiction",
    "sanction", "sanctions",
})
_EXCHANGE_PROCEDURE_TAGS = frozenset({
    "procedure", "procedures", "declaration", "reglement", "documents",
})


def _normalize_tag(tag: str) -> str:
    return _normalize(str(tag).replace("_", " ").replace("-", " "))


def _article_text_bundle(article: Dict[str, Any]) -> str:
    theme = (article.get("theme") or "").strip()
    text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
    if theme and text:
        return f"{theme}. {text}"
    return theme or text


def _extract_useful_article_content(article: Dict[str, Any], *, question: str = "") -> str:
    """Extrait une phrase juridique exploitable — pas un titre de section."""
    from investment_engine.agents.fact_quality import is_exploitable_fact, is_section_header
    from investment_engine.exchange_rule_extraction import _split_sentences

    theme = (article.get("theme") or "").strip()
    text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()

    for sentence in _split_sentences(text):
        if is_exploitable_fact(sentence, domain="exchange", question=question):
            snippet = re.sub(r"\s+", " ", sentence).strip()
            if len(snippet) > 220:
                snippet = snippet[:217].rsplit(" ", 1)[0] + "…"
            return snippet

    if theme and not is_section_header(theme) and is_exploitable_fact(theme, domain="exchange", question=question):
        return re.sub(r"\s+", " ", theme).strip()[:220]

    return ""


def _add_exchange_summary_item(
    bucket: List[str],
    seen: set,
    item: str,
    *,
    max_items: int = MAX_FACTS_PER_CATEGORY,
) -> None:
    item = re.sub(r"\s+", " ", (item or "").strip())
    if not item or len(item) < 4:
        return
    key = _normalize(item)
    if key in seen or len(bucket) >= max_items:
        return
    seen.add(key)
    bucket.append(item)


def _classify_exchange_article_buckets(article: Dict[str, Any]) -> set:
    """Détermine les sections exchange_summary auxquelles l'article contribue."""
    from knowledge.legal_reasoner import _classify_legal_topics

    buckets: set = set()
    bundle = _article_text_bundle(article)

    for topic in _classify_legal_topics(bundle):
        if topic == "avantages":
            buckets.add("advantages")
        elif topic == "conditions":
            buckets.add("conditions")

    tags = article.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    for raw_tag in tags:
        tag = _normalize_tag(str(raw_tag))
        if any(t in tag for t in _EXCHANGE_ADVANTAGE_TAGS):
            buckets.add("advantages")
        if any(t in tag for t in _EXCHANGE_CONDITION_TAGS):
            buckets.add("conditions")
        if any(t in tag for t in _EXCHANGE_RESTRICTION_TAGS):
            buckets.add("restrictions")
        if any(t in tag for t in _EXCHANGE_PROCEDURE_TAGS):
            buckets.add("procedures")

    norm = _normalize(bundle)
    if re.search(r"\brestriction|\binterdiction|\bplafond|\blimite\b", norm):
        buckets.add("restrictions")
    if re.search(r"\bprocedure|\bdemande|\bdepot\b", norm):
        buckets.add("procedures")
    if re.search(r"\bavantage|\bincitation|\bbenefice|\bfranchise\b", norm):
        buckets.add("advantages")
    if re.search(r"\bcondition|\beligibil|\bsous\s+reserve\b", norm):
        buckets.add("conditions")

    return buckets


def _merge_facts_into_exchange_summary(
    summary_buckets: Dict[str, List[str]],
    seen: Dict[str, set],
    facts: LegalFacts,
) -> None:
    """Complète le résumé avec les faits déjà extraits (logique existante)."""
    mapping = {
        "advantages": facts.advantages + facts.tax_benefits,
        "conditions": facts.conditions,
        "restrictions": (
            facts.limits + facts.withdrawal_conditions
            + facts.withdrawal_effects + facts.exceptions
        ),
        "procedures": facts.procedures,
    }
    for bucket_name, items in mapping.items():
        for item in items:
            _add_exchange_summary_item(summary_buckets[bucket_name], seen[bucket_name], item)


def build_exchange_summary(
    articles: List[Dict[str, Any]],
    *,
    topic: str = "",
    question: str = "",
) -> ExchangeSummary:
    """Construit un résumé exchange ; inclut les lois de finances si seules sources TRE."""
    from investment_engine.domain_detection import is_exchange_article
    from investment_engine.exchange_rule_extraction import extract_import_equipment_rules
    from knowledge.exchange_query_builder import is_import_equipment_question

    exchange_articles = [a for a in articles if is_exchange_article(a)]
    if exchange_articles:
        summary_articles = exchange_articles
        facts = extract_legal_facts(exchange_articles, domain="exchange")
    else:
        summary_articles = articles
        facts = extract_legal_facts(articles)

    summary_buckets: Dict[str, List[str]] = {
        "advantages": [],
        "conditions": [],
        "restrictions": [],
        "procedures": [],
    }
    seen: Dict[str, set] = {key: set() for key in summary_buckets}
    sources: List[str] = []
    source_seen: set = set()
    collections: List[str] = []

    use_question_focus = bool(question) and is_import_equipment_question(question)
    import_rules: Dict[str, List[str]] = {}
    if use_question_focus:
        import_rules = extract_import_equipment_rules("", question, articles=summary_articles)

    for article in summary_articles:
        coll = str(article.get("collection") or article.get("_collection") or "")
        if coll and coll not in collections:
            collections.append(coll)

        label = compact_source_citation(article)
        if label:
            norm_label = _normalize(label)
            if norm_label not in source_seen:
                source_seen.add(norm_label)
                sources.append(label)

        if use_question_focus:
            continue

        content = _extract_useful_article_content(article, question=question)
        if not content:
            continue

        for bucket_name in _classify_exchange_article_buckets(article):
            _add_exchange_summary_item(
                summary_buckets[bucket_name],
                seen[bucket_name],
                content,
            )

    if use_question_focus:
        for item in import_rules.get("conditions") or []:
            _add_exchange_summary_item(summary_buckets["conditions"], seen["conditions"], item)
        for item in import_rules.get("procedures") or []:
            _add_exchange_summary_item(summary_buckets["procedures"], seen["procedures"], item)
        for item in import_rules.get("restrictions") or []:
            _add_exchange_summary_item(summary_buckets["restrictions"], seen["restrictions"], item)
    else:
        _merge_facts_into_exchange_summary(summary_buckets, seen, facts)

    for label in facts.sources:
        norm_label = _normalize(label)
        if norm_label not in source_seen:
            source_seen.add(norm_label)
            sources.append(label)

    return ExchangeSummary(
        topic=topic,
        sources=sources,
        articles_count=len(summary_articles),
        collections=collections,
        advantages=summary_buckets["advantages"],
        conditions=summary_buckets["conditions"],
        restrictions=summary_buckets["restrictions"],
        procedures=summary_buckets["procedures"],
    )


def extract_legal_facts(
    articles: List[Dict[str, Any]],
    *,
    domain: Optional[str] = None,
    snippet_extraction: bool = True,
) -> LegalFacts:
    """Analyse les articles fusionnés et extrait des faits structurés.

    Ne produit que des éléments présents dans le texte ou les métadonnées.
    """
    from investment_engine.domain_detection import is_exchange_article, is_investment_article

    if domain == "exchange":
        articles = [a for a in articles if is_exchange_article(a)]
    elif domain == "investment":
        articles = [a for a in articles if is_investment_article(a) or a.get("fiscal_year")]
    elif domain == "company":
        from investment_engine.domain_detection import is_company_article

        company_articles = [a for a in articles if is_company_article(a)]
        articles = company_articles if company_articles else articles
    elif domain == "finance":
        lf_articles = [
            a for a in articles
            if not is_exchange_article(a) and not is_investment_article(a)
        ]
        # Garder loi d'investissement si seules sources disponibles (ex. TVA + équipements)
        articles = lf_articles if lf_articles else [
            a for a in articles if not is_exchange_article(a)
        ]
    bucket: Dict[FactCategory, List[str]] = {cat: [] for cat in CATEGORIES}
    seen: Dict[FactCategory, set] = {cat: set() for cat in CATEGORIES}
    sources: List[str] = []
    combined_parts: List[str] = []
    # Provenance réelle : fait normalisé → source citation de l'article producteur
    fact_provenance: Dict[str, str] = {}

    for article in articles:
        label = compact_source_citation(article)
        if label and label not in sources:
            sources.append(label)

        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        theme = (article.get("theme") or "").strip()
        if theme:
            text = f"{theme}. {text}"
        if text:
            combined_parts.append(text)

        _facts_from_tags(article, bucket, seen)

        if not text:
            continue

        # Phrases canoniques
        for pattern, canonical, category in _CANONICAL_PATTERNS:
            if not pattern.search(text):
                continue
            if category in ("advantages", "financial_aids") and canonical in (
                "dispositif développement régional",
                "zone de développement régional",
                "prime développement régional",
            ):
                from knowledge.regional_development_retrieval import is_zdr_civil_servant_noise

                if is_zdr_civil_servant_noise(text):
                    continue
            if _add_fact(bucket, seen, category, canonical, is_canonical=True) and label:
                fact_provenance[_normalize(canonical)] = label

        _extract_withdrawal_facts(text, bucket, seen)
        _extract_rich_ie_facts(text, bucket, seen)
        _extract_financial_support_facts(text, bucket, seen)

        # Motifs génériques → phrase courte (désactivé pour finance/exchange : fragments non exploitables)
        if snippet_extraction and domain not in ("finance", "exchange"):
            for category, patterns in _CATEGORY_REGEX.items():
                if len(bucket[category]) >= MAX_FACTS_PER_CATEGORY:
                    continue
                for pat in patterns:
                    regex = re.compile(pat, re.IGNORECASE)
                    for match in regex.finditer(text):
                        sentence = _sentence_around(text, match.start())
                        if len(sentence) >= 12:
                            if _add_fact(bucket, seen, category, sentence) and label:
                                fact_provenance[_normalize(sentence)] = label
                        if len(bucket[category]) >= MAX_FACTS_PER_CATEGORY:
                            break

    combined = "\n".join(combined_parts)
    missing = _infer_missing_information(bucket, combined, domain=domain)
    for item in missing:
        _add_fact(bucket, seen, "missing_information", item)

    return LegalFacts(
        advantages=bucket["advantages"],
        conditions=bucket["conditions"],
        limits=bucket["limits"],
        procedures=bucket["procedures"],
        financial_aids=bucket["financial_aids"],
        tax_benefits=bucket["tax_benefits"],
        renewable_energy=bucket["renewable_energy"],
        withdrawal_conditions=bucket["withdrawal_conditions"],
        withdrawal_effects=bucket["withdrawal_effects"],
        exceptions=bucket["exceptions"],
        deadlines=bucket["deadlines"],
        required_documents=bucket["required_documents"],
        sanctions=bucket["sanctions"],
        beneficiaries=bucket["beneficiaries"],
        missing_information=bucket["missing_information"],
        sources=sources,
        fact_provenance=fact_provenance,
    )


def _infer_missing_information(
    bucket: Dict[FactCategory, List[str]],
    full_text: str,
    *,
    domain: Optional[str] = None,
) -> List[str]:
    """Déduit ce qui n'apparaît pas dans les textes récupérés."""
    missing: List[str] = []
    text_norm = _normalize(full_text)

    if domain == "exchange":
        if not full_text.strip():
            missing.append("textes juridiques changes applicables")
        return missing[:MAX_MISSING]

    has_aids = bool(
        bucket["financial_aids"] or bucket["advantages"] or bucket["tax_benefits"]
    )

    if has_aids and not re.search(r"\d+\s*(?:%|pour\s+cents?)", full_text, re.I):
        missing.append("taux de réduction ou d'exonération")

    if has_aids and not re.search(
        r"\d+\s*(?:millions?|mille|dinars?|\bDT\b)", full_text, re.I
    ):
        missing.append("montant exact des primes")

    if has_aids and "eligib" not in text_norm and "activit" not in text_norm:
        missing.append("activités éligibles détaillées")

    if not bucket["procedures"]:
        missing.append("procédure de dépôt auprès de l'ITI")

    if bucket["renewable_energy"] and "steg" not in text_norm and "raccord" not in text_norm:
        missing.append("conditions de raccordement réseau STEG")

    if not full_text.strip():
        missing.append("textes juridiques applicables au projet")

    # Dédupliquer
    out: List[str] = []
    seen: set = set()
    for m in missing:
        k = _normalize(m)
        if k not in seen:
            seen.add(k)
            out.append(m)
    return out[:MAX_MISSING]


def _geo_electric_label(brief: GeographicBrief) -> str:
    attrs = brief.attributes or {}
    if attrs.get("electric_grid"):
        return "disponible"
    for force in brief.forces:
        if "réseau" in force.lower() or "electri" in force.lower():
            return "disponible"
    return "non confirmé dans les données"


def _geo_sunshine(brief: GeographicBrief) -> Optional[str]:
    hours = brief.attributes.get("annual_sunshine_hours")
    if hours is not None:
        try:
            return f"{float(hours):.0f} h/an"
        except (TypeError, ValueError):
            pass
    for line in brief.climate:
        if "ensoleillement" in line.lower():
            return line.replace("Ensoleillement annuel : ", "").strip()
    return None


def build_compact_report(
    brief: GeographicBrief,
    facts: LegalFacts,
    extraction: Optional[InvestmentExtraction] = None,
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Rapport synthétique enrichi pour le LLM (via moteur d'analyse structuré)."""
    from investment_engine.investment_report import build_final_report, format_report_for_llm

    if extraction is None:
        extraction = InvestmentExtraction(
            question="",
            project_type=brief.project_type,
            project_label=brief.project_label,
            governorate=brief.governorate,
            is_complete=True,
        )

    structured = build_final_report(extraction, brief, articles or [], facts)
    return format_report_for_llm(structured)


def estimate_tokens(text: str) -> int:
    """Estimation grossière pour debug."""
    return max(1, len(text) // 4)
