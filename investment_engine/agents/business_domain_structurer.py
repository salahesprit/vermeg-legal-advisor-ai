"""BusinessDomainStructurer — source unique de vérité métier (déterministe, sans LLM).

Pipeline :
    LegalReasoning + source_facts (+ domain_views)
            ↓
    LegalTheme[]          ← hiérarchie Theme → Section → LegalItem
            ↓
    themes_to_business_domains()  ← compat v1
            ↓
    LegalReportBuilder (projection listes plates pour le renderer)

Ne modifie ni RAG, ni renderer, ni prompts.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from investment_engine.agents.base import DomainKnowledge, LegalFactEntry, LegalReasoning

# ---------------------------------------------------------------------------
# Catalogue thèmes / sous-thèmes
# ---------------------------------------------------------------------------

THEME_ORDER_DEFAULT: Tuple[str, ...] = (
    "import",
    "customs",
    "investment",
    "fiscal",
    "exchange",
    "export",
    "company",
    "tre",
    "other",
)

_THEME_TITLES: Dict[str, str] = {
    "import": "Importation",
    "customs": "Douanes",
    "investment": "Investissement",
    "fiscal": "Fiscalité",
    "exchange": "Change",
    "export": "Exportation",
    "company": "Entreprise",
    "tre": "TRE",
    "other": "Autres dispositions",
}

# Sous-thème → thème parent
_SUBTHEME_PARENT: Dict[str, str] = {
    "tva": "fiscal",
    "is": "fiscal",
    "irpp": "fiscal",
    "incentives": "investment",
    "zones": "investment",
    "export_invest": "investment",
    "accounts": "exchange",
    "transfers": "exchange",
    "currency": "exchange",
}

_SUBTHEME_TITLES: Dict[str, str] = {
    "tva": "TVA",
    "is": "IS",
    "irpp": "IRPP",
    "incentives": "Incitations",
    "zones": "Zones",
    "export_invest": "Export",
    "accounts": "Comptes",
    "transfers": "Transferts",
    "currency": "Devises",
    "advantages": "Avantages",
    "obligations": "Obligations",
    "procedures": "Procédures",
    "conditions": "Conditions",
}

_CORPUS_DEFAULT: Dict[str, str] = {
    "finance": "fiscal",
    "investment": "investment",
    "exchange": "exchange",
}

_KEYWORD_THEME: Tuple[Tuple[str, re.Pattern], ...] = (
    ("tva", re.compile(r"\btva\b|taxe\s+sur\s+la\s+valeur\s+ajoutee|suspension\s+de\s+tva", re.I)),
    ("is", re.compile(r"impot\s+sur\s+(?:les\s+)?societes|\bis\b", re.I)),
    ("irpp", re.compile(r"\birpp\b|impot\s+sur\s+le\s+revenu", re.I)),
    (
        "import",
        re.compile(
            r"\bimport|equipement|franchise\s+douani|materiel|camion|"
            r"position\s+tarifaire|acquisition\s+d['']?equipement",
            re.I,
        ),
    ),
    ("customs", re.compile(r"\bdouan|droits?\s+de\s+douane|\bddc\b|\bddl\b", re.I)),
    (
        "accounts",
        re.compile(r"compte.{0,20}devis|compte\s+special", re.I),
    ),
    (
        "transfers",
        re.compile(r"transfert|rapatriement", re.I),
    ),
    (
        "currency",
        re.compile(r"devises?|domiciliation|autorisation\s+de\s+change|code\s+des\s+changes", re.I),
    ),
    (
        "zones",
        re.compile(r"\bzdr\b|zone\s+de\s+developpement", re.I),
    ),
    (
        "incentives",
        re.compile(r"prime\s+de\s+developpement|incitation|prime\s+d", re.I),
    ),
    (
        "export_invest",
        re.compile(r"totalement\s+exportatric|\bexport", re.I),
    ),
    (
        "export",
        re.compile(r"\bexport|totalement\s+exportatric", re.I),
    ),
    (
        "investment",
        re.compile(
            r"investissement|loi\s+sur\s+l['']?investissement|decret\s+n.?2017-389",
            re.I,
        ),
    ),
    (
        "company",
        re.compile(r"creation\s+d['']?entreprise|societe|startup|pme\b", re.I),
    ),
    (
        "tre",
        re.compile(r"\btre\b|residant\s+a\s+l['']?etranger|tunisien\s+resid", re.I),
    ),
    (
        "fiscal",
        re.compile(r"fiscal|exoneration|abattement|impot|loi\s+de\s+finances", re.I),
    ),
    (
        "exchange",
        re.compile(r"code\s+des\s+changes|devises?|transfert|change", re.I),
    ),
)

_SOURCE_THEME: Tuple[Tuple[str, re.Pattern], ...] = (
    ("exchange", re.compile(r"code\s+des\s+changes|decret\s+n.?77-608", re.I)),
    ("investment", re.compile(r"loi\s+n.?2016-71|decret\s+n.?2017-389|investissement", re.I)),
    ("fiscal", re.compile(r"loi\s+de\s+finances|\blf\s*20\d{2}\b", re.I)),
    ("tva", re.compile(r"code\s+de\s+la\s+tva|taxe\s+sur\s+la\s+valeur", re.I)),
)

# Priorité question : motifs → boost thème
_QUESTION_PRIORITY: Tuple[Tuple[str, re.Pattern], ...] = (
    ("import", re.compile(r"import|equipement", re.I)),
    ("exchange", re.compile(r"change|devis|transfert|compte", re.I)),
    ("customs", re.compile(r"douan", re.I)),
    ("investment", re.compile(r"invest|prime|zdr", re.I)),
    ("company", re.compile(r"creation\s+d['']?entreprise|creer\s+une\s+entreprise", re.I)),
    ("tva", re.compile(r"\btva\b", re.I)),
    ("fiscal", re.compile(r"fiscal|exoneration|abattement|impot", re.I)),
    ("export", re.compile(r"export", re.I)),
    ("tre", re.compile(r"\btre\b|residant\s+a\s+l['']?etranger", re.I)),
)

# Alias rétrocompat
BUSINESS_DOMAIN_ORDER = THEME_ORDER_DEFAULT
_DOMAIN_NAMES = _THEME_TITLES

# Poids juridique de base (échelle métier 10–100, pas 10)
_THEME_LEGAL_WEIGHT: Dict[str, int] = {
    "import": 70,
    "customs": 65,
    "investment": 60,
    "fiscal": 60,
    "exchange": 55,
    "export": 50,
    "company": 45,
    "tre": 40,
    "other": 30,
}

# Boost question selon le rang de mention (0 = thème le plus demandé)
_QUESTION_BOOST_BY_RANK: Tuple[int, ...] = (30, 20, 10, 5)

_TRE_SIGNAL_RE = re.compile(
    r"\btre\b|tunisien(?:ne)?s?\s+resid|residant\s+a\s+l['']?etranger",
    re.I,
)

_NON_ADVANTAGE_SECTIONS = frozenset({"obligations", "procedures", "conditions", "risks"})
_NON_ADVANTAGE_STATUS = frozenset({"OBLIGATION", "PROCEDURE"})


# ---------------------------------------------------------------------------
# Modèle riche
# ---------------------------------------------------------------------------

@dataclass
class LegalItem:
    """Unité métier complète — relations conservées (jamais aplaties ici).

    Chaîne : titre → conditions → exceptions → articles → sources.
    """

    id: str
    title: str
    description: str = ""
    applicability: str = "APPLICABLE"
    beneficiaries: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    obligations: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    articles: List[str] = field(default_factory=list)
    legal_basis: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    confidence: str = ""
    reason: str = ""
    unsatisfied: List[str] = field(default_factory=list)
    admin_verifications: List[str] = field(default_factory=list)
    motif: str = ""
    frequency: str = ""
    duration: str = ""
    merge_keys: List[str] = field(default_factory=list)
    theme_key: str = ""
    section_key: str = "advantages"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "applicability": self.applicability,
            "beneficiaries": list(self.beneficiaries),
            "conditions": list(self.conditions),
            "exceptions": list(self.exceptions),
            "obligations": list(self.obligations),
            "procedures": list(self.procedures),
            "risks": list(self.risks),
            "articles": list(self.articles),
            "legal_basis": list(self.legal_basis),
            "sources": list(self.sources),
            "confidence": self.confidence,
            "reason": self.reason,
            "unsatisfied": list(self.unsatisfied),
            "admin_verifications": list(self.admin_verifications),
            "motif": self.motif,
            "frequency": self.frequency,
            "duration": self.duration,
            "merge_keys": list(self.merge_keys),
            "theme_key": self.theme_key,
            "section_key": self.section_key,
        }


@dataclass
class LegalSection:
    key: str
    title: str
    items: List[LegalItem] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "items": [i.to_dict() for i in self.items],
        }


@dataclass
class LegalTheme:
    """Source unique de vérité métier pour un domaine juridique."""

    key: str
    title: str
    summary: str = ""
    sections: List[LegalSection] = field(default_factory=list)
    articles: List[str] = field(default_factory=list)
    confidence: str = ""
    # Priorité métier explicite (plus élevé = plus prioritaire) : 100, 90, 70…
    priority: int = 50
    # Compat : score de tri ascendant (= 1000 - priority)
    question_priority: int = 950

    @property
    def has_content(self) -> bool:
        if self.articles:
            return True
        return any(sec.items for sec in self.sections)

    def iter_items(self) -> Iterable[LegalItem]:
        for sec in self.sections or []:
            for item in sec.items or []:
                yield item

    def advantage_items(self) -> List[LegalItem]:
        return [
            it
            for it in self.iter_items()
            if (it.applicability or "").upper()
            not in ("OBLIGATION", "PROCEDURE")
            and (it.section_key or "") not in ("obligations", "procedures")
        ]

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "summary": self.summary,
            "sections": [s.to_dict() for s in self.sections],
            "articles": list(self.articles),
            "confidence": self.confidence,
            "priority": self.priority,
            "question_priority": self.question_priority,
            "has_content": self.has_content,
        }


# ---------------------------------------------------------------------------
# Compat v1
# ---------------------------------------------------------------------------

@dataclass
class BusinessDomainAdvantage:
    label: str
    status: str = "APPLICABLE"
    description: str = ""
    conditions: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    obligations: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    articles: List[str] = field(default_factory=list)
    beneficiaries: List[str] = field(default_factory=list)
    reason: str = ""
    unsatisfied: List[str] = field(default_factory=list)
    admin_verifications: List[str] = field(default_factory=list)
    motif: str = ""
    frequency: str = ""
    duration: str = ""
    source_fact: Optional[LegalFactEntry] = None

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "status": self.status,
            "description": self.description,
            "conditions": list(self.conditions),
            "exceptions": list(self.exceptions),
            "obligations": list(self.obligations),
            "procedures": list(self.procedures),
            "risks": list(self.risks),
            "articles": list(self.articles),
            "beneficiaries": list(self.beneficiaries),
            "reason": self.reason,
            "unsatisfied": list(self.unsatisfied),
            "admin_verifications": list(self.admin_verifications),
            "motif": self.motif,
            "frequency": self.frequency,
            "duration": self.duration,
        }


@dataclass
class BusinessLegalDomain:
    """Vue compat dérivée de LegalTheme (aucune logique métier autonome)."""

    key: str
    name: str
    summary: str = ""
    priority: int = 50
    advantages: List[BusinessDomainAdvantage] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    obligations: List[str] = field(default_factory=list)
    procedures: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    articles: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(
            self.advantages
            or self.conditions
            or self.obligations
            or self.procedures
            or self.risks
            or self.articles
            or self.exceptions
        )

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "summary": self.summary,
            "priority": self.priority,
            "advantages": [a.to_dict() for a in self.advantages],
            "conditions": list(self.conditions),
            "obligations": list(self.obligations),
            "procedures": list(self.procedures),
            "risks": list(self.risks),
            "articles": list(self.articles),
            "exceptions": list(self.exceptions),
            "has_content": self.has_content,
        }


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _label_key(text: str) -> str:
    return _normalize(re.sub(r"[^\w\s]", " ", text or ""))


def _dedupe_strings(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for raw in items:
        text = (raw or "").strip()
        if not text:
            continue
        key = _normalize(text)
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _merge_string_lists(*lists: Iterable[str]) -> List[str]:
    return _dedupe_strings([x for lst in lists for x in (lst or [])])


def _item_id(title: str, theme_key: str) -> str:
    raw = f"{theme_key}:{_label_key(title)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _fact_blob(entry: Optional[LegalFactEntry], label: str = "") -> str:
    if entry is None:
        return label or ""
    return " ".join(
        part
        for part in (
            label,
            entry.label,
            entry.description,
            entry.text,
            " ".join(entry.conditions or []),
            " ".join(entry.sources or []),
            " ".join(entry.domains or []),
        )
        if part
    )


def _index_facts(facts: Optional[Sequence[LegalFactEntry]]) -> Dict[str, LegalFactEntry]:
    index: Dict[str, LegalFactEntry] = {}
    for entry in facts or []:
        if not entry:
            continue
        for candidate in (entry.label, entry.text):
            key = _label_key(candidate or "")
            if key and key not in index:
                index[key] = entry
    return index


def _lookup_fact(label: str, index: Dict[str, LegalFactEntry]) -> Optional[LegalFactEntry]:
    key = _label_key(label)
    if key in index:
        return index[key]
    for k, entry in index.items():
        if key and (key in k or k in key):
            return entry
    return None


def _corpus_hint_from_views(
    label: str,
    domain_views: Optional[Sequence[DomainKnowledge]],
) -> Optional[str]:
    if not domain_views:
        return None
    key = _label_key(label)
    for view in domain_views:
        for adv in view.advantages or []:
            if _label_key(adv.label or adv.text or "") == key:
                return str(view.domain)
    return None


def _resolve_theme_and_section(
    *,
    label: str,
    fact: Optional[LegalFactEntry],
    corpus_hint: Optional[str] = None,
) -> Tuple[str, str]:
    """Retourne (theme_key, section_key). section = sous-thème ou 'advantages'."""
    blob = _fact_blob(fact, label)
    scores: Dict[str, int] = {}

    def _add(key: str, pts: int) -> None:
        scores[key] = scores.get(key, 0) + pts

    if corpus_hint and corpus_hint in _CORPUS_DEFAULT:
        _add(_CORPUS_DEFAULT[corpus_hint], 3)

    if fact:
        for d in fact.domains or []:
            mapped = _CORPUS_DEFAULT.get(str(d))
            if mapped:
                _add(mapped, 4)
        for src in fact.sources or []:
            for key, pat in _SOURCE_THEME:
                if pat.search(src or ""):
                    _add(key, 5)

    for key, pat in _KEYWORD_THEME:
        if pat.search(blob):
            _add(key, 6)

    if re.search(r"import|equipement|franchise", blob, re.I):
        _add("import", 2)
        scores["investment"] = max(0, scores.get("investment", 0) - 1)

    if not scores:
        return "other", "advantages"

    best = max(scores.items(), key=lambda kv: kv[1])[0]
    # Sous-thème → parent
    if best in _SUBTHEME_PARENT:
        return _SUBTHEME_PARENT[best], best
    if best in _THEME_TITLES:
        return best, "advantages"
    return "other", "advantages"


def _question_theme_boosts(question: str) -> Dict[str, int]:
    q = question or ""
    boosts: Dict[str, int] = {}
    rank = 0
    for key, pat in _QUESTION_PRIORITY:
        if pat.search(q):
            # Plus tôt dans la liste = plus prioritaire (score plus bas = mieux)
            theme = _SUBTHEME_PARENT.get(key, key)
            if theme not in boosts:
                boosts[theme] = rank
                rank += 1
            # Sous-thème TVA : boost aussi fiscal
            if key == "tva":
                boosts.setdefault("fiscal", rank)
    return boosts


def _merge_items(primary: LegalItem, secondary: LegalItem) -> LegalItem:
    """Fusionne secondary dans primary — jamais de perte d'information."""
    if secondary.description and (
        not primary.description
        or (
            len(secondary.description) > len(primary.description)
            and secondary.description.casefold() != primary.title.casefold()
        )
    ):
        if primary.description and primary.description not in secondary.description:
            primary.description = _merge_string_lists(
                [primary.description], [secondary.description]
            )[0] if False else (
                primary.description
                if len(primary.description) >= len(secondary.description)
                else secondary.description
            )
        else:
            primary.description = secondary.description or primary.description

    primary.beneficiaries = _merge_string_lists(primary.beneficiaries, secondary.beneficiaries)
    primary.conditions = _merge_string_lists(primary.conditions, secondary.conditions)
    primary.exceptions = _merge_string_lists(primary.exceptions, secondary.exceptions)
    primary.obligations = _merge_string_lists(primary.obligations, secondary.obligations)
    primary.procedures = _merge_string_lists(primary.procedures, secondary.procedures)
    primary.risks = _merge_string_lists(primary.risks, secondary.risks)
    primary.articles = _merge_string_lists(primary.articles, secondary.articles)
    primary.legal_basis = _merge_string_lists(primary.legal_basis, secondary.legal_basis)
    primary.sources = _merge_string_lists(primary.sources, secondary.sources)
    primary.unsatisfied = _merge_string_lists(primary.unsatisfied, secondary.unsatisfied)
    primary.admin_verifications = _merge_string_lists(
        primary.admin_verifications, secondary.admin_verifications
    )
    primary.merge_keys = _merge_string_lists(primary.merge_keys, secondary.merge_keys, [secondary.id])

    # Statut : conserver le plus « fort » (APPLICABLE > SOUS_RESERVE > CONDITIONNEL > NON)
    rank = {
        "APPLICABLE": 4,
        "APPLICABLE_SOUS_RESERVE": 3,
        "CONDITIONNEL": 2,
        "NON_APPLICABLE": 1,
    }
    if rank.get((secondary.applicability or "").upper(), 0) > rank.get(
        (primary.applicability or "").upper(), 0
    ):
        primary.applicability = secondary.applicability
        if secondary.reason:
            primary.reason = secondary.reason

    if secondary.reason and not primary.reason:
        primary.reason = secondary.reason
    if secondary.motif and not primary.motif:
        primary.motif = secondary.motif
    if secondary.frequency and not primary.frequency:
        primary.frequency = secondary.frequency
    if secondary.duration and not primary.duration:
        primary.duration = secondary.duration
    if secondary.confidence and not primary.confidence:
        primary.confidence = secondary.confidence
    return primary


