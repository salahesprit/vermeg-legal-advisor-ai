"""ProcedureFlow — procédures administratives (citoyen de première classe).

Construit uniquement à partir de faits / obligations / procédures déjà extraits.
N'invente jamais d'étapes ni d'ordre chronologique non étayé.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

_PROCEDURE_QUESTION_RE = re.compile(
    r"\b(?:"
    r"procedure|demarches?|formalites?|etapes?|workflow|pipeline|"
    r"comment\s+(?:faire|obtenir|creer|importer|declarer|transfer|benefic|deposer)|"
    r"quelles?\s+(?:sont\s+les\s+)?(?:demarches|etapes|formalites)|"
    r"dans\s+quel\s+ordre|comment\s+proceder|"
    r"demande\s+(?:d['']|de\s+)|deposer\s+(?:un\s+)?dossier|"
    r"creation\s+d['']?entreprise|"
    r"(?:transfer\w*|rapatri\w*)\s+(?:des?|les?|ses?|de)?\s*(?:benefices?|fonds?|recettes?|capitaux|devises?)|"
    r"quelles?\s+(?:regles|conditions|obligations)\s+.*?(?:transfer\w*|rapatri\w*|change)|"
    r"(?:souhaite|veut|cherche)\s+(?:les\s+|des?\s+)?(?:transferer|rapatrier)"
    r")\b",
    re.I,
)

_SEQUENTIAL_MARK_RE = re.compile(
    r"(?:"
    r"^\s*\d+\s*[\).\:\-–—]\s*"
    r"|^\s*(?:etape|phase)\s*\d+"
    r"|\b(?:puis|ensuite|apres\s+(?:avoir|quoi)|avant\s+de|finalement|en\s+premier|prealablement)\b"
    r")",
    re.I,
)

_AUTHORITY_RE = re.compile(
    r"(?:"
    r"banque\s+centrale|bct|douane|direction\s+generale|"
    r"ministere|agence\s+de\s+promotion|apia|fipa|registre\s+de\s+commerce|"
    r"cnss|administration\s+fiscale|receveur|guichet\s+unique"
    r")",
    re.I,
)

_PROCEDURE_FACT_RE = re.compile(
    r"\b(?:"
    r"procedure|demarche|formalite|dossier|depot|deposer|"
    r"autorisation|agrement|immatriculation|inscription|"
    r"domiciliation|declaration|demande|obtenir|accomplir"
    r")\b",
    re.I,
)

# Libellés umbrella injectés sans sous-actions ni base légale propre.
_GENERIC_UMBRELLA_RE = re.compile(
    r"^formalites?\s+d[' ]?importation\s+et\s+de\s+change\b|"
    r"^accomplir\s+la\s+procedure\s*:\s*formalites?\s+d[' ]?importation",
    re.I,
)

# Conditions / textes qui sont des exclusions, pas des démarches.
_EXCLUSION_CONDITION_RE = re.compile(
    r"\b(?:ne\s+beneficient\s+pas|sont\s+exclus?|exclusion|hors\s+champ|"
    r"ne\s+s[' ]applique\s+pas|sauf\s+si)\b",
    re.I,
)

# Contenu d'avantage (pas une formalité) — à ne pas transformer en étape.
_ADVANTAGE_CONTENT_RE = re.compile(
    r"\b(?:exoneration|franchise|prime|abattement|privilege\s+fiscal|"
    r"avantage\s+fiscal|reduction\s+de\s+(?:certains\s+)?droits)\b",
    re.I,
)

# Renvoi métajuridique sans action concrète pour l'usager.
_META_DECREE_RE = re.compile(
    r"fixees?\s+par\s+decret|"
    r"conditions?\s+et\s+les\s+modalites?\s+d[' ]application\s+du\s+present\s+article",
    re.I,
)

# Conditions d'éligibilité — ne deviennent JAMAIS des étapes.
_ELIGIBILITY_CONDITION_RE = re.compile(
    r"(?:"
    r"\bfrequence\b|\bune\s+fois\s+tous\s+les\b|\bune\s+seule\s+fois\b|"
    r"\bdelai\b|\bplafond\b|\bne\s+peut\s+pas\s+depasser\b|\blimite\s+a\b|"
    r"\bbeneficiaires?\b|\bsous\s+reserve\s+de\b|\bsous\s+conditions?\b|"
    r"\bconditions?\s+d[' ](?:octroi|application|eligibilite)\b|"
    r"\beligib\w*|\brealisation\s+de\s+projets?\b|"
    r"\bprojet\s+eligible\b|\binvestissement\s+eligible\b|"
    r"\bexceptions?\b|\bsauf\b|\bne\s+beneficient\s+pas\b|"
    r"\bage\s+est\s+inferieur\b|\bau\s+titre\s+de\s+l[' ]abattement\b"
    r")",
    re.I,
)

# Verbes / substantifs d'action administrative — seule source légitime d'étapes.
_ADMIN_ACTION_RE = re.compile(
    r"(?:"
    # Verbes explicites
    r"\bdeposer\b|\bdepose\b|\bpresenter\b|\bpresente\b|\bouvrir\b|\bouvre\b|"
    r"\benregistrer\b|\bimmatriculer\b|\bdeclarer\b|\bdeclare\b|"
    r"\bobtenir\b|\bdemander\b|\bsolliciter\b|\bimporter\b|\bexporter\b|"
    r"\bpayer\b|\bacquitter\b|\btransmettre\b|\bfournir\b|\bfourniture\b|"
    r"\bsoumettre\b|\baccomplir\b|\beffectuer\b|\bproceder\b|\brespecter\b|"
    r"\bdomicilier\b|\brapatrier\b|\bnotifier\b|\bsigner\b|\bconstituer\b|"
    # Substantifs de formalité (action administrative nommée)
    r"\bdepot\b|\bdemande\b|\bdeclaration\b|\bautorisation\b|\bagrement\b|"
    r"\bimmatriculation\b|\binscription\b|\bdomiciliation\b|\brapatriement\b|"
    r"\bdossier\b|\bjustificatifs?\b|\battestation\b|\bformalites?\b|"
    r"\bouverture\s+d[' ]un\s+compte\b|\bcompte\s+en\s+devises?\b|"
    r"\bcontrole\s+administratif\b|\bdelivrance\b|\binstruction\s+du\s+dossier\b"
    r")",
    re.I,
)

# Phases lexicales pour un ordre relatif (sans inventer de chronologie absente).
_PHASE_PATTERNS: Tuple[Tuple[int, re.Pattern], ...] = (
    (20, re.compile(r"justificatif|document|piece|attestation|dossier|prepar", re.I)),
    (30, re.compile(r"depot|deposer|demande|soumettre|instruction|immatriculation|"
                    r"inscription|enregistr", re.I)),
    (40, re.compile(r"import|douane|declaration\s+douaniere|formalit", re.I)),
    (50, re.compile(r"change|domiciliation|devise|bct|transfert|rapatriement|"
                    r"autorisation\s+de\s+change", re.I)),
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _label_key(text: str) -> str:
    return _normalize(re.sub(r"[^\w\s]", " ", text or ""))


def is_procedure_question(question: str) -> bool:
    """True si la question demande une procédure / des démarches."""
    return bool(_PROCEDURE_QUESTION_RE.search(_normalize(question or "")))


@dataclass
class ProcedureStep:
    """Une étape de procédure — contenu déjà présent dans les textes."""

    order: int
    title: str
    description: str = ""
    authority: str = ""
    legal_basis: List[str] = field(default_factory=list)
    mandatory: bool = True
    conditions: List[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "order": self.order,
            "title": self.title,
            "description": self.description,
            "authority": self.authority,
            "legal_basis": list(self.legal_basis),
            "mandatory": self.mandatory,
            "conditions": list(self.conditions),
            "notes": self.notes,
        }


@dataclass
class EligibilityCondition:
    """Condition juridique d'éligibilité — jamais une démarche administrative."""

    text: str
    legal_basis: List[str] = field(default_factory=list)
    kind: str = "eligibility"

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "legal_basis": list(self.legal_basis),
            "kind": self.kind,
        }


