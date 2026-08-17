"""Structure juridique d'un avantage — hard/soft requirements et conditions légales."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List

from investment_engine.agents.base import LegalFactEntry

INVESTMENT = "investment"
EQUIPMENT_PURCHASE = "equipment_purchase"
TOURISM_PROJECT = "tourism_project"
INDUSTRY_PROJECT = "industry_project"
RENEWABLE_ENERGY = "renewable_energy"
AGRICULTURE = "agriculture"
EXPORT = "export"
COMPANY_CREATION = "company_creation"
SME = "sme"
STARTUP = "startup"
REGIONAL_DEVELOPMENT_ZONE = "regional_development_zone"
FOREIGN_EXCHANGE = "exchange"
SALARY = "salary"
RETIREMENT = "retirement"
TRE = "tre"
STUDY_PROJECT = "study_project"
VALUE_ADDED_GROWTH = "value_added_growth"
EQUIPMENT_ELIGIBILITY = "equipment_eligibility"
LEGAL_MODALITIES = "legal_modalities"
ADMIN_AUTHORIZATION = "admin_authorization"
MINISTERIAL_DECISION = "ministerial_decision"
ADMINISTRATIVE_VALIDATION = "administrative_validation"
TECHNICAL_COMPLIANCE = "technical_compliance"
REQUIRED_JUSTIFICATIFS = "required_justificatifs"
INVESTMENT_AGREEMENT = "investment_agreement"

HARD_BENEFICIARY_KEYS = frozenset({SME, STARTUP, EXPORT, SALARY, RETIREMENT})
SOFT_BENEFICIARY_KEYS = frozenset({TRE, "natural_person"})

_SPECIFIC_PRIME_KEYS = (
    "prime des etudes",
    "prime d'etudes",
    "prime etude",
    "augmentation de la valeur",
    "valeur ajoutee",
    "importation de biens d'equipement",
    "suspension de tva",
    "prime pme",
    "prime de developpement regional",
    "incitations financieres",
    "totalement exportatr",
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass
class LegalBenefit:
    """Profil juridique complet d'un avantage extrait du texte (pas du RAG)."""

    label: str = ""
    beneficiaries: List[str] = field(default_factory=list)
    hard_requirements: List[str] = field(default_factory=list)
    soft_requirements: List[str] = field(default_factory=list)
    administrative_requirements: List[str] = field(default_factory=list)
    legal_conditions: List[str] = field(default_factory=list)
    proof: List[str] = field(default_factory=list)
    obligations: List[str] = field(default_factory=list)
    required_contexts: List[str] = field(default_factory=list)
    required_project_types: List[str] = field(default_factory=list)
    required_sectors: List[str] = field(default_factory=list)
    required_company_types: List[str] = field(default_factory=list)
    required_geography: List[str] = field(default_factory=list)
    required_status: List[str] = field(default_factory=list)
    blocking_facts: List[str] = field(default_factory=list)
    conditions: List[str] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)

    def all_hard_requirements(self) -> List[str]:
        seen: set = set()
        out: List[str] = []
        for key in (
            list(self.blocking_facts)
            + list(self.hard_requirements)
            + list(self.required_contexts)
            + list(self.required_project_types)
            + list(self.required_sectors)
            + list(self.required_geography)
            + list(self.required_company_types)
            + list(self.required_status)
        ):
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out

    def resolve_blocking_facts(self) -> List[str]:
        """Conditions légales indispensables (hors administratives)."""
        if self.blocking_facts:
            return list(self.blocking_facts)
        return [
            k for k in (
                list(self.hard_requirements)
                + list(self.required_contexts)
                + list(self.required_project_types)
                + list(self.required_sectors)
                + list(self.required_geography)
                + list(self.required_company_types)
            )
            if k
        ]

    def display_conditions(self) -> List[str]:
        """Conditions légales informatives (hors vérification administrative)."""
        admin_texts = {humanize_admin(k).casefold() for k in self.administrative_requirements}
        seen: set = set()
        out: List[str] = []
        for item in list(self.legal_conditions) + list(self.conditions):
            item = (item or "").strip().rstrip(".")
            if item and item.casefold() not in seen and item.casefold() not in admin_texts:
                seen.add(item.casefold())
                out.append(item)
        return out

    def display_administrative_conditions(self) -> List[str]:
        """Conditions administratives non vérifiables depuis la seule question."""
        seen: set = set()
        out: List[str] = []
        for key in self.administrative_requirements:
            label = humanize_admin(key)
            if label.casefold() not in seen:
                seen.add(label.casefold())
                out.append(label)
        for item in list(self.conditions or []) + list(self.legal_conditions or []):
            cn = _normalize(item or "")
            if re.search(
                r"equipement.{0,30}eligible|eligible.{0,30}equipement|"
                r"agrement|autorisation\s+administrative|validation\s+administrative|"
                r"decision\s+ministerielle|justificatif|conformite\s+technique|"
                r"modalites?\s+prevues\s+par",
                cn,
            ):
                text = (item or "").strip().rstrip(".")
                if text and text.casefold() not in seen:
                    seen.add(text.casefold())
                    out.append(text)
        return out

    def to_dict(self):
        return {
            "label": self.label,
            "beneficiaries": list(self.beneficiaries),
            "hard_requirements": list(self.hard_requirements),
            "soft_requirements": list(self.soft_requirements),
            "administrative_requirements": list(self.administrative_requirements),
            "legal_conditions": list(self.legal_conditions),
            "proof": list(self.proof),
            "obligations": list(self.obligations),
            "required_contexts": list(self.required_contexts),
            "required_project_types": list(self.required_project_types),
            "required_sectors": list(self.required_sectors),
            "required_company_types": list(self.required_company_types),
            "required_geography": list(self.required_geography),
            "required_status": list(self.required_status),
            "blocking_facts": list(self.resolve_blocking_facts()),
            "conditions": list(self.conditions),
            "exceptions": list(self.exceptions),
            "sources": list(self.sources),
        }


