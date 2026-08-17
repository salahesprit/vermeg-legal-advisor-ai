"""LegalReportBuilder — synthèse juridique unique sans redondance.

Pipeline :
  LegalReasoning → LegalReportBuilder → LegalReport → Renderer

Règle : une information = une seule apparition.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from investment_engine.agents.base import (
    LegalEvidence,
    LegalFactEntry,
    LegalReasoning,
)
from investment_engine.agents.legal_reasoning_rules import dedupe_strings

# Faits affichés au demandeur (ordre fixe) — le reste reste interne au moteur
_USER_DOSSIER_SPECS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("tre", "Statut TRE", ("tre", "statut tre", "résidant à l'étranger", "residant a l'etranger")),
    ("company_creation", "Création d'entreprise", ("création d'entreprise", "creation d'entreprise", "créer une entreprise")),
    ("industry_project", "Projet industriel", ("projet industriel", "entreprise industrielle", "activité industrielle")),
    ("investment", "Projet d'investissement", ("projet d'investissement", "investissement")),
    ("regional_development_zone", "Implantation en ZDR", ("zdr", "zone de développement régional", "developpement regional")),
    ("import_equipment", "Importation d'équipements", ("importation", "importation d'équipement", "acquisition / importation", "équipement")),
    ("own_foreign_currency", "Financement en devises", ("devises propres", "financement en devises", "financer en devises")),
    ("tourism_project", "Projet touristique", ("projet touristique", "activité touristique")),
    ("export", "Activité exportatrice", ("exportatrice", "activité exportatrice")),
    ("sme", "Statut PME", ("statut pme", "pme")),
    ("startup", "Statut startup", ("startup",)),
    ("study_project", "Projet d'études", ("étude éligible", "projet d'études", "etude eligible")),
)

# Libellés techniques masqués dans le dossier affiché
_HIDDEN_DOSSIER_PATTERNS: Tuple[str, ...] = (
    r"opérations de change",
    r"operations de change",
    r"opérations douanières",
    r"operations douanieres",
    r"dimension fiscale",
    r"activité économique",
    r"activite economique",
    r"projet d'affaires",
    r"code des changes",
    r"opérations en devises",
    r"operations en devises",
    r"personne physique",
    r"\btva\b",
    r"opérations soumises",
)

_CONDITION_FACT_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"projet\s+d['']?investissement", "investment"),
    (r"investissement\s+[eé]ligible", "investment"),
    (r"zone\s+de\s+d[eé]veloppement\s+r[eé]gional|\bzdr\b", "regional_development_zone"),
    (r"implantation\s+en\s+zone", "regional_development_zone"),
    (r"[eé]quipement", "equipment_purchase"),
    (r"import", "import_activity"),
    (r"export", "export"),
    (r"[eé]tude", "study_project"),
    (r"valeur\s+ajout", "value_added_growth"),
    (r"tourist", "tourism_project"),
    (r"\bpme\b", "sme"),
    (r"cr[ée]ation.*entreprise", "company_creation"),
    (r"activit[eé]\s+[eé]conomique", "economic_activity"),
)

# Textes = fondement juridique (pas condition restante)
_LEGAL_BASIS_TEXT_PATTERNS: Tuple[str, ...] = (
    r"dispositions?\s+de\s+la\s+loi",
    r"loi\s+n[°o]",
    r"loi\s+\d{4}",
    r"d[ée]cret\s+n",
    r"conform[ée]ment\s+aux?\s+textes",
    r"au\s+sens\s+de\s+la\s+loi",
    r"textes?\s+consult",
    r"cadre\s+juridique",
    r"base\s+l[ée]gale",
    r"article\s+\d",
    r"loi\s+de\s+finances",
    r"code\s+des\s+changes\s*[—\-–]",
)

# Textes = obligation administrative (pas condition substantive)
_ADMIN_OBLIGATION_PATTERNS: Tuple[str, ...] = (
    r"modalit",
    r"justificatif",
    r"agrément",
    r"agrement",
    r"autorisation",
    r"[eé]ligibilit",
    r"instruction\s+du\s+dossier",
    r"v[ée]rification\s+administrative",
    r"documents?\s+requis",
    r"d[ée]claration",
    r"respecter\s+les\s+obligations",
    r"obligations?\s+(?:du\s+)?code\s+des\s+changes",
    r"formalit",
)

_ADVANTAGE_MOTIF_KEYS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("developpement regional", ("investment", "regional_development_zone", "import_equipment")),
    ("zdr", ("investment", "regional_development_zone")),
    ("equipement", ("investment", "import_equipment")),
    ("import", ("investment", "import_equipment")),
    ("etude", ("study_project",)),
    ("valeur ajout", ("value_added_growth",)),
    ("tourist", ("tourism_project",)),
    ("pme", ("sme", "company_creation")),
    ("export", ("export",)),
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _strip_check_prefix(line: str) -> str:
    return re.sub(r"^[✓≈→]\s*", "", (line or "").strip())


def _is_hidden_dossier_fact(label: str) -> bool:
    ln = _normalize(label)
    return any(re.search(p, ln) for p in _HIDDEN_DOSSIER_PATTERNS)


def _build_user_dossier(raw_facts: List[str]) -> List[str]:
    """Filtre et reformule le dossier pour l'affichage utilisateur."""
    matched: Set[str] = set()
    out: List[str] = []

    for _key, display, patterns in _USER_DOSSIER_SPECS:
        if _key in matched:
            continue
        for fact in raw_facts:
            label = _strip_check_prefix(fact)
            if _is_hidden_dossier_fact(label):
                continue
            ln = _normalize(label)
            if any(re.search(re.escape(_normalize(p)), ln) or _normalize(p) in ln for p in patterns):
                matched.add(_key)
                out.append(f"✓ {display}")
                break

    return out