@dataclass
class ProcedureFlow:
    """Procédure administrative structurée (peut être incomplète).

    `steps` ne contient que des actions administratives ; les exigences
    juridiques sont isolées dans `conditions`.
    """

    id: str
    title: str
    summary: str = ""
    confidence: str = ""
    legal_basis: List[str] = field(default_factory=list)
    steps: List[ProcedureStep] = field(default_factory=list)
    conditions: List[EligibilityCondition] = field(default_factory=list)
    sequential: bool = False
    incomplete: bool = False

    @property
    def has_steps(self) -> bool:
        return bool(self.steps)

    @property
    def has_conditions(self) -> bool:
        return bool(self.conditions)

    @property
    def has_content(self) -> bool:
        return bool(self.steps or self.conditions)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "confidence": self.confidence,
            "legal_basis": list(self.legal_basis),
            "steps": [s.to_dict() for s in self.steps],
            "conditions": [c.to_dict() for c in self.conditions],
            "sequential": self.sequential,
            "incomplete": self.incomplete,
            "has_steps": self.has_steps,
            "has_conditions": self.has_conditions,
        }


def _flow_id(title: str, question: str) -> str:
    raw = f"{_label_key(title)}|{_label_key(question)}"
    return "proc_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def _guess_authority(text: str) -> str:
    m = _AUTHORITY_RE.search(text or "")
    if not m:
        return ""
    return m.group(0).strip()