def _fusion_key(item: LegalItem) -> str:
    """Clé de fusion : titre normalisé (+ thème)."""
    return f"{item.theme_key}:{_label_key(item.title)}"


def _make_item_from_fact(
    *,
    label: str,
    status: str,
    fact: Optional[LegalFactEntry],
    theme_key: str,
    section_key: str,
    reason: str = "",
    unsatisfied: Optional[List[str]] = None,
    admin_verifications: Optional[List[str]] = None,
    extra_conditions: Optional[List[str]] = None,
    extra_sources: Optional[List[str]] = None,
) -> LegalItem:
    item = LegalItem(
        id=_item_id(label, theme_key),
        title=label,
        applicability=(status or "APPLICABLE").upper(),
        reason=reason or "",
        unsatisfied=list(unsatisfied or []),
        admin_verifications=list(admin_verifications or []),
        theme_key=theme_key,
        section_key=section_key,
        merge_keys=[_label_key(label)],
    )
    if fact:
        desc = (fact.description or "").strip()
        flabel = (fact.label or label or "").strip()
        if desc and desc.casefold() != flabel.casefold():
            item.description = desc
        item.beneficiaries = _dedupe_strings(fact.beneficiaries or [])
        item.conditions = _merge_string_lists(fact.conditions or [], extra_conditions or [])
        item.exceptions = _dedupe_strings(fact.exceptions or [])
        item.sources = _merge_string_lists(fact.sources or [], extra_sources or [])
        item.articles = list(item.sources)
        item.legal_basis = list(item.sources)
    else:
        item.conditions = _dedupe_strings(extra_conditions or [])
        item.sources = _dedupe_strings(extra_sources or [])
        item.articles = list(item.sources)
        item.legal_basis = list(item.sources)
    return item