_REQUIREMENT_LABELS = {
    INVESTMENT: "un projet d'investissement éligible",
    EQUIPMENT_PURCHASE: "l'acquisition de biens d'équipement",
    TOURISM_PROJECT: "un projet touristique éligible",
    INDUSTRY_PROJECT: "un projet industriel",
    RENEWABLE_ENERGY: "un projet d'énergies renouvelables",
    AGRICULTURE: "un projet agricole ou agroindustriel",
    EXPORT: "une activité exportatrice",
    COMPANY_CREATION: "la création ou l'exploitation d'une entreprise",
    SME: "le statut de PME",
    STARTUP: "le statut de startup",
    REGIONAL_DEVELOPMENT_ZONE: "une implantation en zone de développement régional (ZDR)",
    FOREIGN_EXCHANGE: "une opération de change ou de devises",
    SALARY: "le statut de salarié",
    RETIREMENT: "le statut de retraité",
    TRE: "le statut de TRE",
    STUDY_PROJECT: "une étude éligible (faisabilité, technique ou économique)",
    VALUE_ADDED_GROWTH: "une augmentation de la valeur ajoutée ou de la compétitivité du projet",
}

_ADMIN_LABELS = {
    EQUIPMENT_ELIGIBILITY: (
        "que les équipements soient reconnus éligibles conformément aux textes applicables"
    ),
    LEGAL_MODALITIES: "du respect des modalités prévues par la loi",
    ADMIN_AUTHORIZATION: "de l'obtention de l'autorisation administrative requise",
    MINISTERIAL_DECISION: "d'une décision ministérielle favorable",
    ADMINISTRATIVE_VALIDATION: "de la validation administrative du dossier",
    TECHNICAL_COMPLIANCE: "de la conformité technique exigée par l'administration",
    REQUIRED_JUSTIFICATIFS: "de la production des justificatifs requis",
    INVESTMENT_AGREEMENT: "de l'agrément ou de l'accord d'investissement",
}

_BENEFICIARY_LABELS = {
    TRE: "Tunisien Résidant à l'Étranger (TRE)",
    SME: "PME",
    STARTUP: "startup",
    EXPORT: "entreprise exportatrice",
    SALARY: "salarié",
    RETIREMENT: "retraité",
}

_CONDITIONAL_REASON_OVERRIDES = {
    STUDY_PROJECT: "Aucune étude éligible n'est mentionnée.",
    VALUE_ADDED_GROWTH: (
        "Les conditions propres à l'augmentation de la valeur ajoutée "
        "ne sont pas confirmées dans votre question."
    ),
}


def humanize_admin(key: str) -> str:
    return _ADMIN_LABELS.get(key, key.replace("_", " "))


def humanize_missing(key: str, category: str = "requirement") -> str:
    if category == "beneficiary":
        return _BENEFICIARY_LABELS.get(key, key.replace("_", " "))
    return _REQUIREMENT_LABELS.get(key, key.replace("_", " "))


