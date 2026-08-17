"""Règles de déduction juridique — graphe appliqué sur le dossier (LegalCase).

Chaînes de déduction avec niveau de certitude :
  EXPLICIT → DEDUCED → INFERRED (ASSUMED jamais utilisé)
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, Dict, List, Optional, Tuple

from investment_engine.agents.legal_case import DEDUCED, EXPLICIT, INFERRED, LegalCase
from investment_engine.agents.legal_intent import LegalIntent

FACT_LABELS: Dict[str, str] = {
    "tre": "statut TRE",
    "personal": "personne physique",
    "company_creation": "création d'entreprise",
    "investment": "projet d'investissement",
    "industry_project": "projet industriel",
    "economic_activity": "activité économique",
    "business_project": "projet d'affaires",
    "regional_development_zone": "implantation en zone de développement régional (ZDR)",
    "equipment_purchase": "acquisition / importation d'équipements",
    "import_activity": "importation",
    "export": "activité exportatrice",
    "sme": "statut PME",
    "startup": "statut startup",
    "study_project": "étude éligible",
    "value_added_growth": "augmentation de la valeur ajoutée",
    "own_foreign_currency": "financement en devises propres",
    "foreign_currency": "opérations en devises",
    "code_changes": "opérations soumises au Code des changes",
    "exchange": "opérations de change",
    "customs": "opérations douanières",
    "tourism_project": "projet touristique",
    "agriculture": "projet agricole",
    "renewable_energy": "projet d'énergies renouvelables",
    "tax": "dimension fiscale",
    "vat": "TVA",
    "equipment_eligibility": "éligibilité des équipements",
    "admin_authorization": "agrément ou autorisation",
}

# (id_règle, prédicat, clé_cible, certitude)
_DEDUCTION_CHAINS: List[Tuple[str, Callable[[LegalCase], bool], str, str]] = [
    # création entreprise → activité économique → investissement
    ("company_to_economic", lambda c: c.has("company_creation"), "economic_activity", DEDUCED),
    ("company_to_business", lambda c: c.has("company_creation"), "business_project", DEDUCED),
    ("company_to_investment", lambda c: c.has("company_creation"), "investment", DEDUCED),
    # entreprise industrielle → activité → investissement matériel
    ("industry_to_economic", lambda c: c.has("industry_project"), "economic_activity", DEDUCED),
    ("industry_to_business", lambda c: c.has("industry_project"), "business_project", DEDUCED),
    ("industry_to_investment", lambda c: c.has("industry_project"), "investment", DEDUCED),
    ("industry_to_equipment", lambda c: c.has("industry_project") and not c.has("equipment_purchase"), "equipment_purchase", INFERRED),
    # équipements → import probable
    ("equipment_to_import", lambda c: c.has("equipment_purchase") and not c.has("import_activity"), "import_activity", INFERRED),
    ("import_equipment_to_customs", lambda c: c.has("import_activity") and c.has("equipment_purchase"), "customs", DEDUCED),
    ("equipment_to_investment", lambda c: c.has("equipment_purchase"), "investment", DEDUCED),
    # ZDR + projet → investissement
    ("zdr_project_to_investment", lambda c: c.has("regional_development_zone") and (
        c.has("company_creation") or c.has("industry_project") or c.has("equipment_purchase")
    ), "investment", DEDUCED),
    # startup → création → PME potentielle
    ("startup_to_creation", lambda c: c.has("startup"), "company_creation", DEDUCED),
    ("startup_to_sme", lambda c: c.has("startup") and not c.has("sme"), "sme", INFERRED),
    ("sme_to_creation", lambda c: c.has("sme"), "company_creation", DEDUCED),
    # export → activité économique → code des changes
    ("export_to_economic", lambda c: c.has("export"), "economic_activity", DEDUCED),
    ("export_to_investment", lambda c: c.has("export"), "investment", DEDUCED),
    ("export_to_exchange", lambda c: c.has("export"), "exchange", INFERRED),
    ("export_to_code", lambda c: c.has("export") and c.has("exchange"), "code_changes", INFERRED),
    # tourisme / agriculture / ENR → investissement
    ("tourism_to_investment", lambda c: c.has("tourism_project"), "investment", DEDUCED),
    ("tourism_to_economic", lambda c: c.has("tourism_project"), "economic_activity", DEDUCED),
    ("agriculture_to_investment", lambda c: c.has("agriculture"), "investment", DEDUCED),
    ("renewable_to_investment", lambda c: c.has("renewable_energy"), "investment", DEDUCED),
    # devises propres → change
    ("own_fx_to_exchange", lambda c: c.has("own_foreign_currency"), "exchange", DEDUCED),
    ("own_fx_to_code", lambda c: c.has("own_foreign_currency"), "code_changes", DEDUCED),
    ("business_to_investment", lambda c: c.has("business_project"), "investment", DEDUCED),
    ("economic_to_investment", lambda c: c.has("economic_activity"), "investment", DEDUCED),
]

# Rétrocompat LegalIntent
_INTENT_DEDUCTION_RULES: List[Tuple[str, Callable[[LegalIntent], bool], str]] = [
    ("company_creation", lambda i: i.company_creation, "investment"),
    ("company_creation", lambda i: i.company_creation, "economic_activity"),
    ("company_creation", lambda i: i.company_creation, "business_project"),
    ("industrial_company", lambda i: i.industry_project, "investment"),
    ("industrial_company", lambda i: i.industry_project, "economic_activity"),
    ("equipment_purchase", lambda i: i.equipment_purchase, "investment"),
    ("zdr_with_project", lambda i: i.regional_development_zone and (
        i.company_creation or i.industry_project or i.equipment_purchase
    ), "investment"),
    ("sme", lambda i: i.sme, "company_creation"),
    ("startup", lambda i: i.startup, "company_creation"),
    ("export_company", lambda i: i.export, "investment"),
    ("export_company", lambda i: i.export, "economic_activity"),
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _source_keys_for_rule(case: LegalCase, rule_id: str) -> List[str]:
    mapping = {
        "company_to_economic": ["company_creation"],
        "company_to_investment": ["company_creation"],
        "industry_to_investment": ["industry_project"],
        "equipment_to_investment": ["equipment_purchase"],
        "zdr_project_to_investment": ["regional_development_zone", "company_creation"],
        "startup_to_creation": ["startup"],
        "export_to_investment": ["export"],
        "own_fx_to_code": ["own_foreign_currency"],
    }
    return [k for k in mapping.get(rule_id, []) if case.has(k)]


def apply_deduction_chains(case: LegalCase, question: str = "") -> LegalCase:
    """Applique les chaînes de déduction sur le dossier jusqu'à saturation."""
    if not case:
        return case

    qn = _normalize(question or case.question)
    if re.search(r"souhaite\s+creer", qn):
        case.set_fact("company_creation", FACT_LABELS["company_creation"], EXPLICIT, rule_id="question")

    changed = True
    while changed:
        changed = False
        for rule_id, predicate, target, certainty in _DEDUCTION_CHAINS:
            if not predicate(case):
                continue
            if case.has(target, min_certainty=certainty):
                continue
            sources = _source_keys_for_rule(case, rule_id)
            case.set_fact(
                target,
                FACT_LABELS.get(target, target.replace("_", " ")),
                certainty,
                derived_from=sources,
                rule_id=rule_id,
            )
            changed = True

    if case.intent:
        sync_intent_from_case(case)
    return case


