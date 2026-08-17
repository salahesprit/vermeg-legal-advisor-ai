"""Synthèse finance pour questions projet (sans gouvernorat) — extraction depuis le texte des articles."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts
from investment_engine.exchange_rule_extraction import _clean_bullet, _split_sentences
from investment_engine.finance_synthesis import _dedupe, _is_vague_bullet, _render_section
from knowledge.multi_query_retrieval import is_tre_context
from knowledge.project_profile_loader import detect_project_type, get_project_profile, load_project_profiles

# Libellés issus des tags — trop vagues pour une réponse utilisateur
_VAGUE_TAG_LABELS = frozenset({
    "primes et aides",
    "dispositif de financement",
    "subvention mentionnee",
    "dispositif energie / environnement",
    "energies renouvelables visees",
    "technologies photovoltaiques mentionnees",
    "cadre investissement",
    "loi d'investissement applicable",
    "dispositif developpement regional",
    "avantage fiscal / exoneration",
    "dispositions sous conditions (nonobstant)",
})

_RENEWABLE_PROJECT_TYPES = frozenset({"photovoltaic", "wind"})
_RENEWABLE_ARTICLE_TAGS = frozenset({"environnement_energie", "energie_renouvelable"})
_PME_GENERIC_RE = re.compile(r"\bPME\b|petites et moyennes entreprises", re.I)
_TVA_ADVANTAGE_RE = re.compile(r"TVA|cr[ée]dit.{0,25}TVA", re.I)

# Mots-clés retrieval trop génériques pour inférer un secteur depuis la question seule.
_GENERIC_PROFILE_KEYWORDS = frozenset({
    "loi sur l'investissement",
    "loi investissement",
    "investissement touristique",
    "investissement",
    "incitation",
    "incitations",
    "prime",
    "primes",
    "aide",
    "aides",
    "subvention",
    "subventions",
    "exoneration",
    "exonération",
    "avantage fiscal",
    "zone de développement",
    "zone de developpement",
    "loi de finances",
})

_SECTOR_IN_QUESTION_RE = re.compile(
    r"tourist|hotel|h[ôo]tel|agricol|industriel|industrie|photovolta|solaire|textile|"
    r"ferme|usine|enr|[ée]olien|dessalement|pharmaceut|h[ôo]tellerie|hebergement|"
    r"h[eé]bergement",
    re.I,
)


def _is_general_investment_incentives_question(question: str) -> bool:
    """Question sur la loi investissement / incitations — sans secteur projet ciblé."""
    from knowledge.comparison_extraction import is_pure_legal_investment_question

    if detect_project_type(question):
        return False
    if _SECTOR_IN_QUESTION_RE.search(question or ""):
        return False
    return is_pure_legal_investment_question(question)


def _is_renewable_project_focus(question: str, project_type: Optional[str] = None) -> bool:
    focus = project_type or _detect_finance_project_type(question)
    if focus in _RENEWABLE_PROJECT_TYPES:
        return True
    q = _normalize(question)
    return bool(re.search(r"renouvelable|solaire|photovolta|[ée]olien|ferme\s+solaire", q))


def _article_renewable_tags(article: Optional[Dict[str, Any]]) -> set:
    if not article:
        return set()
    return set(article.get("tags") or []) & _RENEWABLE_ARTICLE_TAGS


def _advantage_matches_project_focus(
    reformulated: str,
    source_sentence: str,
    question: str,
    project_type: Optional[str] = None,
    article: Optional[Dict[str, Any]] = None,
) -> bool:
    """Écarte PME / TVA générique hors-sujet pour une question projet renouvelable."""
    if not _is_renewable_project_focus(question, project_type):
        return True

    if _PME_GENERIC_RE.search(reformulated or ""):
        return False

    if _TVA_ADVANTAGE_RE.search(reformulated or "") or _FISCAL_ADVANTAGE_RE.search(reformulated or ""):
        if _article_renewable_tags(article):
            return True
        if _RENEWABLE_RE.search(source_sentence or ""):
            return True
        return False

    return True


def _filter_advantage_buckets_for_project(
    buckets: Dict[str, Any],
    question: str,
    project_type: Optional[str] = None,
) -> None:
    """Retire les libellés PME génériques hors-sujet (filtrage TVA déjà fait à l'ajout)."""
    if not _is_renewable_project_focus(question, project_type):
        return
    for key in ("fiscal_advantages", "customs_advantages", "financial_advantages"):
        buckets[key] = [
            item
            for item in (buckets.get(key) or [])
            if not _PME_GENERIC_RE.search(item or "")
        ]


def build_rich_extraction_report(
    articles: List[Dict[str, Any]],
    question: str,
    *,
    project_type: Optional[str] = None,
    facts: Optional[LegalFacts] = None,
) -> Dict[str, Any]:
    """Couche d'extraction riche — visible dans le rapport --verbose."""
    project_type = project_type or _detect_finance_project_type(question)
    if is_investment_finance_question(question):
        content = extract_investment_finance_content(
            articles, question, project_type=project_type,
        )
        if not _has_any_advantage(content):
            general = extract_general_finance_content(articles, question)
            for key in ("fiscal_advantages", "customs_advantages", "financial_advantages"):
                for item in general.get(key) or []:
                    if item not in content[key]:
                        content[key].append(item)
    else:
        content = extract_general_finance_content(articles, question)
    if facts is not None:
        _enrich_content_from_facts(content, facts, question, project_type)
        # Favoriser les faits juridiques précis extraits (montants/plafonds/bonification)
        if facts.financial_aids:
            fin = list(content.get("financial_advantages") or [])
            fin.extend(str(x) for x in facts.financial_aids if x)
            content["financial_advantages"] = _dedupe_advantages(fin)
        if facts.limits:
            cond = list(content.get("conditions") or [])
            cond.extend(str(x) for x in facts.limits if x)
            seen_cond: set = set()
            dedup_cond: List[str] = []
            for c in cond:
                key = _normalize(c)
                if key and key not in seen_cond:
                    seen_cond.add(key)
                    dedup_cond.append(c)
            content["conditions"] = dedup_cond[:6]
        if facts.beneficiaries:
            ben = list(content.get("beneficiaries") or [])
            ben.extend(str(x) for x in facts.beneficiaries if x)
            seen_b: set = set()
            out_b: List[str] = []
            for b in ben:
                cleaned = re.sub(r"^\s*b[ée]n[ée]ficiaires?\s*:\s*", "", (b or "").strip(), flags=re.I)
                cleaned = cleaned.strip().rstrip(".")
                key = _normalize(cleaned)
                if key and key not in seen_b:
                    seen_b.add(key)
                    out_b.append(cleaned)
            content["beneficiaries"] = out_b[:4]
    if (
        _asks_financial_aids_question(question)
        and _is_renewable_project_focus(question, project_type)
        and not (content.get("financial_advantages") or [])
        and any(_article_renewable_tags(a) for a in (articles or []))
    ):
        content["financial_advantages"] = [
            "Les textes mentionnent des primes et aides pour les projets d'énergies renouvelables, sous conditions d'éligibilité."
        ]
    _filter_advantage_buckets_for_project(content, question, project_type)
    return {
        "fiscal_advantages": list(content.get("fiscal_advantages") or []),
        "financial_advantages": list(content.get("financial_advantages") or []),
        "customs_advantages": list(content.get("customs_advantages") or []),
        "conditions": list(content.get("conditions") or []),
        "withdrawal_conditions": list(content.get("withdrawal_conditions") or []),
        "withdrawal_effects": list(content.get("withdrawal_effects") or []),
        "exceptions": list(content.get("exceptions") or []),
        "deadlines": list(content.get("deadlines") or []),
        "required_documents": list(content.get("required_documents") or []),
        "sanctions": list(content.get("sanctions") or []),
        "beneficiaries": list(content.get("beneficiaries") or []),
    }


def _asks_fiscal_only_question(question: str) -> bool:
    q = _normalize(question)
    if not re.search(r"avantages?\s+fiscaux?|mesures?\s+fiscales?|\bfiscal(?:it[ée])?\b", q):
        return False
    if re.search(r"prime|aide|subvention|douane|cr[ée]dit\s+d['']imp[ôo]t", q):
        return False
    return True


def _asks_financial_aids_question(question: str) -> bool:
    q = _normalize(question)
    return bool(
        re.search(
            r"subvention|"
            r"\bprime(s)?\b|"
            r"aide(s)?\s+financ|"
            r"droit\s+a\s+(?:des\s+)?(?:prime|aide|subvention)|"
            r"ai[- ]?je\s+droit\s+a\s+(?:des\s+)?(?:prime|aide|subvention)",
            q,
        )
    )


def _renewable_subject_label(question: str, project_type: Optional[str]) -> str:
    q = _normalize(question)
    if re.search(r"renouvelable|solaire|photovolta|[ée]olien", q) or project_type in _RENEWABLE_PROJECT_TYPES:
        return "projets d'énergies renouvelables"
    profile = get_project_profile(project_type) if project_type else None
    label = (profile or {}).get("label", "")
    if label:
        return f"projets de type « {label.lower()} »"
    return "projets éligibles"


def _financial_aids_from_facts(
    facts: LegalFacts,
    question: str,
    project_type: Optional[str] = None,
) -> List[str]:
    """Fusionne financial_aids (tags) → financial_advantages (texte utilisateur)."""
    from investment_engine.finance_synthesis import _humanize_canonical

    out: List[str] = []
    seen: set = set()
    renewable = _is_renewable_project_focus(question, project_type)

    for raw in list(facts.financial_aids or []) + list(facts.advantages or []):
        key_raw = _normalize(raw)
        human = _humanize_canonical(raw)
        if not human and key_raw in ("primes et aides", "dispositif de financement") and renewable:
            human = (
                "Les textes prévoient des primes et aides pour les projets "
                "d'énergies renouvelables, sous conditions d'éligibilité."
            )
        if human:
            key = _normalize(human)
            if key not in seen:
                seen.add(key)
                out.append(human)

    if not out and renewable and (facts.renewable_energy or facts.financial_aids or facts.tax_benefits):
        if _asks_financial_aids_question(question) or re.search(
            r"prime|aide|subvention|incitation", _normalize(question)
        ):
            msg = (
                "Les textes mentionnent des primes et aides pour les projets "
                "d'énergies renouvelables, sous conditions d'éligibilité."
            )
            key = _normalize(msg)
            if key not in seen:
                out.append(msg)
    return out


def _enrich_content_from_facts(
    content: Dict[str, Any],
    facts: LegalFacts,
    question: str,
    project_type: Optional[str] = None,
) -> None:
    seen = {_normalize(x) for x in (content.get("financial_advantages") or [])}
    for item in _financial_aids_from_facts(facts, question, project_type):
        if _is_vague_label(item) and not _is_generic_financial_summary(item):
            continue
        key = _normalize(item)
        if key not in seen:
            seen.add(key)
            content.setdefault("financial_advantages", []).append(item)

    wd_seen = {_normalize(x) for x in (content.get("withdrawal_conditions") or [])}
    for item in facts.withdrawal_conditions or []:
        key = _normalize(item)
        if key and key not in wd_seen:
            wd_seen.add(key)
            content.setdefault("withdrawal_conditions", []).append(item)

    we_seen = {_normalize(x) for x in (content.get("withdrawal_effects") or [])}
    for item in facts.withdrawal_effects or []:
        key = _normalize(item)
        if key and key not in we_seen:
            we_seen.add(key)
            content.setdefault("withdrawal_effects", []).append(item)

    for field_name in (
        "exceptions", "deadlines", "required_documents", "sanctions", "beneficiaries",
    ):
        field_seen = {_normalize(x) for x in (content.get(field_name) or [])}
        for item in getattr(facts, field_name, None) or []:
            key = _normalize(item)
            if key and key not in field_seen:
                field_seen.add(key)
                content.setdefault(field_name, []).append(item)

    cond_seen = {_normalize(x) for x in (content.get("conditions") or [])}
    for item in facts.conditions or []:
        key = _normalize(item)
        if key and key not in cond_seen:
            cond_seen.add(key)
            content.setdefault("conditions", []).append(item)


def _is_generic_financial_summary(text: str) -> bool:
    return bool(
        re.search(
            r"mentionnent des primes et aides|prévoient des primes et aides",
            text or "",
            re.I,
        )
    )


def _as_fiscal_complement(bullet: str) -> str:
    if re.search(
        r"d[ée]lai de remboursement du cr[ée]dit de TVA|TVA à \d+ jours|"
        r"r[ée]duction du d[ée]lai de remboursement",
        bullet or "",
        re.I,
    ):
        return (
            "En complément, certaines entreprises réalisant un investissement direct "
            "peuvent bénéficier d'une réduction du délai de remboursement du crédit de TVA "
            "à 21 jours dans les cas prévus par la loi."
        )
    text = (bullet or "").strip()
    if not text:
        return ""
    if text.lower().startswith("en complément"):
        return text
    return f"En complément, {text[0].lower()}{text[1:]}"


def _build_subsidies_intro(
    question: str,
    project_type: Optional[str],
    *,
    has_financial_signal: bool,
) -> str:
    subject = _renewable_subject_label(question, project_type)
    if has_financial_signal or _asks_financial_aids_question(question):
        return f"Les textes mentionnent des primes et aides pour les {subject}."
    return _build_intro(question, project_type, False)


_AID_RE = re.compile(
    r"prime\s+de\s+(?:comp[ée]titivit[ée]|d[ée]veloppement\s+(?:r[ée]gional|durable))|"
    r"prime\s+d['']?investissement|"
    r"\bprime\b|\bsubvention\b|"
    r"aide\s+financi[èe]re|incitation|"
    r"exon[ée]r[ée]?s?|cr[ée]dit\s+bonifi[ée]|"
    r"financement|ligne(s)?\s+de\s+financement|"
    r"prise\s+en\s+charge\s+(?:des\s+)?(?:cotisations\s+)?CNSS|"
    r"prise\s+en\s+charge.{0,40}taux",
    re.I,
)

_RENEWABLE_RE = re.compile(
    r"[ée]nergies?\s+renouvelables?|renouvelable|photovolta|[ée]olien|"
    r"centrale\s+solaire|autoproduction\s+d['']?[ée]lectricit[ée]|"
    r"\bsolaire\b",
    re.I,
)

_CONDITION_RE = re.compile(
    r"[ée]ligib|conditions?\s+d[''][ée]|sous\s+r[ée]serve|"
    r"nonobstant|crit[èe]res?\s+(?:fix[ée]s|pr[ée]vus)",
    re.I,
)

_PROCEDURE_RE = re.compile(
    r"\bITI\b|instance\s+tunisienne\s+de\s+l['']investissement|"
    r"agr[ée]ment|d[ée]claration\s+d['']investissement|"
    r"d[ée]p[oô]t\s+(?:du\s+)?dossier|autorisation\s+administrative|"
    r"modalit[ée]s.{0,30}d[ée]cret",
    re.I,
)

_LIMIT_RE = re.compile(
    r"plafond|cumul\s+des\s+primes|tiers\s+du\s+co[uû]t|"
    r"exclu(?:s|)|interdit|limit[ée]|annulation\s+des\s+avantages",
    re.I,
)

_IRRELEVANT_RE = re.compile(
    r"(?:"
    r"fonctionnaires?|agents?\s+publics|retraites?|pensions?|"
    r"ouvriers?|transport\s+d['']?ouvriers|services?\s+de\s+transport\s+pris\s+en\s+charge|"
    r"budget\s+de\s+l['']?[ée]tat|collectivit[ée]s?\s+locales|"
    r"enseignement\s+sup[ée]rieur|universit[ée]|"
    r"disposition\s+abrog[ée]e|"
    r"march[ée]s?\s+publics(?!.{0,40}investissement)|"
    r"\best\s+modifi[ée]|sont\s+modifi[ée]|"
    r"tarif\s+des\s+droits\s+de\s+douane|paragraphe\s+\d|"
    r"titre\s+II\s+des\s+dispositions|"
    r"^que\s+celles?\s+|^que\s+ceux?\s+|"
    r"secteur\s+financier.{0,40}[ée]nergies?\s+renouvelables|"
    r"attestation\s+d[ée]livr[ée]e\s+par\s+la\s+bourse|"
    r"paiement\s+de\s+l['']?imp[ôo]t|"
    r"article\s+\d+\s+du\s+code"
    r")",
    re.I,
)

_FRAGMENT_RE = re.compile(
    r"(?:"
    r";\s*$|"
    r",\s*des\s*\.\s*$|"
    r"\bdans\s+le\s+domaine\s+de\s+l['']?[ée]fficacit[ée]\s+[ée]nerg[ée]tique\s+et\s+des\s+[ée]nergies\s+renouvelables\s*;?\s*$|"
    r"^\s*que\s+"
    r")",
    re.I,
)

_ADVANTAGE_HINTS: List[Tuple[re.Pattern, str, str]] = [
    (
        re.compile(
            r"exon[ée]ration.{0,60}(?:douane|droits).{0,60}(?:renouvelable|[ée]quipement)",
            re.I,
        ),
        "Exonération des droits de douane sur certains équipements liés aux énergies renouvelables, sous conditions.",
        "customs",
    ),
    (
        re.compile(r"prime\s+de\s+comp[ée]titivit[ée]", re.I),
        "Prime de compétitivité pour les projets d'investissement éligibles.",
        "financial",
    ),
    (
        re.compile(r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional", re.I),
        "Prime de développement régional pour les projets implantés dans les zones concernées.",
        "financial",
    ),
    (
        re.compile(r"prime\s+de\s+d[ée]veloppement\s+durable", re.I),
        "Prime de développement durable pour les projets respectant les critères environnementaux.",
        "financial",
    ),
    (
        re.compile(
            r"prime.{0,50}(?:augmentation|valeur\s+ajout[ée])|"
            r"valeur\s+ajout[ée].{0,40}comp[ée]titivit[ée]",
            re.I,
        ),
        "Prime d'augmentation de la valeur ajoutée et de la compétitivité.",
        "financial",
    ),
    (
        re.compile(r"prime\s+d['']?investissement", re.I),
        "Prime d'investissement pour les projets éligibles.",
        "financial",
    ),
    (
        re.compile(r"petites et moyennes entreprises|\bPME\b|BFPME", re.I),
        "Dispositifs de financement et d'appui aux petites et moyennes entreprises.",
        "financial",
    ),
    (
        re.compile(r"\bstartup\b|jeune\s+entreprise|entreprises?\s+innovantes?", re.I),
        "Incitations et dispositifs de financement pour les startups et entreprises innovantes.",
        "financial",
    ),
    (
        # Exiger un vrai contexte projet/hôtel — pas « allocation touristique »
        re.compile(
            r"(?:projet|activit[ée]|secteur|investissement)\s+touristique|"
            r"h[ôo]tels?|h[ée]bergement\s+touristique|"
            r"industrie\s+h[ôo]teli[èe]re",
            re.I,
        ),
        "Incitations financières et fiscales pour les projets touristiques éligibles.",
        "financial",
    ),
    (
        re.compile(r"usine\s+pharmaceutique|industrie\s+pharmaceutique|secteur\s+pharmaceutique", re.I),
        "Aides et incitations pour les projets industriels, dont le secteur pharmaceutique.",
        "financial",
    ),
    (
        re.compile(r"exon[ée]ration.{0,40}TVA|suspension.{0,40}TVA|taux.{0,30}TVA|taxe\s+sur\s+la\s+valeur", re.I),
        "Suspension ou exonération de TVA et taux préférentiels applicables selon les opérations et intrants éligibles.",
        "fiscal",
    ),
    (
        re.compile(r"franchise\s+douani[èe]re|exon[ée]ration.{0,40}douane", re.I),
        "Franchise ou exonération de droits de douane sur certains équipements importés.",
        "customs",
    ),
    (
        re.compile(r"cr[ée]dit\s+bonifi[ée]", re.I),
        "Accès au crédit bonifié pour les projets éligibles.",
        "financial",
    ),
    (
        re.compile(r"subvention|aide\s+financi[èe]re", re.I),
        "Des subventions ou aides financières peuvent être accordées sous conditions.",
        "financial",
    ),
    (
        re.compile(
            r"d[ée]lai.{0,40}r[ée]duit.{0,60}(?:TVA|taxe\s+sur\s+la\s+valeur\s+ajout[ée]|cr[ée]dit.{0,20}TVA)",
            re.I,
        ),
        "Réduction du délai de remboursement du crédit de TVA à 21 jours dans les cas prévus par la loi.",
        "fiscal",
    ),
]

# Conditions génériques — sans citation d'administration absente des textes
_DEFAULT_CONDITIONS_GENERIC = [
    "Le projet doit être éligible au sens des textes applicables.",
    "Respecter les critères fixés par la loi de finances.",
]

_FISCAL_ADVANTAGE_RE = re.compile(
    r"TVA|taxe\s+sur\s+la\s+valeur\s+ajout[ée]|cr[ée]dit.{0,20}TVA|"
    r"abattement|exon[ée]ration(?:\s+fiscale)?|franchise\s+fiscale|imp[ôo]t|"
    r"d[ée]duction\s+des?\s+b[ée]n[ée]fices|assiette|incitation\s+fiscale",
    re.I,
)
_CUSTOMS_ADVANTAGE_RE = re.compile(
    r"douane|droits\s+de\s+douane|franchise\s+douani[èe]re|importation",
    re.I,
)
_FINANCIAL_ADVANTAGE_RE = re.compile(
    r"prime|subvention|aide\s+financi[èe]re|cr[ée]dit\s+bonifi[ée]|"
    r"incitation\s+financi[èe]re|prise\s+en\s+charge\s+CNSS|"
    r"financement|ligne(s)?\s+de\s+financement|cr[ée]dits?\s+(?:d['']?investissement|à\s+moyen)|"
    r"exon[ée]r[ée]?s?\s+(?:du|des)|"
    r"prise\s+en\s+charge.{0,40}taux",
    re.I,
)

_LEGAL_COPY_RE = re.compile(
    r"(?:"
    r"^d[ée]lai\s+est\s+|^est\s+modifi[ée]|^sont\s+(?:modifi[ée]|exon[ée]r)|"
    r"^les\s+dispositions|^il\s+est\s+pr[ée]vu|^nonobstant"
    r")",
    re.I,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


def _detect_finance_project_type(question: str) -> Optional[str]:
    """Type de projet explicite dans la question — pas d'inférence depuis des mots-clés génériques."""
    project_type = detect_project_type(question)
    if project_type:
        return project_type

    if _is_general_investment_incentives_question(question):
        return None

    normalized = _normalize(question)
    best_type: Optional[str] = None
    best_score = 0

    for ptype, profile in load_project_profiles().items():
        score = 0
        for keyword in (profile.get("keywords") or []) + (profile.get("retrieval_keywords") or []):
            kw = _normalize(str(keyword))
            if not kw or kw in _GENERIC_PROFILE_KEYWORDS:
                continue
            if re.search(rf"\b{re.escape(kw)}\b", normalized):
                score += 2 if len(kw) > 5 else 1
            elif kw in normalized:
                score += 1
        if score > best_score:
            best_score = score
            best_type = ptype

    if best_score > 0:
        return best_type

    if re.search(r"[ée]nergie\s+renouvelable|\brenouvelable\b", normalized):
        return "photovoltaic"
    return None


def is_investment_finance_question(question: str) -> bool:
    """Question finance liée à un type de projet identifié explicitement dans la question."""
    if is_tre_context(question):
        return False
    if _is_general_investment_incentives_question(question):
        return False
    project_type = detect_project_type(question)
    if not project_type or get_project_profile(project_type) is None:
        return False
    if re.search(
        r"prime|aide|subvention|investissement|avantage|incitation|"
        r"[ée]nergie\s+renouvelable|renouvelable|projet",
        question or "",
        re.I,
    ):
        return True
    return False


def _combined_text(articles: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for article in articles:
        theme = (article.get("theme") or "").strip()
        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if theme and text:
            parts.append(f"{theme}. {text}")
        elif text:
            parts.append(text)
    return "\n".join(parts)


def _profile_keywords(project_type: Optional[str]) -> List[str]:
    if not project_type:
        return []
    profile = get_project_profile(project_type) or {}
    kws: List[str] = []
    for key in ("keywords", "retrieval_keywords", "legal_keywords"):
        for kw in profile.get(key) or []:
            n = _normalize(str(kw))
            if n and n not in kws:
                kws.append(n)
    return kws


def _is_vague_label(text: str) -> bool:
    from investment_engine.agents.fact_quality import is_generic_tag

    t = (text or "").strip()
    if not t or len(t) < 15:
        return True
    return is_generic_tag(t) or _is_vague_bullet(t)


def _is_usable_investment_bullet(text: str) -> bool:
    t = (text or "").strip()
    if _is_vague_label(t) or len(t) < 25:
        return False
    if _IRRELEVANT_RE.search(t) or _FRAGMENT_RE.search(t):
        return False
    if t.count("(") != t.count(")"):
        return False
    if re.search(r"paragraphe|titre\s+II|tarif\s+des\s+droits", t, re.I):
        return False
    if re.search(r"^dans\s+le\s+domaine\s+de\b", t, re.I) and re.search(r";\.?\s*$", t):
        return False
    words = t.split()
    if len(words) < 6:
        return False
    return True


def _apply_advantage_hints(
    combined: str,
    *,
    question: str = "",
    project_type: Optional[str] = None,
) -> Dict[str, List[str]]:
    buckets: Dict[str, List[str]] = {"fiscal": [], "customs": [], "financial": []}
    seen: set = set()
    for pattern, label, category in _ADVANTAGE_HINTS:
        if not pattern.search(combined):
            continue
        if not _advantage_matches_project_focus(label, combined, question, project_type):
            continue
        key = _normalize(label)
        if key not in seen:
            seen.add(key)
            buckets[category].append(label)
    return buckets


def _extract_tva_delay_days(sentence: str) -> str:
    if re.search(r"vingt\s+et\s+un|21\s+jours", sentence, re.I):
        return "21"
    m = re.search(r"(\d+)\s+jours", sentence, re.I)
    return m.group(1) if m else "21"


def _extract_million_amounts(sentence: str) -> List[str]:
    values = re.findall(r"(\d+)\s+millions?\s+de\s+dinars", sentence or "", re.I)
    out: List[str] = []
    seen: set = set()
    for raw in values:
        val = raw.strip()
        if val and val not in seen:
            seen.add(val)
            out.append(val)
    return out


def _reformulate_pme_financial_support(sentence: str) -> Optional[str]:
    """Fiches métiers ciblées PME (bonification, lignes, capital, montants)."""
    s = re.sub(r"\s+", " ", (sentence or "").strip())
    if not re.search(r"petites et moyennes entreprises|\bPME\b|BFPME", s, re.I):
        return None

    if re.search(r"prise\s+en\s+charge.{0,80}diff[ée]rence.{0,80}taux", s, re.I):
        m_points = re.search(r"limite\s+de\s+(\w+)\s+points?", s, re.I)
        if m_points:
            return (
                "Bonification des intérêts : l'État prend en charge la différence "
                f"de taux dans la limite de {m_points.group(1)} points pour les crédits "
                "d'investissement des PME."
            )
        return (
            "Bonification des intérêts : l'État prend en charge une partie de l'écart "
            "entre le taux du crédit d'investissement et le taux du marché monétaire pour les PME."
        )

    if re.search(r"ligne(s)?\s+de\s+financement", s, re.I):
        amounts = _extract_million_amounts(s)
        if amounts:
            joined = " + ".join(f"{a} millions" for a in amounts[:2])
            return (
                "Création de lignes de financement pour les PME "
                f"(dotations mentionnées : {joined} de dinars)."
            )
        return "Création de lignes de financement destinées aux petites et moyennes entreprises."

    if re.search(r"augmentation\s+du\s+capital.{0,80}\bBFPME\b|banque\s+de\s+financement", s, re.I):
        amounts = _extract_million_amounts(s)
        if amounts:
            return (
                "Renforcement du capital de la BFPME "
                f"(montant mentionné : {amounts[0]} millions de dinars)."
            )
        return "Renforcement du capital de la BFPME pour soutenir le financement des PME."

    if re.search(r"cr[ée]dits?.{0,60}au\s+profit\s+des\s+petites", s, re.I):
        return (
            "Octroi de crédits d'investissement au profit des petites et moyennes "
            "entreprises, selon les modalités prévues par les textes."
        )

    return None


def _reformulate_advantage(sentence: str) -> Optional[str]:
    """Reformule une phrase juridique brute en formulation lisible pour l'utilisateur."""
    s = re.sub(r"\s+", " ", (sentence or "").strip())

    if re.search(r"d[ée]duction\s+des?\s+b[ée]n[ée]fices|assiette\s+de\s+l['’]imp[ôo]t|imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s", s, re.I):
        if re.search(r"int[ée]r[êe]t\s+national", s, re.I):
            return "Déduction des bénéfices de l'assiette de l'impôt sur les sociétés (IS) pour les projets d'intérêt national."
        return "Déduction des bénéfices de l'assiette de l'impôt sur les sociétés (IS) pour les projets d'investissement éligibles."

    if re.search(
        r"d[ée]lai.{0,40}r[ée]duit.{0,80}(?:TVA|taxe\s+sur\s+la\s+valeur\s+ajout[ée]|cr[ée]dit.{0,25}TVA)",
        s,
        re.I,
    ):
        days = _extract_tva_delay_days(s)
        return (
            f"Les investisseurs peuvent bénéficier d'une réduction du délai de remboursement "
            f"du crédit de TVA à {days} jours dans les cas prévus par la loi."
        )

    if re.search(r"exon[ée]ration.{0,50}droits?\s+de\s+douane", s, re.I):
        if re.search(r"[ée]quipement|renouvelable|occasion", s, re.I):
            return (
                "Exonération des droits de douane sur certains équipements liés aux "
                "énergies renouvelables, sous conditions."
            )
        return "Exonération des droits de douane sur certains équipements importés, sous conditions."

    if re.search(r"prime\s+de\s+comp[ée]titivit[ée]", s, re.I):
        return "Prime de compétitivité pour les projets d'investissement éligibles."

    if re.search(r"prime\s+de\s+d[ée]veloppement\s+r[ée]gional", s, re.I):
        return "Prime de développement régional pour les projets implantés dans les zones concernées."

    if re.search(r"prime\s+de\s+d[ée]veloppement\s+durable", s, re.I):
        return "Prime de développement durable pour les projets respectant les critères environnementaux."

    if re.search(
        r"prime.{0,50}(?:augmentation|valeur\s+ajout[ée])|valeur\s+ajout[ée].{0,40}comp[ée]titivit[ée]",
        s,
        re.I,
    ):
        return "Prime d'augmentation de la valeur ajoutée et de la compétitivité."

    if re.search(r"prime\s+d['']?investissement", s, re.I):
        return "Prime d'investissement pour les projets éligibles."

    pme_support = _reformulate_pme_financial_support(s)
    if pme_support:
        return pme_support

    if re.search(r"petites et moyennes entreprises|\bPME\b", s, re.I):
        if re.search(r"prise\s+en\s+charge.{0,50}taux", s, re.I):
            return (
                "Prise en charge par l'État de l'écart entre le taux du crédit "
                "d'investissement et le taux moyen du marché monétaire pour les PME."
            )
        if re.search(r"exon[ée]r[ée]?s?.{0,50}int[ée]r[êe]ts", s, re.I):
            return (
                "Exonération du paiement des intérêts constatés pour certaines "
                "participations des PME, sous conditions."
            )
        if re.search(r"ligne(s)?\s+de\s+financement|cr[ée]dits?\s+(?:à\s+moyen|d['']investissement)", s, re.I):
            return (
                "Création de lignes de financement et octroi de crédits d'investissement "
                "au profit des petites et moyennes entreprises."
            )
        m_amount = re.search(r"(\d+)\s+millions?\s+de\s+dinars", s, re.I)
        if m_amount:
            return (
                f"Dotation de {m_amount.group(1)} millions de dinars pour le financement "
                "des petites et moyennes entreprises."
            )
        bullet = _clean_bullet(s)
        if _is_usable_investment_bullet(bullet):
            return bullet
        return "Dispositifs de financement et d'appui aux petites et moyennes entreprises."

    if re.search(r"\bstartup\b|jeune\s+entreprise", s, re.I):
        return "Incitations et dispositifs de financement pour les startups."

    if re.search(r"subvention|aide\s+financi[èe]re", s, re.I):
        return "Des subventions ou aides financières peuvent être accordées sous conditions."

    # TRE / franchise / exonération : conserver les termes du texte, ne pas
    # les remplacer par une catégorie générique (« allègement », « régime »…).
    if re.search(
        r"franchise\s+totale|exon[ée]ration\s+totale|"
        r"tunisiens?\s+r[ée]sidents?\s+[àa]\s+l['']?[ée]tranger|"
        r"avantages?\s+fiscaux?\s+au\s+profit",
        s,
        re.I,
    ):
        bullet = _clean_bullet(s)
        if _is_usable_investment_bullet(bullet):
            return bullet
        condensed = re.sub(r"\s+", " ", s).strip()
        return condensed

    if re.search(r"exon[ée]ration|suspension.{0,30}TVA|taux\s+de\s+la\s+taxe\s+sur\s+la\s+valeur|taux\s+de\s+7\s*%|taux\s+de\s+19\s*%", s, re.I):
        bullet = _clean_bullet(s)
        if _is_usable_investment_bullet(bullet):
            return bullet
        condensed = re.sub(r"\s+", " ", s).strip()
        if len(condensed) >= 20 and not _is_vague_label(condensed):
            return condensed[:130]
        return "Suspension ou exonération de la taxe sur la valeur ajoutée (TVA) selon les opérations éligibles."

    if _LEGAL_COPY_RE.search(s):
        return None

    if len(s) > 140 or re.search(r"provenant|nonobstant|paragraphe", s, re.I):
        return None

    bullet = _clean_bullet(s)
    if _is_usable_investment_bullet(bullet):
        return bullet
    return None


def _advantage_category(text: str) -> str:
    if _CUSTOMS_ADVANTAGE_RE.search(text) and not _FISCAL_ADVANTAGE_RE.search(text):
        return "customs"
    if _FISCAL_ADVANTAGE_RE.search(text):
        return "fiscal"
    if _FINANCIAL_ADVANTAGE_RE.search(text):
        return "financial"
    if _CUSTOMS_ADVANTAGE_RE.search(text):
        return "customs"
    return "financial"


def _reformulate_condition(sentence: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", (sentence or "").strip())
    if re.search(r"modifi[ée]|paragraphe|tarif\s+des\s+droits", s, re.I):
        return None
    if re.search(r"[ée]ligib", s, re.I):
        return "Le projet doit remplir les conditions d'éligibilité prévues par la loi."
    if re.search(r"modalit[ée]s.{0,30}d[ée]cret", s, re.I):
        return "Les modalités d'application sont fixées par décret."
    if _LEGAL_COPY_RE.search(s) or len(s) > 130:
        return None
    bullet = _clean_bullet(s)
    return bullet if len(bullet) >= 20 else None


def _sentence_matches_question(
    sentence: str,
    question: str,
    profile_keywords: List[str],
) -> bool:
    if len(sentence.strip()) < 20:
        return False
    if _IRRELEVANT_RE.search(sentence):
        return False
    s_norm = _normalize(sentence)
    q_norm = _normalize(question)

    has_aid = bool(_AID_RE.search(sentence))
    has_renewable = bool(_RENEWABLE_RE.search(sentence))
    has_fiscal = bool(_FISCAL_ADVANTAGE_RE.search(sentence))
    has_project_kw = any(kw in s_norm for kw in profile_keywords if len(kw) >= 4)
    has_invest = bool(re.search(r"investissement|projet", sentence, re.I))

    q_wants_renewable = bool(
        re.search(r"renouvelable|[ée]nergie\s+renouvelable|solaire|photovolta|[ée]olien", q_norm)
    )
    q_wants_primes = bool(re.search(r"prime|aide|subvention|incitation", q_norm))

    if q_wants_primes and not has_aid and not has_renewable:
        return False
    if q_wants_renewable and not (has_renewable or has_project_kw or (has_aid and has_invest)):
        return False
    if not (has_aid or has_renewable or has_fiscal or (has_invest and has_project_kw)):
        return False
    return True


def _classify_sentence(sentence: str) -> Optional[str]:
    if (
        _AID_RE.search(sentence)
        or _FISCAL_ADVANTAGE_RE.search(sentence)
        or re.search(r"b[ée]n[ée]ficient\s+des?\s+incitations|b[ée]n[ée]ficient\s+d['’]un\s+(?:avantage|privil[èe]ge)", sentence, re.I)
    ):
        return "advantages"
    if re.search(
        r"ligne(s)?\s+de\s+financement|"
        r"prise\s+en\s+charge.{0,80}(?:diff[ée]rence|taux)|"
        r"augmentation\s+du\s+capital.{0,80}(?:BFPME|banque de financement)|"
        r"cr[ée]dits?.{0,80}petites?\s+et\s+moyennes?",
        sentence,
        re.I,
    ):
        return "advantages"
    if _LIMIT_RE.search(sentence):
        return "restrictions"
    if _PROCEDURE_RE.search(sentence):
        return "procedures"
    if _CONDITION_RE.search(sentence):
        if re.search(r"modifi[ée]|paragraphe|tarif\s+des\s+droits", sentence, re.I):
            return None
        return "conditions"
    if _RENEWABLE_RE.search(sentence):
        return "advantages"
    return None


def extract_investment_finance_content(
    articles: List[Dict[str, Any]],
    question: str,
    *,
    project_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Extrait avantages / conditions / procédures depuis le texte des articles."""
    project_type = project_type or _detect_finance_project_type(question)
    profile_keywords = _profile_keywords(project_type)
    buckets: Dict[str, Any] = {
        "fiscal_advantages": [],
        "customs_advantages": [],
        "financial_advantages": [],
        "conditions": [],
        "procedures": [],
        "restrictions": [],
        "combined_text": "",
    }
    seen: set = set()

    def _add_advantage(text: str, article: Optional[Dict[str, Any]] = None) -> None:
        reformulated = _reformulate_advantage(text)
        if not reformulated:
            return
        if not _advantage_matches_project_focus(
            reformulated, text, question, project_type, article,
        ):
            return
        key = _normalize(reformulated)
        if key in seen:
            return
        seen.add(key)
        cat = _advantage_category(reformulated)
        buckets[f"{cat}_advantages"].append(reformulated)

    def _add_condition(text: str) -> None:
        reformulated = _reformulate_condition(text)
        if not reformulated:
            return
        key = _normalize(reformulated)
        if key in seen:
            return
        seen.add(key)
        buckets["conditions"].append(reformulated)

    for article in articles:
        theme = (article.get("theme") or "").strip()
        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if theme and text:
            text = f"{theme}. {text}"
        for sentence in _split_sentences(text):
            if not _sentence_matches_question(sentence, question, profile_keywords):
                continue
            category = _classify_sentence(sentence)
            if category == "advantages":
                _add_advantage(sentence, article)
            elif category == "conditions":
                _add_condition(sentence)
            elif category == "procedures":
                proc = _reformulate_condition(sentence) or _clean_bullet(sentence)
                if proc and _normalize(proc) not in seen:
                    seen.add(_normalize(proc))
                    buckets["procedures"].append(proc)
            elif category == "restrictions":
                restr = _reformulate_advantage(sentence) or _clean_bullet(sentence)
                if restr and _normalize(restr) not in seen:
                    seen.add(_normalize(restr))
                    buckets["restrictions"].append(restr)

    combined = _combined_text(articles)
    buckets["combined_text"] = combined

    hint_buckets = _apply_advantage_hints(
        combined, question=question, project_type=project_type,
    )
    for cat in ("fiscal", "customs", "financial"):
        key_name = f"{cat}_advantages"
        for hint in hint_buckets[cat]:
            nkey = _normalize(hint)
            if nkey not in seen:
                seen.add(nkey)
                buckets[key_name].append(hint)

    for key_name in ("fiscal_advantages", "customs_advantages", "financial_advantages"):
        buckets[key_name] = _dedupe_advantages(buckets[key_name])[:3]

    for key in ("conditions", "procedures", "restrictions"):
        buckets[key] = _dedupe(buckets[key])[:4]

    _filter_advantage_buckets_for_project(buckets, question, project_type)
    return buckets


def _dedupe_advantages(advantages: List[str]) -> List[str]:
    """Évite deux formulations quasi identiques sur le même mécanisme."""
    kept: List[str] = []
    seen_clusters: set = set()
    for adv in advantages:
        if re.search(r"exon[ée]ration.{0,40}douane", adv, re.I):
            cluster = "exoneration_douane"
        elif re.search(r"TVA|cr[ée]dit.{0,15}TVA", adv, re.I):
            cluster = "tva"
        elif re.search(r"prime", adv, re.I):
            cluster = "prime"
        elif re.search(r"subvention|aide\s+financi", adv, re.I):
            cluster = "subvention"
        else:
            cluster = _normalize(adv)[:40]
        if cluster in seen_clusters:
            continue
        seen_clusters.add(cluster)
        kept.append(adv)
    return kept


def _has_any_advantage(content: Dict[str, Any]) -> bool:
    return bool(
        content.get("fiscal_advantages")
        or content.get("customs_advantages")
        or content.get("financial_advantages")
    )


def _fill_conditions(extracted: List[str], combined_text: str) -> List[str]:
    """Retourne uniquement les conditions extraites des textes — pas de complétion générique."""
    return list(extracted)[:4]


def _build_intro(question: str, project_type: Optional[str], has_advantages: bool) -> str:
    q_norm = _normalize(question)
    profile = get_project_profile(project_type) if project_type else None
    label = (profile or {}).get("label", "")

    if re.search(r"renouvelable|[ée]nergie\s+renouvelable", q_norm):
        subject = "projets d'énergies renouvelables"
    elif label:
        subject = f"projets de type « {label.lower()} »"
    else:
        subject = "certains projets d'investissement"

    if has_advantages and re.search(r"puis[- ]?je|peut[- ]?on|b[ée]n[ée]ficier", q_norm):
        return (
            f"Oui, des dispositifs de primes et d'aides existent pour les {subject}, "
            "sous réserve des conditions prévues par les textes applicables."
        )
    if has_advantages:
        return (
            f"Les textes consultés prévoient des primes, aides ou incitations pour {subject}, "
            "sous conditions."
        )
    return (
        "Les textes consultés mentionnent des dispositifs d'investissement, "
        "sans détailler suffisamment les avantages dans les extraits transmis."
    )


def build_investment_finance_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
    *,
    project_type: Optional[str] = None,
) -> str:
    """Réponse structurée pour questions projet × lois de finances (hors TRE / échange)."""
    articles = articles or []
    project_type = project_type or _detect_finance_project_type(question)
    content = extract_investment_finance_content(
        articles, question, project_type=project_type,
    )

    if not _has_any_advantage(content):
        general = extract_general_finance_content(articles, question)
        for key in ("fiscal_advantages", "customs_advantages", "financial_advantages"):
            for item in general.get(key) or []:
                if item in content[key]:
                    continue
                if _is_renewable_project_focus(question, project_type) and _PME_GENERIC_RE.search(item or ""):
                    continue
                content[key].append(item)
        if general.get("conditions"):
            content["conditions"] = general["conditions"]

    _filter_advantage_buckets_for_project(content, question, project_type)
    _enrich_content_from_facts(content, facts, question, project_type)
    combined = content.get("combined_text") or _combined_text(articles)
    has_advantages = _has_any_advantage(content)
    has_financial = bool(content.get("financial_advantages"))
    has_fiscal = bool(content.get("fiscal_advantages"))
    asks_aids = _asks_financial_aids_question(question)
    asks_fiscal_only = _asks_fiscal_only_question(question)
    conditions = (
        _fill_conditions(content["conditions"], combined)
        if has_advantages
        else content["conditions"]
    )
    procedures = content["procedures"]
    restrictions = content["restrictions"]

    if asks_aids:
        intro = _build_subsidies_intro(
            question,
            project_type,
            has_financial_signal=has_financial or bool(facts.financial_aids or facts.renewable_energy),
        )
    else:
        intro = _build_intro(question, project_type, has_advantages)

    if has_advantages and facts.missing_information:
        intro += (
            " En revanche, les extraits consultés ne permettent pas de préciser "
            "les montants, taux ou modalités d'attribution."
        )

    if not has_advantages and not conditions and not (facts.sources or articles):
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
            "Aucune disposition pertinente n'a été retrouvée dans les lois de finances indexées."
        )

    parts = ["### Réponse", "", intro, ""]

    if asks_aids:
        specific_financial = [
            f for f in (content.get("financial_advantages") or [])
            if not _is_generic_financial_summary(f)
        ]
        if specific_financial:
            fin_block = _render_section("Primes et aides", specific_financial)
            if fin_block:
                parts.extend([fin_block, ""])
        if has_fiscal:
            for bullet in content.get("fiscal_advantages") or []:
                complement = _as_fiscal_complement(bullet)
                if complement:
                    parts.extend([complement, ""])
    elif asks_fiscal_only:
        fiscal_block = _render_section("Avantages fiscaux", content.get("fiscal_advantages") or [])
        if fiscal_block:
            parts.extend([fiscal_block, ""])
        else:
            # Question fiscale mais corpus orienté financement PME: expliciter le décalage.
            financial_items = _dedupe_advantages(content.get("financial_advantages") or [])
            if financial_items:
                parts.extend([
                    (
                        "Les extraits consultés ne mentionnent pas d'exonération fiscale "
                        "explicite pour ce cas, mais ils prévoient des mécanismes financiers "
                        "applicables aux PME :"
                    ),
                    "",
                ])
                financial_block = _render_section("Aides financières", financial_items)
                if financial_block:
                    parts.extend([financial_block, ""])
    else:
        fiscal_block = _render_section("Avantages fiscaux", content.get("fiscal_advantages") or [])
        if fiscal_block:
            parts.extend([fiscal_block, ""])

        customs_block = _render_section("Avantages douaniers", content.get("customs_advantages") or [])
        if customs_block:
            parts.extend([customs_block, ""])

        financial_block = _render_section("Aides financières", content.get("financial_advantages") or [])
        if financial_block:
            parts.extend([financial_block, ""])

    cond_title = "Conditions possibles" if not content["conditions"] else "Conditions"
    cond_block = _render_section(cond_title, conditions)
    if cond_block:
        parts.extend([cond_block, ""])

    proc_block = _render_section("Procédures", procedures)
    if proc_block:
        parts.extend([proc_block, ""])

    restr_block = _render_section("Restrictions", restrictions)
    if restr_block:
        parts.extend([restr_block, ""])

    return "\n".join(parts).strip()


def is_finance_advantages_question(question: str) -> bool:
    """Question sur avantages / primes / incitations — extraction riche depuis les articles."""
    if is_tre_context(question):
        return False
    q = _normalize(question)
    if re.search(
        r"avantage|prime|aide|subvention|incitation|exoneration|fiscal|"
        r"b[ée]n[ée]ficier|mesures|nouveaut|loi de finances|pme|startup|"
        r"entreprise|investissement|tourisme|renouvelable",
        q,
    ):
        return True
    return False


def _sentence_matches_general_finance(
    sentence: str,
    question: str,
    article: Optional[Dict[str, Any]] = None,
) -> bool:
    """Filtre souple — conserve les phrases d'avantages sans exiger un type de projet."""
    if len(sentence.strip()) < 20:
        return False
    if _IRRELEVANT_RE.search(sentence):
        return False
    if not (
        _AID_RE.search(sentence)
        or _FISCAL_ADVANTAGE_RE.search(sentence)
        or _CUSTOMS_ADVANTAGE_RE.search(sentence)
        or _RENEWABLE_RE.search(sentence)
        or _FINANCIAL_ADVANTAGE_RE.search(sentence)
    ):
        return False

    q_norm = _normalize(question)
    s_norm = _normalize(sentence)

    if re.search(r"\bpme\b|petites et moyennes", q_norm):
        return bool(re.search(r"pme|petites et moyennes|bfpme|promoteurs de petites", s_norm))
    if re.search(r"startup|jeune entreprise", q_norm):
        if re.search(r"startup|jeune entreprise|innovant", s_norm):
            return True
    if re.search(r"tourisme|touristique|hotel", q_norm):
        if re.search(r"tourisme|touristique|hotel|hebergement", s_norm):
            return True
    if re.search(r"pharmaceutique", q_norm):
        if re.search(r"pharmaceutique|industriel|investissement", s_norm):
            return True
    if re.search(r"renouvelable|solaire|photovolta|[ée]olien|ferme\s+solaire", q_norm):
        if _RENEWABLE_RE.search(sentence):
            return True
        if (_TVA_ADVANTAGE_RE.search(sentence) or _FISCAL_ADVANTAGE_RE.search(sentence)) and _article_renewable_tags(article):
            return True
        if _TVA_ADVANTAGE_RE.search(sentence) or _FISCAL_ADVANTAGE_RE.search(sentence):
            return bool(_RENEWABLE_RE.search(sentence))
        return False

    if re.search(
        r"developpement\s+regional|zone\s+de\s+developpement",
        q_norm,
    ):
        from knowledge.regional_development_retrieval import is_zdr_civil_servant_noise

        if is_zdr_civil_servant_noise(sentence):
            return False
        if re.search(
            r"prime\s+de\s+developpement\s+regional|"
            r"zones?\s+de\s+developpement\s+regional|"
            r"entreprises?\s+implant",
            s_norm,
        ):
            return True
        if _FINANCIAL_ADVANTAGE_RE.search(sentence) or _FISCAL_ADVANTAGE_RE.search(sentence):
            return True
        return bool(_AID_RE.search(sentence) and not is_zdr_civil_servant_noise(sentence))

    if re.search(r"exportatrices?|exportation|totalement\s+export", q_norm):
        from knowledge.export_incentives_retrieval import (
            chunk_mentions_export_incentives,
            is_export_incentives_noise,
        )

        if is_export_incentives_noise(sentence, question=question):
            return False
        if chunk_mentions_export_incentives(sentence):
            return True
        return False

    if re.search(r"investiss", q_norm) or _is_general_investment_incentives_question(question):
        if re.search(
            r"transport\s+des?\s+ouvriers|ouvriers?\s+de\s+l['']imp[ôo]t|"
            r"services?\s+de\s+transport\s+pris\s+en\s+charge\s+par\s+l['']employeur|"
            r"personnes?\s+handicap[ée]es?",
            s_norm,
        ):
            return False

    return True


def _extract_finance_law_themes(combined: str, question: str) -> List[str]:
    """Thèmes principaux pour questions « nouvelles mesures loi de finances »."""
    if not re.search(r"mesures|nouveaut|loi de finances|\b20\d{2}\b", _normalize(question)):
        return []
    themes: List[str] = []
    checks = (
        (r"\btva\b|taxe sur la valeur ajout", "Mesures relatives à la TVA."),
        (r"droits?\s+de\s+douane|douane", "Mesures relatives aux droits de douane."),
        (r"imp[ôo]t|fiscal|exon[ée]ration|abattement", "Mesures fiscales et d'exonération."),
        (r"investissement|prime|incitation", "Mesures en faveur de l'investissement."),
        (r"renouvelable|solaire|[ée]nergie", "Mesures relatives aux énergies renouvelables."),
        (r"num[ée]rique|digital|technolog", "Mesures relatives au numérique et à l'innovation."),
        (r"pme|petites et moyennes|startup", "Mesures en faveur des PME et startups."),
    )
    for pattern, label in checks:
        if re.search(pattern, combined, re.I):
            themes.append(label)
    return themes


def _extract_pme_beneficiaries(text: str) -> List[str]:
    """Extrait les bénéficiaires PME depuis des tournures juridiques courantes."""
    out: List[str] = []
    seen: set = set()
    patterns = (
        r"au\s+profit\s+des\s+([^.;]{5,120})",
        r"octroy[ée]s?\s+au\s+profit\s+des\s+([^.;]{5,120})",
        r"b[ée]n[ée]ficiaires?\s+(?:des\s+)?([^.;]{5,120})",
    )
    for pat in patterns:
        for match in re.finditer(pat, text or "", re.I):
            phrase = re.sub(r"\s+", " ", (match.group(1) or "").strip(" ,;"))
            if not re.search(r"pme|petites|moyennes|entreprises", phrase, re.I):
                continue
            label = "Petites et moyennes entreprises (PME)"
            key = _normalize(label)
            if key in seen:
                continue
            seen.add(key)
            out.append(label)
    return out


def extract_general_finance_content(
    articles: List[Dict[str, Any]],
    question: str,
) -> Dict[str, Any]:
    """Extraction riche pour questions finance générales — sans type de projet obligatoire."""
    if _is_general_investment_incentives_question(question) or re.search(r"investiss", _normalize(question or "")):
        articles = sorted(
            articles or [],
            key=lambda a: 0 if str(a.get("collection") or "").startswith("investment") or a.get("domain") == "investment" else 1
        )
    project_type = _detect_finance_project_type(question)
    profile_keywords = _profile_keywords(project_type)
    buckets: Dict[str, Any] = {
        "fiscal_advantages": [],
        "customs_advantages": [],
        "financial_advantages": [],
        "conditions": [],
        "procedures": [],
        "restrictions": [],
        "combined_text": "",
    }
    seen: set = set()

    used_sources: List[str] = []

    def _add_advantage(text: str, article: Optional[Dict[str, Any]] = None) -> None:
        reformulated = _reformulate_advantage(text)
        if not reformulated or _is_vague_label(reformulated):
            return
        if not _advantage_matches_project_focus(
            reformulated, text, question, project_type, article,
        ):
            return
        key = _normalize(reformulated)
        if key in seen:
            return
        seen.add(key)
        cat = _advantage_category(reformulated)
        buckets[f"{cat}_advantages"].append(reformulated)
        if article:
            from investment_engine.legal_references import compact_source_citation
            cite = compact_source_citation(article)
            if cite and cite not in used_sources:
                used_sources.append(cite)

    combined = _combined_text(articles)
    buckets["combined_text"] = combined

    hint_buckets = _apply_advantage_hints(
        combined, question=question, project_type=project_type,
    )
    for cat in ("fiscal", "customs", "financial"):
        key_name = f"{cat}_advantages"
        for hint in hint_buckets[cat]:
            nkey = _normalize(hint)
            if nkey not in seen:
                seen.add(nkey)
                buckets[key_name].append(hint)

    for article in articles:
        theme = (article.get("theme") or "").strip()
        text = (article.get("full_article_text") or article.get("chunk_text") or "").strip()
        if theme and text:
            text = f"{theme}. {text}"
        for sentence in _split_sentences(text):
            if profile_keywords and _sentence_matches_question(sentence, question, profile_keywords):
                category = _classify_sentence(sentence)
                if category == "advantages":
                    _add_advantage(sentence, article)
                elif category == "conditions":
                    cond = _reformulate_condition(sentence)
                    if cond and _normalize(cond) not in seen:
                        seen.add(_normalize(cond))
                        buckets["conditions"].append(cond)
                        if article:
                            from investment_engine.legal_references import compact_source_citation
                            cite = compact_source_citation(article)
                            if cite and cite not in used_sources:
                                used_sources.append(cite)
            elif _sentence_matches_general_finance(sentence, question, article):
                category = _classify_sentence(sentence)
                if category == "advantages":
                    _add_advantage(sentence, article)
                elif category == "conditions":
                    cond = _reformulate_condition(sentence)
                    if cond and _normalize(cond) not in seen:
                        seen.add(_normalize(cond))
                        buckets["conditions"].append(cond)
                        if article:
                            from investment_engine.legal_references import compact_source_citation
                            cite = compact_source_citation(article)
                            if cite and cite not in used_sources:
                                used_sources.append(cite)

    for theme in _extract_finance_law_themes(combined, question):
        if not _advantage_matches_project_focus(theme, combined, question, project_type):
            continue
        key = _normalize(theme)
        if key not in seen:
            seen.add(key)
            buckets["fiscal_advantages"].append(theme)
            for article in articles:
                art_text = (article.get("full_article_text") or article.get("chunk_text") or "")
                if theme in art_text or any(w in art_text.lower() for w in ("avantage", "exonération", "révision", "fiscal", "pme")):
                    from investment_engine.legal_references import compact_source_citation
                    cite = compact_source_citation(article)
                    if cite and cite not in used_sources:
                        used_sources.append(cite)
                    break

    _filter_advantage_buckets_for_project(buckets, question, project_type)

    for key_name in ("fiscal_advantages", "customs_advantages", "financial_advantages"):
        buckets[key_name] = _dedupe_advantages(buckets[key_name])[:5]

    buckets["conditions"] = _dedupe(buckets["conditions"])[:4]
    beneficiaries = _extract_pme_beneficiaries(combined)
    if beneficiaries:
        buckets["beneficiaries"] = beneficiaries
    buckets["used_sources"] = used_sources
    return buckets


def _build_general_finance_intro(question: str, content: Dict[str, Any]) -> str:
    has_adv = _has_any_advantage(content)
    q = _normalize(question)

    if re.search(r"tva|taxe\s+sur\s+la\s+valeur|taux\s+standard|exonerations?\s+applicables?", q):
        if has_adv:
            return (
                "En Tunisie, la taxe sur la valeur ajoutée (TVA) et ses exonérations "
                "sont régies par le Code de la TVA et les dispositions successives des lois de finances. "
                "Voici les principales mesures et exonérations retrouvées dans les textes juridiques consultés :"
            )
        return (
            "En Tunisie, le taux standard légal de TVA est de 19 % (avec des taux réduits de 7 % et 13 % "
            "selon les secteurs et les tableaux A et B annexés au Code de la TVA). "
            "Les textes des lois de finances consultés prévoient également des exonérations et suspensions sectorielles ciblées."
        )

    if re.search(r"nouvelles mesures|mesures.{0,30}loi de finances|\b20\d{2}\b", q):
        if has_adv:
            return (
                "Voici les principales mesures retrouvées dans les extraits de la loi de finances consultés."
            )
        return (
            "Les textes consultés mentionnent des mesures de la loi de finances, "
            "sans détailler suffisamment leur contenu dans les extraits transmis."
        )

    if re.search(r"\bpme\b|petites et moyennes", q):
        if has_adv and re.search(r"puis|peut|b[ée]n[ée]ficier|quels", q):
            return (
                "Oui. Les textes consultés prévoient des dispositifs fiscaux et financiers "
                "applicables aux PME, sous réserve des conditions d'éligibilité."
            )

    from knowledge.export_incentives_retrieval import is_export_incentives_question

    if is_export_incentives_question(question):
        if has_adv:
            return (
                "Oui. Les textes consultés prévoient des incitations particulières liées "
                "à l'exportation ou aux entreprises exportatrices, notamment :"
            )
        return (
            "Les extraits consultés ne permettent pas d'identifier des incitations "
            "particulières explicitement réservées aux entreprises exportatrices."
        )

    if _is_general_investment_incentives_question(question):
        if has_adv:
            return (
                "Les textes consultés prévoient plusieurs catégories d'incitations prévues "
                "par la loi sur l'investissement et les textes complémentaires, notamment :"
            )
        return (
            "Les textes consultés mentionnent des dispositifs d'investissement, "
            "sans détailler suffisamment les incitations dans les extraits transmis."
        )

    if has_adv and re.search(r"puis[- ]?je|peut[- ]?on|peuvent|b[ée]n[ée]ficier|cr[ée]er", q):
        return (
            "Oui. La loi sur l'investissement et les lois de finances prévoient plusieurs "
            "avantages pour les entreprises et projets éligibles créés ou réalisés en Tunisie."
        )

    if has_adv:
        return (
            "Les principaux avantages et incitations retrouvés dans les textes consultés "
            "sont les suivants."
        )

    return (
        "Les textes consultés mentionnent des dispositifs d'investissement ou fiscaux, "
        "sans détailler suffisamment les avantages dans les extraits transmis."
    )


def build_general_finance_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse finance avec extraction concrète depuis le texte des articles."""
    articles = articles or []
    from knowledge.export_incentives_retrieval import (
        chunk_mentions_export_incentives,
        is_export_incentives_question,
    )

    if is_export_incentives_question(question):
        export_combined = _combined_text(articles)
        if not chunk_mentions_export_incentives(export_combined):
            return (
                "### Réponse\n\n"
                "Les extraits consultés ne permettent pas d'identifier des incitations "
                "particulières explicitement réservées aux entreprises exportatrices.\n\n"
                "Les textes retrouvés dans les extraits disponibles ne décrivent pas de "
                "régime d'incitations clairement lié à l'exportation ou aux entreprises "
                "exportatrices."
            )

    content = extract_general_finance_content(articles, question)
    # Stocker les sources extraites par extract_general_finance_content comme fallback
    _content_used_sources = content.get("used_sources") or []


    combined = content.get("combined_text") or _combined_text(articles)
    has_advantages = _has_any_advantage(content)
    conditions = (
        _fill_conditions(content["conditions"], combined)
        if has_advantages
        else content["conditions"]
    )
    conditions = [
        c for c in conditions
        if not re.search(
            r"^l['']?expression|^l['']?article\s+\d+\s+du\s+code|prime d['']?[ée]mission\s+lib[ée]r[ée]e",
            c,
            re.I,
        )
    ]
    intro = _build_general_finance_intro(question, content)
    all_advantages: List[str] = []

    if not has_advantages and not conditions and not (facts.sources or articles):
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
            "Aucune disposition pertinente n'a été retrouvée dans les lois de finances indexées."
        )

    asks_fiscal_only = _asks_fiscal_only_question(question)
    show_financial_instead_of_fiscal = False

    if has_advantages:
        if asks_fiscal_only:
            all_advantages = _dedupe_advantages(content.get("fiscal_advantages") or [])[:8]
            financial_only = _dedupe_advantages(content.get("financial_advantages") or [])
            if not all_advantages and financial_only:
                intro = (
                    "Les extraits consultés ne mentionnent pas d'exonération ou d'allègement fiscal "
                    "explicite pour les PME nouvellement créées. En revanche, ils prévoient des "
                    "dispositifs de financement applicables aux petites et moyennes entreprises :"
                )
                all_advantages = financial_only[:8]
                show_financial_instead_of_fiscal = True
            elif not all_advantages:
                all_advantages = financial_only[:8]
                show_financial_instead_of_fiscal = bool(financial_only)
        else:
            all_advantages = (
                (content.get("financial_advantages") or [])
                + (content.get("fiscal_advantages") or [])
                + (content.get("customs_advantages") or [])
            )
            all_advantages = _dedupe_advantages(all_advantages)[:8]

    if not all_advantages and (facts.sources or articles):
        from investment_engine.finance_synthesis import _facts_to_bullets

        fa, fc, _fr = _facts_to_bullets(facts)
        if fa:
            has_advantages = True
            all_advantages = fa
            conditions = _fill_conditions(list(fc) + list(conditions), combined)
            intro = _build_general_finance_intro(question, {
                "fiscal_advantages": fa,
                "financial_advantages": [],
                "customs_advantages": [],
            })
        elif not has_advantages:
            return (
                "### Réponse\n\n"
                "Les textes retrouvés ne contiennent pas d'information permettant de répondre "
                "précisément à cette question.\n\n"
                "Les extraits consultés ne décrivent pas de disposition exploitable "
                "(montants, conditions, procédure) sur le point demandé."
            )

    parts = ["### Réponse", "", intro, ""]

    all_advantages = [
        a for a in all_advantages
        if not re.search(
            r"^l['']?article\s+\d+|^imp[ôo]t\s+sur\s+les\s+soci[ée]t[ée]s\s*:\s*|"
            r"attestation\s+d[ée]livr[ée]e|prime d['']?[ée]mission\s+lib[ée]r[ée]e|"
            r"d[ée]duction\s+des\s+revenus",
            a,
            re.I,
        )
    ]

    general_investment = _is_general_investment_incentives_question(question)

    if general_investment and has_advantages and not asks_fiscal_only:
        fiscal_block = _render_section("Avantages fiscaux", content.get("fiscal_advantages") or [])
        if fiscal_block:
            parts.extend([fiscal_block, ""])
        financial = _dedupe_advantages(content.get("financial_advantages") or [])[:6]
        if financial:
            fin_block = _render_section("Aides financières et primes", financial)
            if fin_block:
                parts.extend([fin_block, ""])
        customs_block = _render_section("Avantages douaniers", content.get("customs_advantages") or [])
        if customs_block:
            parts.extend([customs_block, ""])
        regional = [
            a for a in all_advantages
            if re.search(r"d[ée]veloppement\s+r[ée]gional|zone\s+prioritaire", a, re.I)
        ]
        if regional:
            reg_block = _render_section("Développement régional", regional[:4])
            if reg_block:
                parts.extend([reg_block, ""])
    else:
        adv_title = "Aides financières" if show_financial_instead_of_fiscal else (
            "Avantages fiscaux" if asks_fiscal_only else "Avantages"
        )
        adv_block = _render_section(adv_title, all_advantages)
        if adv_block:
            parts.extend([adv_block, ""])

    cond_block = _render_section("Conditions", conditions)
    if cond_block:
        parts.extend([cond_block, ""])

    beneficiaries = list(content.get("beneficiaries") or [])
    if beneficiaries:
        ben_block = _render_section("Bénéficiaires", beneficiaries)
        if ben_block:
            parts.extend([ben_block, ""])

    proc_block = _render_section("Procédures", content.get("procedures") or [])
    if proc_block:
        parts.extend([proc_block, ""])

    # ── Résolution finale des sources via provenance réelle ──
    if facts and hasattr(facts, "sources"):
        provenance = getattr(facts, "fact_provenance", None) or {}
        rendered_items = list(all_advantages) + list(conditions)
        provenance_sources: List[str] = []
        provenance_sources_set: set = set()

        for item in rendered_items:
            item_norm = _normalize(item)
            # 1. Exact match sur la clé normalisée
            src = provenance.get(item_norm)
            if src and _normalize(src) not in provenance_sources_set:
                provenance_sources_set.add(_normalize(src))
                provenance_sources.append(src)
                continue
            # 2. Sous-chaîne : la clé de provenance est contenue dans le texte reformulé
            #    ou le texte reformulé est contenu dans la clé (correspondance partielle)
            for fact_key, fact_src in provenance.items():
                if not fact_src or len(fact_key) < 8:
                    continue
                if fact_key in item_norm or item_norm in fact_key:
                    norm_src = _normalize(fact_src)
                    if norm_src not in provenance_sources_set:
                        provenance_sources_set.add(norm_src)
                        provenance_sources.append(fact_src)
                    break

        if provenance_sources:
            facts.sources = provenance_sources
        elif _content_used_sources:
            facts.sources = list(dict.fromkeys(s for s in _content_used_sources if s))
        else:
            facts.sources = []

    return "\n".join(parts).strip()


_LOSS_SENTENCE_RE = re.compile(
    r"(?:"
    r"perd(?:re|u|ue|ent)|retrait|caducit|privation|cessation|remise\s+en\s+cause|"
    r"priv[ée]\s+de|suppression.{0,25}(?:avantage|incitation|prime|fiscal)|"
    r"non[- ]?respect.{0,40}(?:condition|obligation)|"
    r"violation.{0,40}(?:condition|obligation)|"
    r"sanction.{0,40}(?:avantage|incitation|prime|fiscal)|"
    r"en\s+cas\s+de\s+manquement|"
    r"revis(?:er|e)|redress(?:er|e)|"
    r"d[ée]ch[ée]ance|annulation.{0,30}(?:avantage|incitation|fiscal)"
    r")",
    re.I,
)

_TRE_ONLY_RE = re.compile(
    r"tunisiens?\s+r[ée]sidant\s+[àa]\s+l['']?[ée]tranger|\btre\b",
    re.I,
)


def _filter_articles_for_loss_question(
    articles: List[Dict[str, Any]],
    *,
    question: str,
) -> List[Dict[str, Any]]:
    """Écarte les chunks TRE « bénéficiaires » hors-sujet pour une perte d'incitations projet."""
    from knowledge.multi_query_retrieval import is_tre_context

    if is_tre_context(question):
        return articles

    kept: List[Dict[str, Any]] = []
    for art in articles:
        text = " ".join(
            str(art.get(k) or "")
            for k in ("full_article_text", "chunk_text", "theme", "title")
        )
        if _TRE_ONLY_RE.search(text) and not _LOSS_SENTENCE_RE.search(text):
            continue
        if _LOSS_SENTENCE_RE.search(text):
            kept.append(art)
            continue
        if re.search(
            r"incitation|prime|avantage|investissement|projet",
            text,
            re.I,
        ) and re.search(r"condition|obligation|sanction|retrait|caducit", text, re.I):
            kept.append(art)
    return kept or articles


def _dedupe_similar_facts(items: List[str], threshold: float = 0.6) -> List[str]:
    """Écarte les faits quasi identiques (recouvrement de radicaux de mots)."""
    kept: List[str] = []
    kept_stems: List[set] = []
    for item in items:
        tokens_src = re.sub(r"[''']", " ", _normalize(item))
        stems = {w[:6] for w in re.findall(r"[a-z]{4,}", tokens_src)}
        is_dup = False
        for other in kept_stems:
            if stems and other and len(stems & other) / min(len(stems), len(other)) >= threshold:
                is_dup = True
                break
        if not is_dup:
            kept.append(item)
            kept_stems.append(stems)
    return kept


def _strip_fact_prefix(text: str, *prefixes: str) -> str:
    """Retire un libellé de catégorie (« Sanction : », « Bénéficiaires : »…)."""
    t = (text or "").strip()
    for prefix in prefixes:
        if t.casefold().startswith(prefix.casefold()):
            t = t[len(prefix) :].strip()
    return t.rstrip(".").strip()


def _extract_days_from_deadlines(deadlines: List[str]) -> str:
    for d in deadlines or []:
        m = re.search(r"(\d+)\s+jours?", d)
        if m:
            return f"{m.group(1)} jours"
    return ""


def _format_withdrawal_obligations(facts: LegalFacts) -> List[str]:
    """Obligations courtes et non redondantes pour le renderer retrait."""
    raw_docs = list(facts.required_documents or [])
    raw_procs = [
        p for p in (facts.procedures or [])
        if re.search(r"obligation|attestation|justificatif|pr[ée]senter|apurement", p, re.I)
    ]
    combined = " ".join(raw_docs + raw_procs)

    bullets: List[str] = []
    if re.search(r"justificatif|attestation|pr[ée]senter|document", combined, re.I):
        bullets.append("Présenter les justificatifs exigés.")
    if re.search(r"apurement", combined, re.I):
        bullets.append("Apurer les attestations ponctuelles.")

    days = _extract_days_from_deadlines(list(facts.deadlines or []))
    if days:
        bullets.append(f"Respecter le délai de {days}.")

    return bullets


def _format_sanction_bullet(sanction: str) -> str:
    detail = _strip_fact_prefix(
        sanction,
        "Sanction :",
        "Sanctions ou pénalités prévues par le texte.",
    )
    if not detail or re.search(r"pr[ée]vues?\s+par\s+le\s+texte", detail, re.I):
        return ""
    detail = re.sub(
        r"au titre de chaque attestation non apur[ée]e",
        "par attestation non apurée",
        detail,
        flags=re.I,
    )
    if detail and detail[0].islower():
        detail = detail[0].upper() + detail[1:]
    return detail if detail.endswith(".") else f"{detail}."


def _format_beneficiary_bullet(beneficiary: str) -> str:
    detail = _strip_fact_prefix(beneficiary, "Bénéficiaires :", "Bénéficiaires concernés :")
    if not detail:
        return ""
    if not re.match(r"^les\s+b", detail, re.I):
        if re.match(r"^suspension|^exon[ée]ration|r[ée]duction", detail, re.I):
            detail = f"Les bénéficiaires de la {detail}"
        elif re.match(r"^l['']", detail, re.I):
            detail = f"Les bénéficiaires de {detail}"
    return detail if detail.endswith(".") else f"{detail}."


def _maintain_conditions(conditions: List[str]) -> List[str]:
    """Conditions d'octroi / de maintien — exclut les libellés génériques hors sujet."""
    kept = [
        c for c in (conditions or [])
        if re.search(
            r"respect|apurement|octroi|obligation|maintenir|remplir|b[ée]n[ée]fice",
            c,
            re.I,
        )
    ]
    return kept[:4]


def _build_withdrawal_intro(
    conditions: List[str],
    effects: List[str],
    question: str,
    *,
    required_documents: Optional[List[str]] = None,
    deadlines: Optional[List[str]] = None,
    sanctions: Optional[List[str]] = None,
    maintain_conditions: Optional[List[str]] = None,
) -> str:
    """Compose un paragraphe de synthèse fluide à partir des faits canoniques."""
    fiscal = bool(re.search(r"avantages?\s+fiscaux?", _normalize(question)))
    subject = "Les avantages fiscaux" if fiscal else "Les incitations accordées"
    docs = list(required_documents or [])
    days = _extract_days_from_deadlines(list(deadlines or []))
    has_doc_obligations = bool(docs) or bool(
        maintain_conditions and any(re.search(r"apurement|justificatif|attestation", c, re.I) for c in maintain_conditions)
    )

    if conditions or maintain_conditions or has_doc_obligations:
        cause = (
            "lorsque les conditions d'octroi ou les obligations documentaires "
            "ne sont plus respectées"
        )
    else:
        cause = "dans les cas prévus par les textes"
    intro = f"{subject} peuvent être remis en cause {cause}."

    if any(re.search(r"revis|redress", e, re.I) for e in effects):
        intro += (
            " Dans ce cas, l'administration peut réviser ou redresser "
            "les avantages accordés."
        )

    duty_parts: List[str] = []
    if docs or has_doc_obligations:
        duty_parts.append("présenter les justificatifs requis")
    if any(re.search(r"apurement", x, re.I) for x in docs):
        if days:
            duty_parts.append(f"apurer les attestations dans un délai de {days}")
        else:
            duty_parts.append("apurer les attestations ponctuelles")

    has_sanction = any(
        _format_sanction_bullet(s) for s in (sanctions or [])
    )

    if duty_parts:
        if len(duty_parts) == 1:
            duty = f"Les bénéficiaires doivent {duty_parts[0]}"
        else:
            duty = (
                f"Les bénéficiaires doivent {duty_parts[0]}, {duty_parts[1]}"
            )
        if has_sanction:
            duty += (
                " et s'exposent, en cas de manquement, "
                "à une amende administrative prévue par la loi"
            )
        intro += f" {duty}."
    elif has_sanction and days:
        intro += (
            f" Les bénéficiaires doivent respecter le délai de {days} "
            "et s'exposent, en cas de manquement, à une amende administrative "
            "prévue par la loi."
        )

    return intro


def build_incentive_loss_structured_answer(
    facts: LegalFacts,
    question: str = "",
    articles: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Réponse — cas de retrait / perte du bénéfice des incitations (pas synthèse TRE).

    Priorité aux faits canoniques (withdrawal_conditions / withdrawal_effects).
    L'extraction de phrases brutes n'est qu'un secours si aucun fait canonique.
    """
    articles = _filter_articles_for_loss_question(articles or [], question=question)
    combined = _combined_text(articles)

    wd_conditions = list(facts.withdrawal_conditions or [])
    wd_effects = list(facts.withdrawal_effects or [])

    # Le non-respect d'obligations documentaires est une cause de retrait
    # (art. type « attestations ponctuelles » : justificatifs à présenter).
    if facts.required_documents:
        doc_cause = "Non-respect des obligations documentaires (justificatifs, attestations)."
        if not any(_normalize(doc_cause) == _normalize(c) for c in wd_conditions):
            wd_conditions.append(doc_cause)

    if wd_conditions or wd_effects:
        maintain_conds = _maintain_conditions(list(facts.conditions or []))
        intro = _build_withdrawal_intro(
            wd_conditions,
            wd_effects,
            question,
            required_documents=facts.required_documents,
            deadlines=facts.deadlines,
            sanctions=facts.sanctions,
            maintain_conditions=maintain_conds,
        )
        parts = ["### Réponse", "", intro, ""]

        if maintain_conds:
            parts.extend(["**Conditions du maintien des avantages**", ""])
            parts.extend(f"• {c}" for c in maintain_conds[:4])
            parts.append("")

        if wd_conditions:
            parts.extend(["**Cas de retrait**", ""])
            parts.extend(f"• {c}" for c in wd_conditions[:5])
            parts.append("")

        if wd_effects:
            parts.extend(["**Effets du retrait**", ""])
            parts.extend(f"• {e}" for e in wd_effects[:5])
            parts.append("")

        beneficiaries = [
            b for b in (_format_beneficiary_bullet(x) for x in (facts.beneficiaries or []))
            if b
        ]
        if beneficiaries:
            parts.extend(["**Bénéficiaires concernés**", ""])
            parts.extend(f"• {b}" for b in beneficiaries[:3])
            parts.append("")

        obligations = _format_withdrawal_obligations(facts)
        if obligations:
            parts.extend(["**Obligations**", ""])
            parts.extend(f"• {o}" for o in obligations)
            parts.append("")

        sanctions = [
            s for s in (_format_sanction_bullet(x) for x in (facts.sanctions or []))
            if s
        ]
        if sanctions:
            parts.extend(["**Sanctions**", ""])
            parts.extend(f"• {s}" for s in sanctions[:3])
            parts.append("")

        exclusions = list(facts.exceptions or [])
        if exclusions:
            parts.extend(["**Exclusions du bénéfice**", ""])
            parts.extend(f"• {x}" for x in exclusions[:3])
            parts.append("")

        return "\n".join(parts).strip()

    # --- Secours : extraction de phrases si aucun fait canonique ---
    cases: List[str] = []
    seen: set = set()

    def _add(item: str) -> None:
        cleaned = _clean_bullet(item, max_len=220) if item else ""
        if not cleaned or _is_vague_bullet(cleaned):
            return
        key = cleaned.casefold()
        for existing in cases:
            ex_key = existing.casefold()
            if key in ex_key or ex_key in key:
                if len(cleaned) < len(existing):
                    cases.remove(existing)
                    seen.discard(ex_key)
                else:
                    return
        if key in seen:
            return
        seen.add(key)
        cases.append(cleaned)

    for bucket in (facts.limits, facts.conditions, facts.advantages):
        for item in bucket or []:
            if _LOSS_SENTENCE_RE.search(item or ""):
                _add(str(item))

    for sentence in _split_sentences(combined):
        if not _LOSS_SENTENCE_RE.search(sentence):
            continue
        if _TRE_ONLY_RE.search(sentence) and not is_tre_context(question):
            continue
        _add(sentence)

    obligations: List[str] = []
    for sentence in _split_sentences(combined):
        if re.search(
            r"obligation|condition.{0,40}(?:respect|remplir)|"
            r"ne\s+(?:pas\s+)?respecter|manquement",
            sentence,
            re.I,
        ):
            if _TRE_ONLY_RE.search(sentence) and not is_tre_context(question):
                continue
            add_ob = _clean_bullet(sentence, max_len=200)
            if add_ob and not _is_vague_bullet(add_ob):
                key = add_ob.casefold()
                if key not in seen:
                    seen.add(key)
                    obligations.append(add_ob)

    if not cases and not obligations and not (facts.sources or articles):
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question.\n\n"
            "Aucune disposition pertinente n'a été retrouvée dans les lois, décrets ou circulaires indexés."
        )

    if not cases and not obligations:
        return (
            "### Réponse\n\n"
            "Les extraits consultés ne permettent pas d'identifier précisément les cas de "
            "retrait ou de perte du bénéfice des incitations accordées.\n\n"
            "Les textes retrouvés ne décrivent pas de disposition exploitable sur ce point "
            "dans les extraits disponibles."
        )

    parts = [
        "### Réponse",
        "",
        _build_withdrawal_intro([], [], question),
        "",
    ]

    if cases:
        parts.extend(["**Cas de retrait ou de perte du bénéfice**", ""])
        parts.extend(f"• {c}" for c in cases[:6])
        parts.append("")

    if obligations:
        parts.extend(["**Obligations et conditions associées**", ""])
        parts.extend(f"• {o}" for o in obligations[:4])
        parts.append("")

    return "\n".join(parts).strip()