def _compute_theme_priority(
    theme_key: str,
    boosts: Dict[str, int],
    *,
    n_applicable: int = 0,
    n_items: int = 0,
) -> int:
    """Priorité métier explicite (10–100, pas de 10). Plus élevé = plus prioritaire."""
    base = _THEME_LEGAL_WEIGHT.get(theme_key, 30)
    if theme_key in boosts:
        rank = int(boosts[theme_key])
        if 0 <= rank < len(_QUESTION_BOOST_BY_RANK):
            base += _QUESTION_BOOST_BY_RANK[rank]
        else:
            base += 5
    if n_applicable >= 2:
        base += 5
    elif n_applicable == 1:
        base += 2
    elif n_items > 0:
        base += 1
    # Arrondi métier (100, 90, 70…)
    priority = int(round(base / 10.0) * 10)
    return max(10, min(100, priority))


def _shorten_fact_phrase(text: str, max_len: int = 160) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text


def _theme_has_tre_signal(theme: LegalTheme) -> bool:
    for it in theme.iter_items():
        blob = " ".join(
            [
                it.title or "",
                it.description or "",
                " ".join(it.beneficiaries or []),
            ]
        )
        if _TRE_SIGNAL_RE.search(_normalize(blob)):
            return True
    return False


def _build_theme_summary(theme: LegalTheme) -> str:
    """Résumé court, déterministe, dérivé uniquement des faits déjà présents."""
    name = (theme.title or theme.key or "ce domaine").strip()
    name_l = name[:1].lower() + name[1:] if name else "ce domaine"

    advantages = theme.advantage_items()
    applicable = [
        it
        for it in advantages
        if (it.applicability or "").upper() in ("APPLICABLE", "APPLICABLE_SOUS_RESERVE")
    ]
    conditional = [
        it for it in advantages if (it.applicability or "").upper() == "CONDITIONNEL"
    ]
    tre = _theme_has_tre_signal(theme)

    if not advantages:
        if theme.articles:
            return (
                f"Les textes retenus portent principalement sur {name_l}."
            )
        return f"Dispositions relatives à {name_l}."

    if len(applicable) == 1:
        it = applicable[0]
        focus = _shorten_fact_phrase(it.description or it.title)
        if not focus:
            focus = it.title
        focus_l = focus[:1].lower() + focus[1:] if focus else name_l
        if tre:
            return (
                "Les textes prévoient principalement un régime préférentiel "
                f"pour les Tunisiens Résidant à l'Étranger concernant {focus_l}."
            )
        return f"Les textes prévoient principalement {focus_l}."

    if applicable:
        titles = [it.title for it in applicable[:3] if (it.title or "").strip()]
        if len(titles) == 1:
            enum = titles[0]
        elif len(titles) == 2:
            enum = f"{titles[0]} et {titles[1]}"
        else:
            enum = f"{titles[0]}, {titles[1]} et {titles[2]}"
        if tre:
            return (
                "Les textes prévoient principalement un régime préférentiel "
                f"pour les Tunisiens Résidant à l'Étranger en matière de {name_l}, "
                f"notamment : {enum}."
            )
        return (
            f"Les textes prévoient plusieurs dispositions en matière de {name_l}, "
            f"notamment : {enum}."
        )

    if conditional:
        return (
            f"Les dispositions relatives à {name_l} sont soumises à conditions "
            "selon les textes retenus."
        )

    return f"Dispositions relatives à {name_l} issues des textes retenus."