def _extract_order_hint(text: str) -> Optional[int]:
    t = (text or "").strip()
    m = re.match(r"^\s*(\d+)\s*[\).\:\-–—]\s*", t)
    if m:
        return int(m.group(1))
    m = re.match(r"^\s*(?:etape|phase)\s*(\d+)", _normalize(t), re.I)
    if m:
        return int(m.group(1))
    return None


def _clean_step_title(text: str) -> str:
    t = re.sub(r"^\s*\d+\s*[\).\:\-–—]\s*", "", (text or "").strip())
    t = re.sub(r"^\s*(?:etape|phase)\s*\d+\s*[:.\-–—]?\s*", "", t, flags=re.I)
    # Préfixes fréquents ajoutés au rendu admin
    t = re.sub(
        r"^(?:accomplir\s+la\s+proc[ée]dure\s*:\s*|respecter\s+les\s+obligations[^:]*:\s*|"
        r"obtenir\s+l['']autorisation\s*:\s*|fournir\s+les\s+justificatifs\s*:\s*)",
        "",
        t,
        flags=re.I,
    )
    return t.strip().rstrip(".")


def _is_procedure_like(text: str, *, fact_type: str = "") -> bool:
    ft = (fact_type or "").lower()
    if ft in ("procedure", "obligation"):
        return True
    return bool(_PROCEDURE_FACT_RE.search(_normalize(text)))


@dataclass
class _RawStep:
    title: str
    description: str = ""
    authority: str = ""
    legal_basis: List[str] = field(default_factory=list)
    mandatory: bool = True
    conditions: List[str] = field(default_factory=list)
    notes: str = ""
    order_hint: Optional[int] = None
    sequential_mark: bool = False
    phase: int = 90
    is_umbrella: bool = False


@dataclass
class _RawCondition:
    text: str
    legal_basis: List[str] = field(default_factory=list)


def _phase_for(text: str) -> int:
    blob = _normalize(text or "")
    for phase, pattern in _PHASE_PATTERNS:
        if pattern.search(blob):
            return phase
    return 90


def _is_umbrella_title(title: str) -> bool:
    return bool(_GENERIC_UMBRELLA_RE.search(_normalize(title or "")))


def _is_eligibility_condition(text: str) -> bool:
    """True si le texte exprime une exigence juridique, pas une démarche."""
    norm = _normalize(text or "")
    if not norm:
        return False
    if _META_DECREE_RE.search(norm) or _EXCLUSION_CONDITION_RE.search(norm):
        return True
    return bool(_ELIGIBILITY_CONDITION_RE.search(norm))


def _is_admin_action(text: str) -> bool:
    """True seulement si le texte décrit une action administrative concrète."""
    norm = _normalize(text or "")
    if not norm or len(norm) < 4:
        return False
    # Description d'avantage sans formalité nommée → jamais une démarche
    if _ADVANTAGE_CONTENT_RE.search(norm) and not _PROCEDURE_FACT_RE.search(norm):
        return False
    return bool(_ADMIN_ACTION_RE.search(norm))


def classify_procedure_atom(text: str) -> str:
    """Classe un texte juridique : 'action', 'condition' ou 'ignore'.

    La condition est prioritaire : une exigence d'éligibilité ne peut pas
    devenir une étape, même si elle contient un mot de formalité.
    """
    norm = _normalize(text or "")
    if not norm or len(norm) < 4:
        return "ignore"
    if _is_eligibility_condition(norm):
        return "condition"
    if _is_admin_action(norm):
        return "action"
    return "ignore"


def _clean_condition_text(text: str) -> str:
    raw = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".")
    # Numérotation d'énumération héritée des extraits (« 5) … »)
    raw = re.sub(r"^\d+\s*[\)\.\:\-–—]\s*", "", raw)
    # Dédoublonner les libellés « X : X » produits en amont
    m = re.match(r"^(.{6,}?)\s*:\s*\1$", raw, re.I)
    if m:
        raw = m.group(1).strip()
    return raw