def conditional_reason_for_missing(label: str, missing_keys: List[str], missing_labels: List[str]) -> str:
    """Message CONDITIONNEL — formulations juridiques spécifiques."""
    if STUDY_PROJECT in missing_keys:
        return _CONDITIONAL_REASON_OVERRIDES[STUDY_PROJECT]
    if VALUE_ADDED_GROWTH in missing_keys and len(missing_keys) == 1:
        return _CONDITIONAL_REASON_OVERRIDES[VALUE_ADDED_GROWTH]
    if len(missing_labels) == 1:
        return (
            f"Cet avantage nécessite {missing_labels[0]} qui n'est pas mentionné "
            "dans votre question."
        )
    if len(missing_labels) == 2:
        return (
            f"« {label} » est subordonné à {missing_labels[0]} et {missing_labels[1]}. "
            "Ces éléments ne ressortent pas de votre question."
        )
    listed = ", ".join(missing_labels[:-1]) + f" et {missing_labels[-1]}"
    return (
        f"« {label} » est subordonné à {listed}. "
        "Ces éléments ne ressortent pas de votre question."
    )


def reserved_reason_for_admin(label: str, admin_labels: List[str]) -> str:
    """Justification pour APPLICABLE_SOUS_RESERVE."""
    if not admin_labels:
        return (
            f"« {label} » — le contexte juridique principal est établi, "
            "mais certaines exigences relèvent d'une vérification administrative."
        )
    return (
        f"« {label} » — le projet et le contexte juridique principal sont établis. "
        "Certaines exigences relèvent toutefois d'une vérification administrative "
        "qui ne peut être confirmée à partir de votre question."
    )


def _add_unique(target: List[str], value: str) -> None:
    if value and value not in target:
        target.append(value)


def _collect_blob(entry: LegalFactEntry) -> str:
    return " ".join(
        filter(
            None,
            [
                entry.label or "",
                entry.text or "",
                entry.description or "",
                " ".join(entry.conditions or []),
                " ".join(entry.beneficiaries or []),
            ],
        )
    )


def _parse_beneficiaries(entry: LegalFactEntry, blob: str, benefit: LegalBenefit) -> None:
    for ben in entry.beneficiaries or []:
        bn = _normalize(ben)
        if "tre" in bn or ("resident" in bn and "etranger" in bn):
            _add_unique(benefit.beneficiaries, TRE)
        elif "pme" in bn or "petites et moyennes" in bn:
            _add_unique(benefit.beneficiaries, SME)
        elif "startup" in bn or "jeune entreprise" in bn:
            _add_unique(benefit.beneficiaries, STARTUP)
        elif "exportatr" in bn:
            _add_unique(benefit.beneficiaries, EXPORT)
        elif "salari" in bn:
            _add_unique(benefit.beneficiaries, SALARY)
        elif "retrait" in bn:
            _add_unique(benefit.beneficiaries, RETIREMENT)

    blob_n = _normalize(blob)
    if re.search(r"\btre\b|tunisien.{0,20}resid.{0,20}etranger", blob_n):
        _add_unique(benefit.beneficiaries, TRE)
    if re.search(r"\bpme\b|petites\s+et\s+moyennes", blob):
        _add_unique(benefit.beneficiaries, SME)
    if re.search(r"exportatr", blob_n):
        _add_unique(benefit.beneficiaries, EXPORT)


def _is_specific_prime(label_n: str) -> bool:
    return any(key in label_n for key in _SPECIFIC_PRIME_KEYS)


def _apply_known_profiles(label_n: str, benefit: LegalBenefit) -> bool:
    """Profils juridiques explicites — uniquement si le libellé le dit clairement."""
    # Ne plus déclencher sur d'anciens labels catalogue inventés
    # (« Importation de biens d'équipement », « Régime préférentiel »).
    if ("prime" in label_n and "etude" in label_n) or "prime des etudes" in label_n:
        benefit.hard_requirements = [STUDY_PROJECT]
        return True
    if "augmentation" in label_n and "valeur" in label_n:
        benefit.hard_requirements = [VALUE_ADDED_GROWTH, INVESTMENT]
        return True
    if "incitations financieres" in label_n and "tourist" in label_n:
        benefit.hard_requirements = [INVESTMENT, TOURISM_PROJECT]
        return True
    if "aide financiere a l'investissement" in label_n:
        benefit.hard_requirements = [INVESTMENT]
        return True
    if "prime pme" in label_n or (label_n.startswith("prime") and "pme" in label_n):
        benefit.hard_requirements = [COMPANY_CREATION, SME]
        _add_unique(benefit.beneficiaries, SME)
        return True
    if "prime de developpement regional" in label_n or (
        "developpement regional" in label_n and "prime" in label_n
    ):
        benefit.hard_requirements = [INVESTMENT, REGIONAL_DEVELOPMENT_ZONE]
        return True
    if "totalement exportatr" in label_n or ("prime" in label_n and "export" in label_n):
        benefit.hard_requirements = [INVESTMENT, EXPORT]
        _add_unique(benefit.beneficiaries, EXPORT)
        return True
    if "transfert" in label_n and "devise" in label_n:
        benefit.hard_requirements = [FOREIGN_EXCHANGE]
        benefit.soft_requirements = [TRE]
        _add_unique(benefit.beneficiaries, TRE)
        return True
    return False