# ---------------------------------------------------------------------------
# Construction thèmes
# ---------------------------------------------------------------------------

def build_legal_themes(
    reasoning: LegalReasoning,
    *,
    source_facts: Optional[Sequence[LegalFactEntry]] = None,
    domain_views: Optional[Sequence[DomainKnowledge]] = None,
    question: Optional[str] = None,
) -> List[LegalTheme]:
    """Construit la hiérarchie LegalTheme → LegalSection → LegalItem."""
    index = _index_facts(source_facts)
    q = question or getattr(reasoning, "issue", "") or ""
    boosts = _question_theme_boosts(q)

    # theme_key → section_key → fusion_key → LegalItem
    store: Dict[str, Dict[str, Dict[str, LegalItem]]] = {}
    theme_articles: Dict[str, List[str]] = {}

    def _put(item: LegalItem) -> None:
        theme = store.setdefault(item.theme_key, {})
        section = theme.setdefault(item.section_key, {})
        fk = _fusion_key(item)
        if fk in section:
            section[fk] = _merge_items(section[fk], item)
        else:
            section[fk] = item
        arts = theme_articles.setdefault(item.theme_key, [])
        for src in item.sources:
            if src not in arts:
                arts.append(src)

    def _assign_label(
        label: str,
        status: str,
        *,
        reason: str = "",
        unsatisfied: Optional[List[str]] = None,
        admin: Optional[List[str]] = None,
        extra_conditions: Optional[List[str]] = None,
        extra_sources: Optional[List[str]] = None,
        corpus_hint: Optional[str] = None,
    ) -> None:
        if not (label or "").strip():
            return
        fact = _lookup_fact(label, index)
        hint = corpus_hint or _corpus_hint_from_views(label, domain_views)
        theme_key, section_key = _resolve_theme_and_section(
            label=label, fact=fact, corpus_hint=hint
        )
        # Section générique « advantages » si pas un vrai sous-thème nommé
        if section_key not in _SUBTHEME_TITLES and section_key != "advantages":
            section_key = "advantages"
        if status.upper() in ("OBLIGATION",):
            section_key = "obligations"
        item = _make_item_from_fact(
            label=label,
            status=status,
            fact=fact,
            theme_key=theme_key,
            section_key=section_key if status.upper() not in (
                "APPLICABLE",
                "APPLICABLE_SOUS_RESERVE",
                "CONDITIONNEL",
                "NON_APPLICABLE",
            ) else (section_key if section_key in _SUBTHEME_TITLES else "advantages"),
            reason=reason,
            unsatisfied=unsatisfied,
            admin_verifications=admin,
            extra_conditions=extra_conditions,
            extra_sources=extra_sources,
        )
        _put(item)

    for item in reasoning.advantage_applicability or []:
        label = getattr(item, "advantage_label", "") or ""
        evidence = [
            e.citation
            for e in (getattr(item, "evidence", None) or [])
            if getattr(e, "citation", None)
        ]
        _assign_label(
            label,
            "APPLICABLE",
            extra_conditions=list(getattr(item, "legal_conditions", None) or []),
            extra_sources=evidence,
        )

    for item in reasoning.reserved_advantages or []:
        _assign_label(
            getattr(item, "advantage_label", "") or "",
            "APPLICABLE_SOUS_RESERVE",
            reason=getattr(item, "reason", "") or "",
            admin=list(getattr(item, "administrative_conditions", None) or []),
            extra_sources=list(getattr(item, "sources", None) or []),
        )

    for item in reasoning.conditional_advantages or []:
        _assign_label(
            getattr(item, "advantage_label", "") or "",
            "CONDITIONNEL",
            reason=getattr(item, "reason", "") or "",
            unsatisfied=list(getattr(item, "unsatisfied_conditions", None) or []),
            extra_sources=list(getattr(item, "sources", None) or []),
        )

    for item in reasoning.non_applicable_advantages or []:
        _assign_label(
            getattr(item, "advantage_label", "") or "",
            "NON_APPLICABLE",
            reason=getattr(item, "reason", "") or "",
            unsatisfied=list(getattr(item, "unsatisfied_conditions", None) or []),
            extra_sources=list(getattr(item, "sources", None) or []),
        )

    # Orphelins domain_views
    seen_titles = {
        _label_key(it.title)
        for secs in store.values()
        for items in secs.values()
        for it in items.values()
    }
    for view in domain_views or []:
        for entry in view.advantages or []:
            label = (entry.label or entry.text or "").strip()
            if not label or _label_key(label) in seen_titles:
                continue
            _assign_label(
                label,
                getattr(entry, "applicability_status", "") or "APPLICABLE",
                corpus_hint=str(view.domain),
            )
            seen_titles.add(_label_key(label))

    # Obligations / procédures change
    ex = reasoning.exchange_reasoning
    if ex and getattr(ex, "active", False):
        theme = store.setdefault("exchange", {})
        for ob in getattr(ex, "obligations", None) or []:
            if not ob:
                continue
            item = LegalItem(
                id=_item_id(ob, "exchange"),
                title=ob,
                applicability="OBLIGATION",
                theme_key="exchange",
                section_key="obligations",
            )
            fk = _fusion_key(item)
            bucket = theme.setdefault("obligations", {})
            if fk in bucket:
                bucket[fk] = _merge_items(bucket[fk], item)
            else:
                bucket[fk] = item
        for proc in getattr(ex, "procedures", None) or []:
            if not proc:
                continue
            item = LegalItem(
                id=_item_id(proc, "exchange"),
                title=proc,
                applicability="PROCEDURE",
                theme_key="exchange",
                section_key="procedures",
            )
            fk = _fusion_key(item)
            bucket = theme.setdefault("procedures", {})
            if fk in bucket:
                bucket[fk] = _merge_items(bucket[fk], item)
            else:
                bucket[fk] = item
        for auth in getattr(ex, "authorizations", None) or []:
            text = f"Autorisation : {auth}"
            item = LegalItem(
                id=_item_id(text, "exchange"),
                title=text,
                applicability="PROCEDURE",
                theme_key="exchange",
                section_key="procedures",
            )
            theme.setdefault("procedures", {})[_fusion_key(item)] = item
        for doc in getattr(ex, "documents", None) or []:
            text = f"Justificatif : {doc}"
            item = LegalItem(
                id=_item_id(text, "exchange"),
                title=text,
                applicability="PROCEDURE",
                theme_key="exchange",
                section_key="procedures",
            )
            theme.setdefault("procedures", {})[_fusion_key(item)] = item

    # Articles globaux
    for src in reasoning.applicable_texts or []:
        placed = False
        for key, pat in _SOURCE_THEME:
            if pat.search(src or ""):
                theme_key = _SUBTHEME_PARENT.get(key, key)
                arts = theme_articles.setdefault(theme_key, [])
                if src not in arts:
                    arts.append(src)
                placed = True
                break
        if not placed:
            continue

    # Assemblage LegalTheme
    section_order = (
        "advantages",
        "tva",
        "is",
        "irpp",
        "incentives",
        "zones",
        "export_invest",
        "accounts",
        "transfers",
        "currency",
        "obligations",
        "procedures",
        "conditions",
    )

    themes: List[LegalTheme] = []
    for theme_key in THEME_ORDER_DEFAULT:
        sections_map = store.get(theme_key) or {}
        arts = theme_articles.get(theme_key) or []
        if not sections_map and not arts:
            continue
        sections: List[LegalSection] = []
        for sec_key in section_order:
            items_map = sections_map.get(sec_key) or {}
            if not items_map:
                continue
            title = _SUBTHEME_TITLES.get(sec_key, sec_key.replace("_", " ").title())
            sections.append(
                LegalSection(
                    key=sec_key,
                    title=title,
                    items=list(items_map.values()),
                )
            )
        # sections inattendues
        for sec_key, items_map in sections_map.items():
            if sec_key in section_order or not items_map:
                continue
            sections.append(
                LegalSection(
                    key=sec_key,
                    title=_SUBTHEME_TITLES.get(sec_key, sec_key),
                    items=list(items_map.values()),
                )
            )

        # Agrégat articles depuis items
        for sec in sections:
            for it in sec.items:
                for src in it.sources or it.articles:
                    if src not in arts:
                        arts.append(src)
                # Relations : articles ↔ sources toujours alignés
                if it.sources and not it.articles:
                    it.articles = list(it.sources)
                elif it.articles and not it.sources:
                    it.sources = list(it.articles)
                if not it.legal_basis:
                    it.legal_basis = list(it.sources or it.articles)

        adv_items = [
            it
            for sec in sections
            for it in sec.items
            if (it.applicability or "").upper() not in _NON_ADVANTAGE_STATUS
            and (sec.key or "") not in _NON_ADVANTAGE_SECTIONS
        ]
        n_applicable = sum(
            1
            for it in adv_items
            if (it.applicability or "").upper()
            in ("APPLICABLE", "APPLICABLE_SOUS_RESERVE")
        )
        priority = _compute_theme_priority(
            theme_key,
            boosts,
            n_applicable=n_applicable,
            n_items=len(adv_items),
        )
        theme = LegalTheme(
            key=theme_key,
            title=_THEME_TITLES.get(theme_key, theme_key),
            summary="",
            sections=sections,
            articles=_dedupe_strings(arts),
            confidence="",
            priority=priority,
            question_priority=1000 - priority,
        )
        theme.summary = _build_theme_summary(theme)
        themes.append(theme)

    # Ordre métier : priorité décroissante, puis ordre catalogue
    themes.sort(
        key=lambda t: (
            -t.priority,
            THEME_ORDER_DEFAULT.index(t.key)
            if t.key in THEME_ORDER_DEFAULT
            else 99,
        )
    )
    return themes