def _add_raw(
    bucket: List[_RawStep],
    seen: Set[str],
    title: str,
    *,
    description: str = "",
    sources: Optional[Sequence[str]] = None,
    conditions: Optional[Sequence[str]] = None,
    mandatory: bool = True,
    notes: str = "",
    fact_type: str = "",
    phase: Optional[int] = None,
    authority: str = "",
) -> None:
    original = (title or "").strip()
    order_hint = _extract_order_hint(original) or _extract_order_hint(description)
    sequential_mark = bool(_SEQUENTIAL_MARK_RE.search(f"{original} {description}"))
    title = _clean_step_title(original)
    if not title or len(title) < 3:
        return
    if not _is_procedure_like(title + " " + description, fact_type=fact_type):
        # Autoriser obligations admin explicites même sans mot-clé procédure
        if fact_type != "obligation":
            return
    umbrella = _is_umbrella_title(title)
    key = _label_key(title)
    explicit_authority = (authority or "").strip()
    if key in seen:
        # Fusionner bases légales — même formalité uniquement
        for raw in bucket:
            if _label_key(raw.title) == key:
                for src in sources or []:
                    if src and src not in raw.legal_basis:
                        raw.legal_basis.append(src)
                for cond in conditions or []:
                    if cond and cond not in raw.conditions:
                        raw.conditions.append(cond)
                if description and not raw.description:
                    raw.description = description
                if notes and not raw.notes:
                    raw.notes = notes
                if explicit_authority and not raw.authority:
                    raw.authority = explicit_authority
                if order_hint is not None and raw.order_hint is None:
                    raw.order_hint = order_hint
                if sequential_mark:
                    raw.sequential_mark = True
                if sources:
                    raw.is_umbrella = False
                return
        return
    seen.add(key)
    blob = f"{title} {description}"
    resolved_phase = phase if phase is not None else _phase_for(blob)
    bucket.append(
        _RawStep(
            title=title,
            description=(description or "").strip(),
            authority=explicit_authority or _guess_authority(blob),
            legal_basis=[s for s in (sources or []) if s],
            mandatory=mandatory,
            conditions=[c for c in (conditions or []) if c],
            notes=notes or "",
            order_hint=order_hint,
            sequential_mark=sequential_mark,
            phase=resolved_phase,
            is_umbrella=umbrella and not bool(sources),
        )
    )


def _add_condition(
    conds: List[_RawCondition],
    cond_seen: Set[str],
    text: str,
    *,
    sources: Optional[Sequence[str]] = None,
) -> None:
    cleaned = _clean_condition_text(text)
    if not cleaned or len(cleaned) < 4:
        return
    key = _label_key(cleaned)
    if not key:
        return
    if key in cond_seen:
        for cond in conds:
            if _label_key(cond.text) == key:
                for src in sources or []:
                    if src and src not in cond.legal_basis:
                        cond.legal_basis.append(src)
                return
        return
    cond_seen.add(key)
    conds.append(
        _RawCondition(text=cleaned, legal_basis=[s for s in (sources or []) if s])
    )


def _route_atom(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    text: str,
    *,
    sources: Optional[Sequence[str]] = None,
    notes: str = "",
) -> None:
    """Oriente un texte juridique vers les étapes OU les conditions.

    Une condition d'éligibilité n'est jamais convertie en démarche.
    """
    kind = classify_procedure_atom(text)
    if kind == "condition":
        _add_condition(conds, cond_seen, text, sources=sources)
        return
    if kind != "action":
        return
    title = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".")
    _add_raw(
        bucket,
        seen,
        title,
        sources=list(sources or []),
        notes=notes,
        mandatory=True,
        fact_type="procedure",
        phase=_phase_for(title),
    )


def _collect_from_facts(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    facts: Optional[Sequence[Any]],
) -> None:
    for entry in facts or []:
        if entry is None:
            continue
        fact_type = (getattr(entry, "fact_type", None) or "").lower()
        if fact_type not in ("procedure", "obligation", ""):
            # Accepter beneficiary-less obligations typées autrement si texte procédural
            if fact_type in ("advantage", "condition", "restriction", "loss_of_benefits"):
                if fact_type != "restriction":
                    continue
        label = (getattr(entry, "label", None) or getattr(entry, "text", None) or "").strip()
        desc = (getattr(entry, "description", None) or "").strip()
        if not label:
            continue
        if fact_type in ("", "other") and not _is_procedure_like(label + " " + desc, fact_type="procedure"):
            continue
        if fact_type == "restriction" and not _is_procedure_like(label, fact_type="procedure"):
            continue
        sources = list(getattr(entry, "sources", None) or [])
        # Un fait typé « obligation » dont le libellé est une exigence juridique
        # reste une condition : jamais une démarche.
        if _extract_order_hint(label) is None and _is_eligibility_condition(label):
            _add_condition(conds, cond_seen, label, sources=sources)
            continue
        _add_raw(
            bucket,
            seen,
            label,
            description=desc if desc.casefold() != label.casefold() else "",
            sources=sources,
            conditions=list(getattr(entry, "conditions", None) or []),
            mandatory=True,
            fact_type=fact_type or "obligation",
        )