def _sync_derived_fields(benefit: LegalBenefit) -> None:
    benefit.required_contexts = [
        k for k in benefit.hard_requirements
        if k in (INVESTMENT, EQUIPMENT_PURCHASE, FOREIGN_EXCHANGE, STUDY_PROJECT, VALUE_ADDED_GROWTH)
    ]
    benefit.required_project_types = [
        k for k in benefit.hard_requirements
        if k in (TOURISM_PROJECT, INDUSTRY_PROJECT, RENEWABLE_ENERGY, AGRICULTURE)
    ]
    benefit.required_sectors = [k for k in benefit.hard_requirements if k == EXPORT]
    benefit.required_company_types = [
        k for k in benefit.hard_requirements if k in (SME, STARTUP, COMPANY_CREATION)
    ]
    benefit.required_geography = [
        k for k in benefit.hard_requirements if k == REGIONAL_DEVELOPMENT_ZONE
    ]
    benefit.required_status = [
        k for k in benefit.hard_requirements if k in (SALARY, RETIREMENT)
    ]
    # blocking_facts = conditions légales dures (ordre d'entretien juridique)
    seen_bf: set = set()
    bf: List[str] = []
    for k in (
        list(benefit.hard_requirements)
        + list(benefit.required_contexts)
        + list(benefit.required_project_types)
        + list(benefit.required_sectors)
        + list(benefit.required_geography)
        + list(benefit.required_company_types)
    ):
        if k and k not in seen_bf:
            seen_bf.add(k)
            bf.append(k)
    benefit.blocking_facts = bf