def themes_to_business_domains(themes: Sequence[LegalTheme]) -> List[BusinessLegalDomain]:
    """Adaptateur rétrocompat : LegalTheme[] → BusinessLegalDomain[] (dérivé uniquement)."""
    out: List[BusinessLegalDomain] = []
    for theme in themes or []:
        domain = BusinessLegalDomain(
            key=theme.key,
            name=theme.title,
            summary=theme.summary or "",
            priority=int(theme.priority or 0),
            articles=list(theme.articles),
        )
        for sec in theme.sections or []:
            if sec.key in ("obligations",):
                for it in sec.items:
                    domain.obligations.append(it.title)
                    domain.obligations = _dedupe_strings(domain.obligations)
                continue
            if sec.key in ("procedures",):
                for it in sec.items:
                    domain.procedures.append(it.title)
                    domain.procedures = _dedupe_strings(domain.procedures)
                continue
            for it in sec.items:
                if (it.applicability or "").upper() in ("OBLIGATION", "PROCEDURE"):
                    if it.applicability.upper() == "OBLIGATION":
                        domain.obligations.append(it.title)
                    else:
                        domain.procedures.append(it.title)
                    continue
                adv = BusinessDomainAdvantage(
                    label=it.title,
                    status=it.applicability or "APPLICABLE",
                    description=it.description,
                    conditions=list(it.conditions),
                    exceptions=list(it.exceptions),
                    obligations=list(it.obligations),
                    procedures=list(it.procedures),
                    risks=list(it.risks),
                    articles=list(it.articles or it.sources or it.legal_basis),
                    beneficiaries=list(it.beneficiaries),
                    reason=it.reason,
                    unsatisfied=list(it.unsatisfied),
                    admin_verifications=list(it.admin_verifications),
                    motif=it.motif,
                    frequency=it.frequency,
                    duration=it.duration,
                )
                domain.advantages.append(adv)
                for c in it.conditions:
                    if c not in domain.conditions:
                        domain.conditions.append(c)
                for e in it.exceptions:
                    if e not in domain.exceptions:
                        domain.exceptions.append(e)
        domain.conditions = _dedupe_strings(domain.conditions)
        domain.exceptions = _dedupe_strings(domain.exceptions)
        domain.obligations = _dedupe_strings(domain.obligations)
        domain.procedures = _dedupe_strings(domain.procedures)
        domain.articles = _dedupe_strings(domain.articles)
        if domain.has_content:
            out.append(domain)
    return out