def _collect_atoms_from_facts(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    facts: Optional[Sequence[Any]],
) -> None:
    """Répartit conditions / vérifications des faits entre étapes et conditions."""
    for entry in facts or []:
        if entry is None:
            continue
        sources = list(getattr(entry, "sources", None) or [])
        for cond in list(getattr(entry, "conditions", None) or []):
            _route_atom(bucket, seen, conds, cond_seen, str(cond), sources=sources)
        for item in list(getattr(entry, "unsatisfied_conditions", None) or []):
            _route_atom(bucket, seen, conds, cond_seen, str(item), sources=sources)
        for item in list(getattr(entry, "admin_verifications", None) or []):
            _route_atom(bucket, seen, conds, cond_seen, str(item), sources=sources)
        for item in list(getattr(entry, "exceptions", None) or []):
            _add_condition(conds, cond_seen, str(item), sources=sources)


def _collect_from_legal_item(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    item: Any,
    *,
    section_key: str = "",
) -> None:
    if item is None:
        return
    title = (getattr(item, "title", None) or "").strip()
    status = (getattr(item, "applicability", None) or "").upper()
    sources = list(getattr(item, "articles", None) or []) + list(
        getattr(item, "legal_basis", None) or []
    ) + list(getattr(item, "sources", None) or [])
    sources = [s for s in sources if s]

    is_procedure_section = section_key in ("procedures", "obligations") or status in (
        "PROCEDURE",
        "OBLIGATION",
    )
    if is_procedure_section and title and not _is_umbrella_title(title):
        if _is_eligibility_condition(title):
            _add_condition(conds, cond_seen, title, sources=sources)
        else:
            fact_type = (
                "procedure"
                if section_key == "procedures" or status == "PROCEDURE"
                else "obligation"
            )
            _add_raw(
                bucket,
                seen,
                title,
                description=(getattr(item, "description", None) or "").strip(),
                sources=sources,
                conditions=list(getattr(item, "conditions", None) or []),
                mandatory=True,
                fact_type=fact_type,
                notes=(getattr(item, "duration", None) or "").strip(),
            )

    for proc in getattr(item, "procedures", None) or []:
        _route_atom(bucket, seen, conds, cond_seen, str(proc), sources=sources)
    for ob in getattr(item, "obligations", None) or []:
        _route_atom(bucket, seen, conds, cond_seen, str(ob), sources=sources)
    for admin in getattr(item, "admin_verifications", None) or []:
        _route_atom(bucket, seen, conds, cond_seen, str(admin), sources=sources)
    for cond in getattr(item, "conditions", None) or []:
        _route_atom(bucket, seen, conds, cond_seen, str(cond), sources=sources)
    for exc in getattr(item, "exceptions", None) or []:
        _add_condition(conds, cond_seen, str(exc), sources=sources)


def _collect_from_themes(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    themes: Optional[Sequence[Any]],
) -> None:
    for theme in themes or []:
        for sec in getattr(theme, "sections", None) or []:
            sec_key = (getattr(sec, "key", None) or "").lower()
            for item in getattr(sec, "items", None) or []:
                _collect_from_legal_item(
                    bucket, seen, conds, cond_seen, item, section_key=sec_key
                )


def _sources_for_label(
    label: str,
    source_facts: Optional[Sequence[Any]],
) -> List[str]:
    """Retrouve les citations d'un fait source dont le libellé recoupe le label."""
    key = _label_key(label)
    if not key:
        return []
    found: List[str] = []
    for entry in source_facts or []:
        entry_label = (
            getattr(entry, "label", None) or getattr(entry, "text", None) or ""
        )
        entry_key = _label_key(entry_label)
        if not entry_key:
            continue
        if key in entry_key or entry_key in key or key[:40] in entry_key:
            for src in getattr(entry, "sources", None) or []:
                if src and src not in found:
                    found.append(src)
    return found


def _collect_from_report_advantages(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    report: Any,
    *,
    source_facts: Optional[Sequence[Any]] = None,
) -> None:
    if report is None:
        return
    for group_name in (
        "applicable_advantages",
        "reserved_advantages",
        "conditional_advantages",
    ):
        for adv in getattr(report, group_name, None) or []:
            sources = list(getattr(adv, "sources", None) or []) + list(
                getattr(adv, "articles", None) or []
            )
            if not sources:
                sources = _sources_for_label(
                    getattr(adv, "label", "") or "", source_facts
                )
            for cond in getattr(adv, "conditions", None) or []:
                _route_atom(bucket, seen, conds, cond_seen, str(cond), sources=sources)
            for admin in getattr(adv, "admin_verifications", None) or []:
                _route_atom(bucket, seen, conds, cond_seen, str(admin), sources=sources)
            for unsat in getattr(adv, "unsatisfied", None) or []:
                _route_atom(bucket, seen, conds, cond_seen, str(unsat), sources=sources)
            for exc in getattr(adv, "exceptions", None) or []:
                _add_condition(conds, cond_seen, str(exc), sources=sources)
            freq = (getattr(adv, "frequency", None) or "").strip()
            if freq:
                _add_condition(
                    conds,
                    cond_seen,
                    freq if re.match(r"(?i)^fr[ée]quence\b", freq) else f"Fréquence : {freq}",
                    sources=sources,
                )