def sync_intent_from_case(case: LegalCase) -> None:
    """Synchronise LegalIntent depuis les faits du dossier."""
    if not case.intent:
        return
    intent = case.intent
    for key in FACT_LABELS:
        if hasattr(intent, key):
            setattr(intent, key, case.has(key))
    intent.active_keys = [k for k, v in intent.to_dict().items() if v]
    intent.deduced_keys = case.deduced_keys()


def apply_legal_deductions(intent: LegalIntent, question: str = "") -> LegalIntent:
    """Rétrocompatibilité — applique les chaînes sur un intent existant."""
    from investment_engine.agents.legal_case import LegalCase

    case = LegalCase(question=question or "", intent=intent)
    for key, label in FACT_LABELS.items():
        if hasattr(intent, key) and getattr(intent, key, False):
            case.set_fact(key, label, EXPLICIT, rule_id="legacy_intent")
    apply_deduction_chains(case, question)
    sync_intent_from_case(case)
    return intent


def dedupe_strings(items: List[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for item in items or []:
        text = (item or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def build_established_facts(intent: LegalIntent, *, prefix: str = "✓ ") -> List[str]:
    """Rétrocompat — délègue au dossier."""
    from investment_engine.agents.legal_case import LegalCase
    from investment_engine.agents.legal_explanation import build_established_facts as _case_facts

    case = LegalCase(question="", intent=intent)
    for key, label in FACT_LABELS.items():
        if hasattr(intent, key) and getattr(intent, key, False):
            case.set_fact(key, label, EXPLICIT)
    return _case_facts(case, prefix=prefix)


def build_applicable_explanation(
    label: str,
    intent: LegalIntent,
    matched_beneficiaries: List[str] | None = None,
) -> List[str]:
    from investment_engine.agents.legal_explanation import build_applicable_explanation_from_intent

    return build_applicable_explanation_from_intent(label, intent, matched_beneficiaries)


def build_reserved_explanation(
    intent: LegalIntent,
    administrative_conditions: List[str],
    matched_beneficiaries: List[str] | None = None,
) -> Tuple[str, List[str]]:
    from investment_engine.agents.legal_case_builder import build_legal_case
    from investment_engine.agents.legal_explanation import build_reserved_explanation as _reserved

    case = build_legal_case("", None)
    case.intent = intent
    for key in FACT_LABELS:
        if getattr(intent, key, False):
            case.set_fact(key, FACT_LABELS[key], EXPLICIT)
    return _reserved(case, administrative_conditions, matched_beneficiaries)