def _parse_citation(cite: str) -> Optional[Tuple[str, str]]:
    """Extrait (nom du texte, numéro d'article) depuis une citation."""
    text = (cite or "").strip()
    if not text:
        return None

    # Loi de finances 2020 — art. 43
    m = re.match(
        r"^(.+?)\s*[—\-–]\s*art(?:icle)?\.?\s*(.+)$",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip(), m.group(2).strip().rstrip(".")

    # LF2020 art 43 / Loi de finances 2020 art.43
    m = re.match(
        r"^(?:LF\s*(\d{4})|Loi de finances\s+(\d{4}))\s*[,;]?\s*art(?:icle)?\.?\s*(.+)$",
        text,
        re.IGNORECASE,
    )
    if m:
        year = m.group(1) or m.group(2)
        return f"Loi de finances {year}", m.group(3).strip().rstrip(".")

    # Décret n°2017-389 art 3
    m = re.match(
        r"^(D[ée]cret\s+n[°o]?\s*[\d\-]+)\s*[,;]?\s*art(?:icle)?\.?\s*(.+)$",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip(), m.group(2).strip().rstrip(".")

    return None


def _format_article_list(articles: List[str]) -> str:
    """Formate une liste d'articles en français juridique."""
    cleaned = dedupe_strings([a.strip().rstrip(".") for a in articles if a.strip()])
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        art = cleaned[0]
        return f"article {art}" if not art.lower().startswith("art") else art
    if len(cleaned) == 2:
        return f"articles {cleaned[0]} et {cleaned[1]}"
    return f"articles {', '.join(cleaned[:-1])} et {cleaned[-1]}"


def _group_legal_basis(citations: List[str]) -> List[str]:
    """Regroupe les citations par texte : « Loi de finances 2020 : articles 43 et 44 »."""
    groups: Dict[str, Tuple[str, List[str]]] = {}
    order: List[str] = []

    for cite in citations or []:
        parsed = _parse_citation(cite)
        if parsed:
            law, art = parsed
            law_key = law.casefold()
            if law_key not in groups:
                groups[law_key] = (law, [])
                order.append(law_key)
            groups[law_key][1].append(art)
        else:
            key = cite.casefold()
            if key not in groups:
                groups[key] = (cite, [])
                order.append(key)

    lines: List[str] = []
    for law_key in order:
        display_law, arts = groups[law_key]
        if arts:
            lines.append(f"• {display_law} : {_format_article_list(arts)}")
        else:
            lines.append(f"• {display_law}")
    return lines


def _is_legal_basis_text(text: str) -> bool:
    ln = _normalize(text)
    return any(re.search(p, ln) for p in _LEGAL_BASIS_TEXT_PATTERNS)


def _is_admin_obligation_text(text: str) -> bool:
    ln = _normalize(text)
    return any(re.search(p, ln) for p in _ADMIN_OBLIGATION_PATTERNS)


def _condition_satisfied_by_dossier(condition: str, established_labels: Set[str]) -> bool:
    cn = _normalize(condition)
    for pattern, _key in _CONDITION_FACT_PATTERNS:
        if re.search(pattern, cn):
            for est in established_labels:
                if re.search(pattern, _normalize(est)):
                    return True
                en = _normalize(est)
                if "investissement" in cn and "investissement" in en:
                    return True
                if "zdr" in cn or "developpement regional" in cn:
                    if "zdr" in en or "developpement regional" in en:
                        return True
                if "equipement" in cn and "equipement" in en:
                    return True
                if "import" in cn and "import" in en:
                    return True
    return False


def _describe_situation(dossier: List[str]) -> str:
    """Phrase de situation pour la synthèse exécutive."""
    labels = [_strip_check_prefix(d) for d in dossier]
    ln_join = _normalize(" ".join(labels))

    parts: List[str] = []
    if "tre" in ln_join or "statut tre" in ln_join:
        parts.append("TRE")

    if "création d'entreprise" in ln_join or "creation d'entreprise" in ln_join:
        if "projet industriel" in ln_join or "industriel" in ln_join:
            parts.append("créant une entreprise industrielle")
        else:
            parts.append("créant une entreprise")

    if "implantation en zdr" in ln_join or "zdr" in ln_join:
        parts.append("en zone de développement régional")

    if "importation" in ln_join or "équipement" in ln_join:
        parts.append("avec importation d'équipements")

    if "financement en devises" in ln_join or "devises" in ln_join:
        parts.append("financés en devises propres")

    if not parts:
        return "décrite dans votre question"
    if len(parts) == 1:
        return parts[0]
    return " ".join(parts[:1]) + " " + " ".join(parts[1:])


_FREQUENCY_RE = re.compile(
    r"une\s+fois\s+tous\s+les\s+(\w+\s+)?(?:ans|mois)|"
    r"tous\s+les\s+\d+\s+ans|"
    r"fr[ée]quence|"
    r"dans\s+un\s+d[ée]lai\s+de",
    re.I,
)

_DURATION_RE = re.compile(
    r"pendant\s+\d+\s+ans|dur[ée]e\s+de\s+\d+|pour\s+une\s+dur[ée]e|"
    r"valable\s+(?:pendant|pour)",
    re.I,
)


def _label_key(text: str) -> str:
    raw = (text or "").strip()
    if " : " in raw:
        raw = raw.split(" : ", 1)[0].strip()
    return _normalize(raw)


def _extract_frequency(text: str) -> str:
    m = _FREQUENCY_RE.search(text or "")
    if not m:
        return ""
    # Prefer a clean span around the match
    span = m.group(0).strip()
    # Expand to full clause when "une fois tous les dix ans" style
    full = re.search(
        r"une\s+fois\s+tous\s+les\s+(?:\w+\s+)?(?:dix\s+)?ans|"
        r"une\s+fois\s+tous\s+les\s+\d+\s+ans|"
        r"tous\s+les\s+\d+\s+ans",
        text or "",
        re.I,
    )
    return (full.group(0) if full else span).strip()


def _extract_duration(text: str) -> str:
    m = _DURATION_RE.search(text or "")
    return m.group(0).strip() if m else ""


def _index_source_facts(
    facts: Optional[List[LegalFactEntry]],
) -> Dict[str, LegalFactEntry]:
    index: Dict[str, LegalFactEntry] = {}
    for entry in facts or []:
        if not entry:
            continue
        for candidate in (entry.label, entry.text):
            key = _label_key(candidate or "")
            if key and key not in index:
                index[key] = entry
    return index


def _enrich_report_advantage_from_fact(
    adv: ReportAdvantage,
    fact: Optional[LegalFactEntry],
    *,
    extra_sources: Optional[List[str]] = None,
    extra_conditions: Optional[List[str]] = None,
) -> ReportAdvantage:
    """Complète une ReportAdvantage depuis un LegalFactEntry source."""
    if fact is None:
        if extra_sources:
            for src in extra_sources:
                if src and src not in adv.sources:
                    adv.sources.append(src)
        return adv

    desc = (fact.description or "").strip()
    label = (fact.label or adv.label or "").strip()
    if desc and desc.casefold() != label.casefold():
        adv.description = desc
    elif " : " in (fact.text or "") and fact.label:
        _, _, right = fact.text.partition(" : ")
        if right.strip() and right.strip().casefold() != label.casefold():
            adv.description = right.strip()

    for ben in fact.beneficiaries or []:
        if ben and ben not in adv.beneficiaries:
            adv.beneficiaries.append(ben)
    for cond in list(fact.conditions or []) + list(extra_conditions or []):
        if cond and cond not in adv.conditions and not cond.casefold().startswith("le bénéfice"):
            adv.conditions.append(cond)
    for exc in fact.exceptions or []:
        if exc and exc not in adv.exceptions:
            adv.exceptions.append(exc)
    for src in list(fact.sources or []) + list(extra_sources or []):
        if src and src not in adv.sources:
            adv.sources.append(src)

    blob = " ".join(
        part for part in (fact.text, fact.description, " ".join(fact.conditions or [])) if part
    )
    if not adv.frequency:
        adv.frequency = _extract_frequency(blob)
    if not adv.duration:
        adv.duration = _extract_duration(blob)
    if adv.frequency and adv.frequency not in adv.conditions:
        # Keep frequency visible as structured field; also mirror in conditions for legacy
        pass
    return adv


def _dossier_has_project(dossier: List[str]) -> bool:
    blob = _normalize(" ".join(_strip_check_prefix(d) for d in dossier))
    return bool(
        re.search(
            r"projet\s+d['']?investissement|cr[ée]ation\s+d['']?entreprise|"
            r"projet\s+industriel|projet\s+touristique|implantation\s+en\s+zdr|"
            r"projet\s+d['']?[ée]tudes",
            blob,
        )
    )


def _dossier_is_tre(dossier: List[str]) -> bool:
    blob = _normalize(" ".join(_strip_check_prefix(d) for d in dossier))
    return "tre" in blob or "residant a l etranger" in blob or "statut tre" in blob


def _build_executive_narrative(report: "LegalReport") -> str:
    """Résumé exécutif en prose — 3 à 5 phrases, adapté au contexte."""
    situation = _describe_situation(report.legal_case_summary)
    applicable = [
        (a.description or a.label) for a in report.applicable_advantages if a.has_substantive_fact or a.label
    ]
    # Prefer short labels for narrative listing
    applicable_labels = [a.label for a in report.applicable_advantages]
    reserved = [a.label for a in report.reserved_advantages]
    conditional = [a.label for a in report.conditional_advantages]

    sentences: List[str] = []
    has_project = _dossier_has_project(report.legal_case_summary)
    is_tre = _dossier_is_tre(report.legal_case_summary)

    if is_tre and not has_project:
        opener = (
            "En tant que Tunisien Résidant à l'Étranger, les textes consultés "
            "prévoient plusieurs avantages pouvant vous être applicables sous certaines conditions"
        )
        if applicable_labels:
            if len(applicable_labels) == 1:
                sentences.append(f"{opener}, notamment *{applicable_labels[0]}*.")
            else:
                listed = ", ".join(f"*{l}*" for l in applicable_labels[:3])
                sentences.append(f"{opener}, notamment {listed}.")
        elif reserved or conditional:
            listed = ", ".join(f"*{l}*" for l in (conditional or reserved)[:3])
            sentences.append(
                f"{opener}, notamment {listed}. "
                "Ces dispositifs restent soumis à conditions non encore vérifiées "
                "dans votre dossier."
            )
        else:
            sentences.append(
                "En tant que Tunisien Résidant à l'Étranger, le cadre juridique "
                "applicable reste partiellement documenté dans les extraits consultés."
            )
    else:
        opener = f"Après analyse de votre situation ({situation})"
        if applicable_labels:
            if has_project:
                if len(applicable_labels) == 1:
                    sentences.append(
                        f"{opener}, votre projet remplit les principales conditions juridiques "
                        f"ouvrant droit à *{applicable_labels[0]}*."
                    )
                else:
                    listed = ", ".join(f"*{l}*" for l in applicable_labels[:3])
                    sentences.append(
                        f"{opener}, votre projet remplit les principales conditions juridiques "
                        f"ouvrant droit notamment à {listed}."
                    )
            else:
                if len(applicable_labels) == 1:
                    sentences.append(
                        f"{opener}, les textes consultés prévoient notamment "
                        f"*{applicable_labels[0]}*, sous réserve des conditions applicables."
                    )
                else:
                    listed = ", ".join(f"*{l}*" for l in applicable_labels[:3])
                    sentences.append(
                        f"{opener}, les textes consultés prévoient notamment {listed}, "
                        "sous réserve des conditions applicables."
                    )
        elif reserved or conditional:
            sentences.append(
                f"{opener}, plusieurs dispositifs ressortent des textes consultés "
                "avec des degrés d'applicabilité différents."
            )
        else:
            sentences.append(
                f"{opener}, le cadre juridique applicable reste partiellement documenté "
                "dans les extraits consultés."
            )

    if reserved:
        label = reserved[0]
        if len(reserved) == 1:
            sentences.append(
                f"L'avantage relatif à *{label}* paraît également applicable, "
                "sous réserve des vérifications administratives prévues par les textes."
            )
        else:
            sentences.append(
                f"Les dispositifs *{reserved[0]}* et *{reserved[1]}* paraissent applicables "
                "sous réserve de vérifications administratives."
            )

    if conditional:
        labels = ", ".join(f"*{c}*" for c in conditional[:2])
        sentences.append(
            f"D'autres avantages ({labels}) nécessitent des éléments non confirmés "
            "dans votre question."
        )

    if report.confidence and report.confidence not in ("Élevé", "Très élevé"):
        sentences.append(f"Niveau de confiance de l'analyse : {report.confidence}.")

    return " ".join(sentences)


@dataclass
class ReportAdvantage:
    label: str
    status: str = "APPLICABLE"
    motif: str = ""
    admin_verifications: List[str] = field(default_factory=list)
    unsatisfied: List[str] = field(default_factory=list)
    reason: str = ""
    description: str = ""
    beneficiaries: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    frequency: str = ""
    duration: str = ""

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "status": self.status,
            "motif": self.motif,
            "admin_verifications": list(self.admin_verifications),
            "unsatisfied": list(self.unsatisfied),
            "reason": self.reason,
            "description": self.description,
            "beneficiaries": list(self.beneficiaries),
            "conditions": list(self.conditions),
            "exceptions": list(self.exceptions),
            "sources": list(self.sources),
            "frequency": self.frequency,
            "duration": self.duration,
        }

    @property
    def has_substantive_fact(self) -> bool:
        """True si l'avantage a une substance au-delà d'un intitulé."""
        desc = (self.description or "").strip()
        label = (self.label or "").strip()
        if desc and desc.casefold() != label.casefold():
            return True
        if self.beneficiaries or self.conditions or self.exceptions or self.frequency:
            return True
        if self.sources and desc:
            return True
        return False


@dataclass
class LegalReport:
    executive_summary: List[str] = field(default_factory=list)
    legal_case_summary: List[str] = field(default_factory=list)
    legal_reasoning: List[str] = field(default_factory=list)
    applicable_advantages: List[ReportAdvantage] = field(default_factory=list)
    reserved_advantages: List[ReportAdvantage] = field(default_factory=list)
    conditional_advantages: List[ReportAdvantage] = field(default_factory=list)
    non_applicable_advantages: List[ReportAdvantage] = field(default_factory=list)
    code_changes: List[str] = field(default_factory=list)
    legal_basis: List[str] = field(default_factory=list)
    legal_basis_grouped: List[str] = field(default_factory=list)
    remaining_conditions: List[str] = field(default_factory=list)
    administrative_requirements: List[str] = field(default_factory=list)
    administrative_obligations: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    conclusion: List[str] = field(default_factory=list)
    exclusions: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    confidence: str = ""
    # Structuration métier (Couche 1) — optionnelle, rétrocompatible
    domains: List[Any] = field(default_factory=list)
    themes: List[Any] = field(default_factory=list)
    # Procédures administratives (citoyen de première classe)
    procedure_flow: Optional[Any] = None

    def to_dict(self) -> dict:
        return {
            "executive_summary": list(self.executive_summary),
            "legal_case_summary": list(self.legal_case_summary),
            "legal_reasoning": list(self.legal_reasoning),
            "applicable_advantages": [a.to_dict() for a in self.applicable_advantages],
            "reserved_advantages": [a.to_dict() for a in self.reserved_advantages],
            "conditional_advantages": [a.to_dict() for a in self.conditional_advantages],
            "non_applicable_advantages": [a.to_dict() for a in self.non_applicable_advantages],
            "code_changes": list(self.code_changes),
            "legal_basis": list(self.legal_basis),
            "legal_basis_grouped": list(self.legal_basis_grouped),
            "remaining_conditions": list(self.remaining_conditions),
            "administrative_requirements": list(self.administrative_requirements),
            "administrative_obligations": list(self.administrative_obligations),
            "risks": list(self.risks),
            "conclusion": list(self.conclusion),
            "exclusions": list(self.exclusions),
            "limitations": list(self.limitations),
            "confidence": self.confidence,
            "domains": [
                d.to_dict() if hasattr(d, "to_dict") else d for d in (self.domains or [])
            ],
            "themes": [
                t.to_dict() if hasattr(t, "to_dict") else t for t in (self.themes or [])
            ],
            "procedure_flow": (
                self.procedure_flow.to_dict()
                if self.procedure_flow is not None and hasattr(self.procedure_flow, "to_dict")
                else self.procedure_flow
            ),
        }


class LegalReportBuilder:
    def build(
        self,
        reasoning: LegalReasoning,
        *,
        unified_conditions: Optional[List[str]] = None,
        limitations: Optional[List[str]] = None,
        conclusion: Optional[List[str]] = None,
        source_facts: Optional[List[LegalFactEntry]] = None,
        domain_views: Optional[List[Any]] = None,
    ) -> LegalReport:
        report = LegalReport()
        used: Set[str] = set()
        fact_index = _index_source_facts(source_facts)

        def _track(text: str) -> bool:
            key = _normalize(text)
            if not key or key in used:
                return False
            used.add(key)
            return True

        def _lookup(label: str) -> Optional[LegalFactEntry]:
            return fact_index.get(_label_key(label))

        # --- Dossier juridique (version utilisateur) ---
        raw_facts: List[str] = []
        if reasoning.case_summary and reasoning.case_summary.established_facts:
            raw_facts = dedupe_strings(reasoning.case_summary.established_facts)
        report.legal_case_summary = _build_user_dossier(raw_facts)
        for fact in report.legal_case_summary:
            _track(fact)

        established_label_set = {_strip_check_prefix(f) for f in report.legal_case_summary}

        # --- Raisonnement (sans fondements — section dédiée) ---
        if reasoning.case_summary and reasoning.case_summary.shared_narratives:
            for narrative in reasoning.case_summary.shared_narratives:
                if _track(narrative):
                    report.legal_reasoning.append(narrative)

        for line in reasoning.analysis or []:
            if line.startswith("Fondé sur :"):
                continue
            if _track(line):
                report.legal_reasoning.append(line)

        if reasoning.cumul_analysis:
            if reasoning.cumul_analysis.summary and _track(reasoning.cumul_analysis.summary):
                report.legal_reasoning.append(reasoning.cumul_analysis.summary)
            for line in reasoning.cumul_analysis.reasoning or []:
                if _track(line):
                    report.legal_reasoning.append(line)

        # --- Fondements juridiques groupés ---
        basis_seen: Set[str] = set()
        for src in reasoning.applicable_texts or []:
            if src.casefold() not in basis_seen:
                basis_seen.add(src.casefold())
                report.legal_basis.append(src)
        if reasoning.legal_opinion and reasoning.legal_opinion.fondement:
            for ev in reasoning.legal_opinion.fondement:
                cite = ev.citation if isinstance(ev, LegalEvidence) else str(ev)
                if cite.casefold() not in basis_seen:
                    basis_seen.add(cite.casefold())
                    report.legal_basis.append(cite)

        report.legal_basis_grouped = _group_legal_basis(report.legal_basis)
        for grouped in report.legal_basis_grouped:
            _track(grouped)

        report.confidence = reasoning.confidence or ""

        # --- Avantages (enrichis depuis LegalFactEntry) ---
        for adv in reasoning.advantage_applicability or []:
            if getattr(adv, "status", "APPLICABLE") != "APPLICABLE":
                continue
            motif = self._motif_for_advantage(adv.advantage_label, report.legal_case_summary)
            entry = _lookup(adv.advantage_label)
            evidence_sources = [
                e.citation for e in (adv.evidence or []) if getattr(e, "citation", None)
            ]
            report_adv = ReportAdvantage(
                label=adv.advantage_label,
                status="APPLICABLE",
                motif=motif,
                conditions=list(adv.legal_conditions or []),
            )
            _enrich_report_advantage_from_fact(
                report_adv,
                entry,
                extra_sources=evidence_sources,
                extra_conditions=list(adv.legal_conditions or []),
            )
            report.applicable_advantages.append(report_adv)

        all_admin: List[str] = []
        for res in reasoning.reserved_advantages or []:
            admin = dedupe_strings(list(res.administrative_conditions or []))
            all_admin.extend(admin)
            report_adv = ReportAdvantage(
                label=res.advantage_label,
                status="APPLICABLE_SOUS_RESERVE",
                admin_verifications=admin,
                reason=res.reason or "",
            )
            _enrich_report_advantage_from_fact(
                report_adv,
                _lookup(res.advantage_label),
                extra_sources=list(res.sources or []),
            )
            report.reserved_advantages.append(report_adv)
        report.administrative_requirements = dedupe_strings(all_admin)

        for cond in reasoning.conditional_advantages or []:
            unsatisfied = dedupe_strings(list(cond.unsatisfied_conditions or []))
            report_adv = ReportAdvantage(
                label=cond.advantage_label,
                status="CONDITIONNEL",
                reason=cond.reason or "",
                unsatisfied=unsatisfied,
            )
            _enrich_report_advantage_from_fact(
                report_adv,
                _lookup(cond.advantage_label),
                extra_sources=list(cond.sources or []),
            )
            report.conditional_advantages.append(report_adv)

        for na in reasoning.non_applicable_advantages or []:
            report_adv = ReportAdvantage(
                label=na.advantage_label,
                status="NON_APPLICABLE",
                reason=na.reason or "",
                unsatisfied=dedupe_strings(list(na.unsatisfied_conditions or [])),
            )
            _enrich_report_advantage_from_fact(
                report_adv,
                _lookup(na.advantage_label),
                extra_sources=list(na.sources or []),
            )
            report.non_applicable_advantages.append(report_adv)

        # --- Code des changes → obligations administratives ---
        ex = reasoning.exchange_reasoning
        admin_obligations: List[str] = list(report.administrative_requirements)
        if ex and ex.active and (
            report.applicable_advantages
            or report.reserved_advantages
            or report.conditional_advantages
            or True  # changes peut être le sujet principal sans « avantage »
        ):
            # Inclure les obligations changes uniquement si le raisonnement changes est actif
            if ex.summary:
                report.code_changes.append(ex.summary)
            for ob in ex.obligations or []:
                admin_obligations.append(f"Respecter les obligations du Code des changes : {ob}")
            for proc in ex.procedures or []:
                admin_obligations.append(f"Accomplir la procédure : {proc}")
            for auth in ex.authorizations or []:
                admin_obligations.append(f"Obtenir l'autorisation : {auth}")
            for doc in ex.documents or []:
                admin_obligations.append(f"Fournir les justificatifs : {doc}")

        # --- Tri conditions restantes vs obligations administratives ---
        # Uniquement depuis les avantages encore présents (pas le dump RAG brut)
        raw_conditions: List[str] = []
        raw_conditions.extend(unified_conditions or [])
        raw_conditions.extend(reasoning.conditions or [])
        for cond in reasoning.conditional_advantages or []:
            raw_conditions.extend(cond.unsatisfied_conditions or [])

        remaining: List[str] = []
        for cond in raw_conditions:
            text = (cond or "").strip()
            if not text:
                continue
            if _condition_satisfied_by_dossier(text, established_label_set):
                continue
            if _is_legal_basis_text(text):
                continue
            if _is_admin_obligation_text(text):
                # N'ajouter en admin que s'il reste des avantages sous réserve
                if report.reserved_advantages:
                    admin_obligations.append(text)
                continue
            if _normalize(text) in used:
                continue
            remaining.append(text)

        # Formulations administratives génériques — seulement si avantages sous réserve
        generic_admin = [
            "Respecter les modalités prévues par les textes applicables",
            "Fournir les justificatifs requis à l'appui du dossier",
        ]
        if report.reserved_advantages:
            for g in generic_admin:
                if g not in admin_obligations:
                    admin_obligations.append(g)
        elif ex and ex.active and not report.reserved_advantages:
            # Code des changes sans avantages d'investissement réservés
            pass

        report.remaining_conditions = dedupe_strings(remaining)
        report.administrative_obligations = dedupe_strings(admin_obligations)

        # --- Synthèse exécutive narrative ---
        narrative = _build_executive_narrative(report)
        if narrative:
            report.executive_summary = [narrative]

        report.risks = dedupe_strings(
            [r.description for r in reasoning.risks or []]
        )

        for exc in reasoning.exclusions or []:
            line = f"{exc.advantage_label} : {' ; '.join(exc.reasons[:2])}"
            if _track(line):
                report.exclusions.append(line)

        report.limitations = dedupe_strings(list(reasoning.limitations or []))

        concl = list(conclusion or reasoning.conclusion or [])
        # Ne pas conclure « aucun avantage » s'il reste des droits potentiels
        if (
            report.applicable_advantages
            or report.reserved_advantages
            or report.conditional_advantages
        ):
            from investment_engine.agents.answer_filter import NO_APPLICABLE_ADVANTAGE_MESSAGE

            concl = [
                c
                for c in concl
                if NO_APPLICABLE_ADVANTAGE_MESSAGE.casefold() not in (c or "").casefold()
            ]
            if not concl and report.conditional_advantages and not report.applicable_advantages:
                concl = [
                    "Des avantages sont prévus par les textes consultés, "
                    "mais leur bénéfice reste soumis à conditions."
                ]
        report.conclusion = dedupe_strings(concl)

        # Sections dérivées vides si aucun avantage retenu
        if not (
            report.applicable_advantages
            or report.reserved_advantages
            or report.conditional_advantages
        ):
            report.limitations = []
            report.remaining_conditions = []
            report.risks = [
                r
                for r in (report.risks or [])
                if re.search(r"code\s+des\s+changes|change", _normalize(str(r)), re.I)
            ]

        # --- Couche métier : structuration puis projection rétrocompatible ---
        self._attach_business_domains(
            report,
            reasoning,
            source_facts=source_facts,
            domain_views=domain_views,
        )

        return report

    def _attach_business_domains(
        self,
        report: LegalReport,
        reasoning: LegalReasoning,
        *,
        source_facts: Optional[List[LegalFactEntry]] = None,
        domain_views: Optional[List[Any]] = None,
    ) -> None:
        """Remplit report.themes (source de vérité) puis dérive domains + listes plates."""
        from investment_engine.agents.business_domain_structurer import (
            build_legal_themes,
            is_multi_theme,
            themes_to_business_domains,
        )

        themes = build_legal_themes(
            reasoning,
            source_facts=source_facts,
            domain_views=domain_views,
            question=getattr(reasoning, "issue", "") or "",
        )
        report.themes = themes
        # Compat : BusinessDomain dérivé uniquement de LegalTheme
        report.domains = themes_to_business_domains(themes)
        if not is_multi_theme(themes):
            # Mono-thème : conserver l'ordre plat actuel (non-régression)
            return
        # Projection multi : ordre des listes plates = ordre des thèmes (priorité métier)
        _project_flat_lists_from_domains(report, report.domains)

    def _motif_for_advantage(self, label: str, case_facts: List[str]) -> str:
        ln = _normalize(label)
        for pattern, _keys in _ADVANTAGE_MOTIF_KEYS:
            if pattern in ln:
                return "Voir dossier juridique ci-dessus."
        if case_facts:
            return "Voir dossier juridique ci-dessus."
        return "Conditions principales établies dans le dossier juridique."


def _project_flat_lists_from_domains(
    report: LegalReport,
    domains: List[Any],
) -> None:
    """Réordonne les avantages plats selon l'ordre des domaines métier.

    Ne crée ni ne supprime d'avantage : réordonne uniquement pour cohérence multi-domaines.
    """
    by_label: Dict[str, ReportAdvantage] = {}
    for bucket in (
        report.applicable_advantages,
        report.reserved_advantages,
        report.conditional_advantages,
        report.non_applicable_advantages,
    ):
        for adv in bucket or []:
            key = _label_key(adv.label or "")
            if key and key not in by_label:
                by_label[key] = adv

    applicable: List[ReportAdvantage] = []
    reserved: List[ReportAdvantage] = []
    conditional: List[ReportAdvantage] = []
    non_app: List[ReportAdvantage] = []
    seen: Set[str] = set()

    for domain in domains or []:
        for badv in getattr(domain, "advantages", None) or []:
            key = _label_key(getattr(badv, "label", "") or "")
            if not key or key in seen:
                continue
            adv = by_label.get(key)
            if adv is None:
                continue
            seen.add(key)
            status = (adv.status or "").upper()
            if status == "APPLICABLE":
                applicable.append(adv)
            elif status == "APPLICABLE_SOUS_RESERVE":
                reserved.append(adv)
            elif status == "CONDITIONNEL":
                conditional.append(adv)
            elif status == "NON_APPLICABLE":
                non_app.append(adv)

    # Avantages non classés (ne jamais perdre)
    for key, adv in by_label.items():
        if key in seen:
            continue
        status = (adv.status or "").upper()
        if status == "APPLICABLE":
            applicable.append(adv)
        elif status == "APPLICABLE_SOUS_RESERVE":
            reserved.append(adv)
        elif status == "CONDITIONNEL":
            conditional.append(adv)
        elif status == "NON_APPLICABLE":
            non_app.append(adv)

    report.applicable_advantages = applicable
    report.reserved_advantages = reserved
    report.conditional_advantages = conditional
    report.non_applicable_advantages = non_app

    # Conditions domaine d'abord, puis restantes non couvertes
    ordered_conds: List[str] = []
    seen_c: Set[str] = set()
    for domain in domains or []:
        for cond in getattr(domain, "conditions", None) or []:
            k = _normalize(cond)
            if k and k not in seen_c:
                seen_c.add(k)
                ordered_conds.append(cond)
    for cond in report.remaining_conditions or []:
        k = _normalize(cond)
        if k and k not in seen_c:
            seen_c.add(k)
            ordered_conds.append(cond)
    if ordered_conds:
        report.remaining_conditions = ordered_conds


def build_legal_report(
    reasoning: LegalReasoning,
    *,
    unified_conditions: Optional[List[str]] = None,
    limitations: Optional[List[str]] = None,
    conclusion: Optional[List[str]] = None,
    source_facts: Optional[List[LegalFactEntry]] = None,
    domain_views: Optional[List[Any]] = None,
) -> LegalReport:
    return LegalReportBuilder().build(
        reasoning,
        unified_conditions=unified_conditions,
        limitations=limitations,
        conclusion=conclusion,
        source_facts=source_facts,
        domain_views=domain_views,
    )