def _collect_from_exchange(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    exchange: Any,
) -> None:
    if not exchange or not getattr(exchange, "active", False):
        return
    evidence_by_label: Dict[str, List[str]] = {}
    for ev in getattr(exchange, "evidence", None) or []:
        supports = (getattr(ev, "supports", None) or "").strip()
        citation = (getattr(ev, "citation", None) or "").strip()
        if supports and citation:
            evidence_by_label.setdefault(_label_key(supports), []).append(citation)

    for proc in getattr(exchange, "procedures", None) or []:
        sources = evidence_by_label.get(_label_key(str(proc)), [])
        _route_atom(bucket, seen, conds, cond_seen, str(proc), sources=sources)
    for auth in getattr(exchange, "authorizations", None) or []:
        sources = evidence_by_label.get(_label_key(str(auth)), [])
        _add_raw(
            bucket,
            seen,
            f"Obtenir l'autorisation : {auth}",
            sources=sources,
            mandatory=True,
            fact_type="procedure",
        )
    for doc in getattr(exchange, "documents", None) or []:
        sources = evidence_by_label.get(_label_key(str(doc)), [])
        _add_raw(
            bucket,
            seen,
            f"Fournir les justificatifs : {doc}",
            sources=sources,
            mandatory=True,
            fact_type="obligation",
        )
    for ob in getattr(exchange, "obligations", None) or []:
        sources = evidence_by_label.get(_label_key(str(ob)), [])
        _route_atom(bucket, seen, conds, cond_seen, str(ob), sources=sources)


def _collect_from_report_admin(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    report: Any,
) -> None:
    if report is None:
        return
    for ob in getattr(report, "administrative_obligations", None) or []:
        text = str(ob)
        # Déplier « Accomplir la procédure : X » si X n'est pas un umbrella
        m = re.match(
            r"^(?:Accomplir\s+la\s+proc[ée]dure|Respecter\s+les\s+obligations[^:]*)\s*:\s*(.+)$",
            text,
            re.I,
        )
        payload = m.group(1).strip() if m else text
        if _is_umbrella_title(payload) or _is_umbrella_title(text):
            continue
        _route_atom(bucket, seen, conds, cond_seen, payload if m else text)
    for req in getattr(report, "administrative_requirements", None) or []:
        if _is_umbrella_title(str(req)):
            continue
        _route_atom(bucket, seen, conds, cond_seen, str(req))


def _collect_from_domain_views(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    domain_views: Optional[Sequence[Any]],
) -> None:
    for view in domain_views or []:
        _collect_from_facts(bucket, seen, conds, cond_seen, getattr(view, "obligations", None))
        _collect_atoms_from_facts(
            bucket, seen, conds, cond_seen, getattr(view, "obligations", None)
        )
        _collect_atoms_from_facts(
            bucket, seen, conds, cond_seen, getattr(view, "conditions", None)
        )
        _collect_atoms_from_facts(
            bucket, seen, conds, cond_seen, getattr(view, "advantages", None)
        )


def _collect_from_procedure_payloads(
    bucket: List[_RawStep],
    seen: Set[str],
    conds: List[_RawCondition],
    cond_seen: Set[str],
    payloads: Optional[Sequence[Any]],
) -> None:
    """Map ProcedurePayload → raw steps / conditions (no Qdrant keys here)."""
    for payload in payloads or []:
        if payload is None:
            continue
        basis = list(getattr(payload, "legal_basis", None) or [])
        condition = str(getattr(payload, "condition", None) or "").strip()
        if condition:
            _add_condition(conds, cond_seen, condition, sources=basis)

        if not getattr(payload, "has_administrative_step", lambda: False)():
            # Condition-only payload: already recorded above.
            continue

        title = ""
        if hasattr(payload, "display_title"):
            title = str(payload.display_title() or "").strip()
        if not title:
            title = str(
                getattr(payload, "procedure_step", None)
                or getattr(payload, "administrative_action", None)
                or ""
            ).strip()
        if not title:
            continue

        notes = ""
        if hasattr(payload, "notes"):
            notes = str(payload.notes() or "").strip()

        step_conditions: List[str] = []
        if condition:
            step_conditions.append(condition)

        _add_raw(
            bucket,
            seen,
            title,
            sources=basis,
            conditions=step_conditions,
            notes=notes,
            fact_type="procedure",
            authority=str(getattr(payload, "authority", None) or ""),
        )