def infer_legal_benefit(entry: LegalFactEntry) -> LegalBenefit:
    """Infère le profil juridique depuis le texte structuré de l'avantage."""
    label = (entry.label or entry.text or "Avantage").strip().rstrip(".")
    if " : " in label:
        label = label.split(" : ", 1)[0].strip()
    blob = _collect_blob(entry)
    blob_n = _normalize(blob)
    label_n = _normalize(label)

    benefit = LegalBenefit(
        label=label,
        conditions=list(entry.conditions or []),
        exceptions=list(entry.exceptions or []),
        sources=list(entry.sources or [])[:5],
    )
    _parse_beneficiaries(entry, blob_n, benefit)
    profiled = _apply_known_profiles(label_n, benefit)

    if not profiled:
        if re.search(r"touris|hotel|hotellerie|hebergement\s+tourist|activite\s+tourist", blob_n):
            if re.search(r"projet|investissement|activite\s+tourist", blob_n):
                _add_unique(benefit.hard_requirements, INVESTMENT)
                _add_unique(benefit.hard_requirements, TOURISM_PROJECT)

        if re.search(r"exportatr|totalement\s+exportatric|secteur\s+export", blob_n):
            _add_unique(benefit.hard_requirements, INVESTMENT)
            _add_unique(benefit.hard_requirements, EXPORT)

        if re.search(r"\bpme\b|petites\s+et\s+moyennes\s+entreprises", blob):
            _add_unique(benefit.hard_requirements, COMPANY_CREATION)
            _add_unique(benefit.hard_requirements, SME)

        if re.search(r"\bstartup\b|jeune\s+entreprise", blob, re.I):
            _add_unique(benefit.hard_requirements, COMPANY_CREATION)
            _add_unique(benefit.hard_requirements, STARTUP)

        if re.search(r"zone\s+de\s+developpement\s+regional|\bzdr\b", blob_n):
            _add_unique(benefit.hard_requirements, INVESTMENT)
            _add_unique(benefit.hard_requirements, REGIONAL_DEVELOPMENT_ZONE)

        # Équipements : hard req distincts selon LE texte de CET avantage
        if re.search(r"equipement|biens?\s+d['']?equipement|materiels?", blob_n):
            _add_unique(benefit.hard_requirements, EQUIPMENT_PURCHASE)
            if re.search(
                r"projet\s+d['']?investissement|realisation\s+de\s+projets|"
                r"participation\s+dans\s+des\s+projets|incitation\s+aux\s+investissements",
                blob_n,
            ):
                _add_unique(benefit.hard_requirements, INVESTMENT)

        if re.search(r"agricol|agroindustriel", blob_n):
            _add_unique(benefit.hard_requirements, AGRICULTURE)
            _add_unique(benefit.hard_requirements, INVESTMENT)

        if re.search(r"renouvelable|photovoltaique|eolien|solaire", blob_n):
            _add_unique(benefit.hard_requirements, RENEWABLE_ENERGY)
            _add_unique(benefit.hard_requirements, INVESTMENT)

        if re.search(r"industr|manufactur", blob_n):
            _add_unique(benefit.hard_requirements, INDUSTRY_PROJECT)
            _add_unique(benefit.hard_requirements, INVESTMENT)

        # Franchise véhicule TRE : pas d'investissement sauf mention explicite
        if (
            not benefit.hard_requirements
            and not _is_specific_prime(label_n)
            and re.search(
                r"investissement|subvention|aide\s+financ|incitation|"
                r"projet\s+eligible|realisation\s+de\s+projets",
                blob_n,
            )
            and not re.search(
                r"franchise\s+totale|vehicule\s+automobile|motocycle|"
                r"transfert.{0,20}devise|compte\s+en\s+devise|etude",
                blob_n,
            )
        ):
            _add_unique(benefit.hard_requirements, INVESTMENT)

    for cond in entry.conditions or []:
        cn = _normalize(cond)
        if re.search(r"projet\s+d['']?investissement|investissement\s+eligible", cn):
            _add_unique(benefit.hard_requirements, INVESTMENT)
            _add_unique(benefit.legal_conditions, cond.strip().rstrip("."))
        if re.search(r"equipement", cn):
            _add_unique(benefit.hard_requirements, EQUIPMENT_PURCHASE)
            _add_unique(benefit.legal_conditions, cond.strip().rstrip("."))
        if re.search(r"touris", cn):
            _add_unique(benefit.hard_requirements, TOURISM_PROJECT)
        if re.search(r"zone\s+de\s+developpement\s+regional|\bzdr\b", cn):
            _add_unique(benefit.hard_requirements, REGIONAL_DEVELOPMENT_ZONE)
            _add_unique(benefit.legal_conditions, cond.strip().rstrip("."))
        if re.search(r"etude", cn):
            _add_unique(benefit.hard_requirements, STUDY_PROJECT)
            _add_unique(benefit.legal_conditions, cond.strip().rstrip("."))

    if not benefit.legal_conditions and benefit.conditions:
        benefit.legal_conditions = [c.strip().rstrip(".") for c in benefit.conditions if c]

    _infer_administrative_from_blob(blob_n, benefit)
    _sync_derived_fields(benefit)
    return benefit


def _infer_administrative_from_blob(blob_n: str, benefit: LegalBenefit) -> None:
    """Détecte les exigences administratives dans le texte juridique."""
    if re.search(r"equipement.{0,40}eligible|eligible.{0,40}equipement|biens?\s+d['']?equipement\s+eligible", blob_n):
        _add_unique(benefit.administrative_requirements, EQUIPMENT_ELIGIBILITY)
    if re.search(r"agrement\s+d['']?investissement|agrement\s+prealable|accord\s+d['']?investissement", blob_n):
        _add_unique(benefit.administrative_requirements, INVESTMENT_AGREEMENT)
    if re.search(r"autorisation\s+administrative|autorisation\s+du\s+ministre", blob_n):
        _add_unique(benefit.administrative_requirements, ADMIN_AUTHORIZATION)
    if re.search(r"decision\s+ministerielle", blob_n):
        _add_unique(benefit.administrative_requirements, MINISTERIAL_DECISION)
    if re.search(r"validation\s+administrative|approbation\s+administrative", blob_n):
        _add_unique(benefit.administrative_requirements, ADMINISTRATIVE_VALIDATION)
    if re.search(r"conformite\s+technique", blob_n):
        _add_unique(benefit.administrative_requirements, TECHNICAL_COMPLIANCE)
    if re.search(r"justificatif|pieces?\s+justificatives", blob_n):
        _add_unique(benefit.administrative_requirements, REQUIRED_JUSTIFICATIFS)
    if re.search(r"modalites?\s+prevues|conditions?\s+d['']?octroi", blob_n):
        _add_unique(benefit.administrative_requirements, LEGAL_MODALITIES)
