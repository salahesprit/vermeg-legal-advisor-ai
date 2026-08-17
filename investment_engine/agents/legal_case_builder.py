"""Construction du dossier juridique (LegalCase) à partir de la question."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from investment_engine.agents.legal_case import (
    DEDUCED,
    EXPLICIT,
    INFERRED,
    CaseFact,
    LegalCase,
)
from investment_engine.agents.legal_intent import (
    LegalIntent,
    IntentExtractor,
    _extract_explicit_intents,
    apply_business_inference,
    apply_negative_contexts,
)
from investment_engine.agents.legal_profile_extractor import extract_legal_profile
from investment_engine.agents.legal_reasoning_rules import (
    FACT_LABELS,
    apply_deduction_chains,
    sync_intent_from_case,
)

# Champs booléens de LegalIntent → clé dossier
_INTENT_BOOL_FIELDS: Tuple[str, ...] = (
    "investment",
    "company_creation",
    "tourism_project",
    "industry_project",
    "renewable_energy",
    "agriculture",
    "export",
    "import_activity",
    "sme",
    "startup",
    "tax",
    "customs",
    "vat",
    "exchange",
    "foreign_currency",
    "own_foreign_currency",
    "code_changes",
    "salary",
    "retirement",
    "personal",
    "tre",
    "equipment_purchase",
    "regional_development_zone",
    "study_project",
    "value_added_growth",
    "equipment_eligibility",
    "admin_authorization",
    "investment_agreement",
    "economic_activity",
    "business_project",
    "real_estate",
    "employment",
)


def _populate_explicit_facts(case: LegalCase, intent: LegalIntent, explicit_keys: Set[str]) -> None:
    for key in explicit_keys:
        if getattr(intent, key, False):
            label = FACT_LABELS.get(key, key.replace("_", " "))
            case.set_fact(key, label, EXPLICIT, rule_id="question")


def _populate_business_inferred(case: LegalCase, before: LegalIntent, after: LegalIntent) -> None:
    for key in _INTENT_BOOL_FIELDS:
        if getattr(after, key, False) and not getattr(before, key, False):
            if case.get_fact(key):
                continue
            label = FACT_LABELS.get(key, key.replace("_", " "))
            case.set_fact(
                key,
                label,
                DEDUCED,
                derived_from=_find_derivation_sources(key, after),
                rule_id="business_inference",
            )


def _find_derivation_sources(key: str, intent: LegalIntent) -> List[str]:
    triggers: Dict[str, List[str]] = {
        "investment": ["company_creation", "industry_project", "tourism_project"],
        "economic_activity": ["company_creation", "industry_project"],
        "business_project": ["company_creation", "industry_project"],
        "customs": ["import_activity", "equipment_purchase"],
        "exchange": ["own_foreign_currency", "foreign_currency"],
        "code_changes": ["exchange", "own_foreign_currency"],
    }
    return [s for s in triggers.get(key, []) if getattr(intent, s, False)]


def build_legal_case(question: str, project: Optional[Any] = None) -> LegalCase:
    """Pipeline dossier : profil → intentions → inférences → déductions → dossier."""
    profile = extract_legal_profile(question, project)
    intent_explicit = _extract_explicit_intents(question, profile)

    explicit_keys: Set[str] = {
        key for key in _INTENT_BOOL_FIELDS if getattr(intent_explicit, key, False)
    }

    case = LegalCase(
        question=question or "",
        profile=profile,
        intent=intent_explicit,
    )
    _populate_explicit_facts(case, intent_explicit, explicit_keys)

    before_business = LegalIntent(**{k: getattr(intent_explicit, k) for k in _INTENT_BOOL_FIELDS})
    intent_after_business = apply_business_inference(question, intent_explicit)
    _populate_business_inferred(case, before_business, intent_after_business)

    case.intent = intent_after_business
    apply_deduction_chains(case, question)

    intent_final = apply_negative_contexts(profile, case.intent)
    case.intent = intent_final
    case.negated = set(intent_final.negated)

    for key in list(case.facts):
        if key in case.negated or not getattr(intent_final, key, False):
            case.remove_fact(key)

    sync_intent_from_case(case)
    return case


def extract_legal_case(question: str, project: Optional[Any] = None) -> LegalCase:
    """Alias public — point d'entrée dossier juridique."""
    return build_legal_case(question, project)


def extract_legal_intent_from_case(case: LegalCase) -> LegalIntent:
    """Retourne l'intention synchronisée depuis le dossier."""
    if case.intent:
        return case.intent
    return IntentExtractor().extract(case.question, None)