def _drop_umbrella_if_specific(raws: List[_RawStep]) -> List[_RawStep]:
    """Supprime les titres génériques lorsqu'au moins une étape précise existe."""
    specific = [r for r in raws if not r.is_umbrella]
    if specific:
        return specific
    return list(raws)


def _order_raw_steps(raws: List[_RawStep]) -> Tuple[List[_RawStep], bool, bool]:
    """Ordonne les étapes. sequential=True seulement si indices/marqueurs présents."""
    if not raws:
        return [], False, False

    raws = _drop_umbrella_if_specific(raws)
    hinted = [r for r in raws if r.order_hint is not None]
    sequential = False
    incomplete = False

    if len(hinted) >= 2:
        sequential = True
        hinted_sorted = sorted(hinted, key=lambda r: (r.order_hint or 0, r.phase, r.title))
        rest = sorted(
            [r for r in raws if r.order_hint is None],
            key=lambda r: (r.phase, r.title),
        )
        if rest:
            incomplete = True
        ordered = hinted_sorted + rest
    elif sum(1 for r in raws if r.sequential_mark) >= 2:
        # Marqueurs lexicaux sans numéros : conserver l'ordre d'extraction, signaler incomplet
        sequential = False
        incomplete = True
        ordered = list(raws)
    else:
        # Ordre relatif par phase lexicale (éligibilité → documents → dépôt → import → change).
        # Ce n'est PAS une chronologie explicitée par les textes → sequential reste False.
        phase_ordered = sorted(raws, key=lambda r: (r.phase, r.title))
        sequential = False
        incomplete = True
        ordered = phase_ordered

    return ordered, sequential, incomplete


def _build_title(question: str) -> str:
    q = (question or "").strip()
    if not q:
        return "Démarches administratives"
    # Nettoyage des flags internes éventuels
    q = re.sub(r"__\w+__\s*:\s*\S+", "", q).strip()
    q_short = re.sub(r"\s+", " ", q)
    if len(q_short) > 90:
        q_short = q_short[:87].rsplit(" ", 1)[0] + "…"
    return f"Démarches : {q_short}"


def _build_summary(
    steps: Sequence[ProcedureStep],
    *,
    sequential: bool,
    incomplete: bool,
    condition_count: int = 0,
) -> str:
    n = len(steps)
    if n == 0:
        if condition_count:
            plural_c = "s" if condition_count > 1 else ""
            return (
                "Aucune démarche administrative explicite n'est décrite dans les textes "
                f"consultés ; {condition_count} condition{plural_c} d'éligibilité "
                f"{'sont' if condition_count > 1 else 'est'} identifiée{plural_c}."
            )
        return "Aucune étape de procédure n'a pu être établie à partir des textes consultés."
    if sequential and not incomplete:
        return (
            f"Les textes permettent d'identifier {n} étape{'s' if n > 1 else ''} "
            "dans un ordre procédural."
        )
    if sequential and incomplete:
        return (
            f"Les textes permettent d'identifier {n} étape{'s' if n > 1 else ''}, "
            "dont une partie seulement est ordonnée explicitement."
        )
    plural = "s" if n > 1 else ""
    return (
        f"Les textes permettent d'identifier {n} formalité{plural} "
        f"ou obligation{plural} administrative{plural}, "
        "sans ordre chronologique explicite."
    )