def build_business_domains(
    reasoning: LegalReasoning,
    *,
    source_facts: Optional[Sequence[LegalFactEntry]] = None,
    domain_views: Optional[Sequence[DomainKnowledge]] = None,
    question: Optional[str] = None,
) -> List[BusinessLegalDomain]:
    """API v1 : délègue à build_legal_themes + adaptateur."""
    themes = build_legal_themes(
        reasoning,
        source_facts=source_facts,
        domain_views=domain_views,
        question=question or getattr(reasoning, "issue", "") or "",
    )
    return themes_to_business_domains(themes)


def is_multi_business_domain(domains: Sequence[BusinessLegalDomain]) -> bool:
    return sum(1 for d in domains if d.has_content) >= 2


def is_multi_theme(themes: Sequence[LegalTheme]) -> bool:
    return sum(1 for t in themes if t.has_content) >= 2


__all__ = [
    "BUSINESS_DOMAIN_ORDER",
    "THEME_ORDER_DEFAULT",
    "BusinessDomainAdvantage",
    "BusinessLegalDomain",
    "LegalItem",
    "LegalSection",
    "LegalTheme",
    "build_business_domains",
    "build_legal_themes",
    "is_multi_business_domain",
    "is_multi_theme",
    "themes_to_business_domains",
]