def build_procedure_flow(
    question: str,
    *,
    reasoning: Any = None,
    report: Any = None,
    source_facts: Optional[Sequence[Any]] = None,
    domain_views: Optional[Sequence[Any]] = None,
    regulatory_obligations: Optional[Sequence[Any]] = None,
    ancillary_obligations: Optional[Sequence[Any]] = None,
    procedure_payloads: Optional[Sequence[Any]] = None,
    force: bool = False,
    speech_act: Optional[str] = None,
) -> Optional[ProcedureFlow]:
    """Construit un ProcedureFlow si la question est procédurale.

    Gate uses speech_act and/or original question form (Architecture I22).
    Never rely on avantages-rewritten search strings.
    """
    if not force:
        if speech_act == "procedure":
            pass
        elif speech_act and speech_act != "procedure":
            return None
        elif not is_procedure_question(question):
            return None

    raws: List[_RawStep] = []
    seen: Set[str] = set()
    conds: List[_RawCondition] = []
    cond_seen: Set[str] = set()

    # 0. Transport structuré (ProcedurePayload) — avant legacy, jamais exclusif
    _collect_from_procedure_payloads(raws, seen, conds, cond_seen, procedure_payloads)

    # 1. Procédures / obligations déjà typées (legacy — toujours exécuté)
    _collect_from_exchange(
        raws,
        seen,
        conds,
        cond_seen,
        getattr(reasoning, "exchange_reasoning", None) if reasoning else None,
    )
    _collect_from_domain_views(raws, seen, conds, cond_seen, domain_views)
    _collect_from_facts(raws, seen, conds, cond_seen, regulatory_obligations)
    _collect_from_facts(raws, seen, conds, cond_seen, ancillary_obligations)
    _collect_from_facts(raws, seen, conds, cond_seen, source_facts)

    # 2. Répartition action / condition depuis les textes (jamais d'invention)
    _collect_atoms_from_facts(raws, seen, conds, cond_seen, source_facts)
    _collect_atoms_from_facts(raws, seen, conds, cond_seen, regulatory_obligations)
    _collect_atoms_from_facts(raws, seen, conds, cond_seen, ancillary_obligations)
    if reasoning is not None:
        for cond in getattr(reasoning, "conditions", None) or []:
            _route_atom(raws, seen, conds, cond_seen, str(cond))
    _collect_from_report_advantages(
        raws, seen, conds, cond_seen, report, source_facts=source_facts
    )
    _collect_from_themes(
        raws, seen, conds, cond_seen, getattr(report, "themes", None) if report else None
    )
    _collect_from_report_admin(raws, seen, conds, cond_seen, report)

    ordered, sequential, incomplete = _order_raw_steps(raws)
    steps: List[ProcedureStep] = []
    all_basis: List[str] = []
    for i, raw in enumerate(ordered, start=1):
        order = raw.order_hint if (sequential and raw.order_hint is not None) else i
        steps.append(
            ProcedureStep(
                order=int(order),
                title=raw.title,
                description=raw.description,
                authority=raw.authority,
                legal_basis=list(raw.legal_basis),
                mandatory=raw.mandatory,
                conditions=list(raw.conditions),
                notes=raw.notes,
            )
        )
        for src in raw.legal_basis:
            if src not in all_basis:
                all_basis.append(src)

    conditions = [
        EligibilityCondition(text=c.text, legal_basis=list(c.legal_basis)) for c in conds
    ]
    for cond in conds:
        for src in cond.legal_basis:
            if src not in all_basis:
                all_basis.append(src)

    if reasoning is not None:
        for src in getattr(reasoning, "applicable_texts", None) or []:
            if src and src not in all_basis:
                all_basis.append(src)

    if not steps:
        incomplete = True
        confidence = "Faible"
    elif sequential and not incomplete:
        confidence = "Élevé"
    elif sequential:
        confidence = "Moyen"
    else:
        confidence = "Moyen" if len(steps) >= 2 else "Faible"

    title = _build_title(question)
    flow = ProcedureFlow(
        id=_flow_id(title, question),
        title=title,
        summary=_build_summary(
            steps,
            sequential=sequential,
            incomplete=incomplete,
            condition_count=len(conditions),
        ),
        confidence=confidence,
        legal_basis=all_basis[:12],
        steps=steps,
        conditions=conditions,
        sequential=sequential,
        incomplete=incomplete or not steps,
    )
    return flow


def attach_procedure_flow(
    reasoning: Any,
    *,
    question: str = "",
    source_facts: Optional[Sequence[Any]] = None,
    domain_views: Optional[Sequence[Any]] = None,
    regulatory_obligations: Optional[Sequence[Any]] = None,
    ancillary_obligations: Optional[Sequence[Any]] = None,
    procedure_payloads: Optional[Sequence[Any]] = None,
    speech_act: Optional[str] = None,
) -> Any:
    """Attache procedure_flow sur reasoning (+ legal_report si présent)."""
    q = question or getattr(reasoning, "issue", "") or ""
    report = getattr(reasoning, "legal_report", None)
    flow = build_procedure_flow(
        q,
        reasoning=reasoning,
        report=report,
        source_facts=source_facts,
        domain_views=domain_views,
        regulatory_obligations=regulatory_obligations,
        ancillary_obligations=ancillary_obligations,
        procedure_payloads=procedure_payloads,
        speech_act=speech_act or getattr(reasoning, "speech_act", None),
    )
    reasoning.procedure_flow = flow
    if report is not None:
        report.procedure_flow = flow
    return reasoning


__all__ = [
    "EligibilityCondition",
    "ProcedureFlow",
    "ProcedureStep",
    "attach_procedure_flow",
    "build_procedure_flow",
    "classify_procedure_atom",
    "is_procedure_question",
]
