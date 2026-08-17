"""Graphe de dépendances entre avantages — renforcement croisé du dossier."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from investment_engine.agents.base import LegalFactEntry
from investment_engine.agents.legal_applicability import (
    APPLICABLE,
    APPLICABLE_SOUS_RESERVE,
    CONDITIONNEL,
    ApplicabilityResult,
)
from investment_engine.agents.legal_case import DEDUCED, LegalCase
from investment_engine.agents.legal_reasoning_rules import FACT_LABELS

# Avantage (pattern normalisé) → faits qu'il confirme juridiquement si applicable
_ADVANTAGE_CONFIRMS: Dict[str, Tuple[str, ...]] = {
    "prime de developpement regional": (
        "investment",
        "regional_development_zone",
        "business_project",
    ),
    "developpement regional": (
        "investment",
        "regional_development_zone",
    ),
    "importation biens d equipement": (
        "investment",
        "equipment_purchase",
        "import_activity",
    ),
    "importation de biens d equipement": (
        "investment",
        "equipment_purchase",
        "import_activity",
    ),
    "suspension tva": (
        "equipment_purchase",
        "investment",
    ),
    "aide financiere a l investissement": ("investment",),
    "incitations financieres": ("investment",),
    "prime pme": ("company_creation", "sme"),
    "totalement exportatr": ("export", "investment"),
}

# Avantage applicable → renforce d'autres faits (sans les créer seuls)
_ADVANTAGE_REINFORCES: Dict[str, Tuple[str, ...]] = {
    "prime de developpement regional": ("equipment_purchase", "import_activity", "customs"),
    "importation biens d equipement": ("customs", "investment"),
    "importation de biens d equipement": ("customs", "investment"),
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _match_advantage_pattern(label: str) -> Optional[str]:
    ln = _normalize(label)
    for pattern in sorted(_ADVANTAGE_CONFIRMS, key=len, reverse=True):
        if pattern in ln:
            return pattern
    return None


def apply_advantage_graph_reinforcement(
    case: LegalCase,
    entries: List[LegalFactEntry],
    results: List[Tuple[LegalFactEntry, ApplicabilityResult]],
) -> LegalCase:
    """Si un avantage est applicable, confirme les faits juridiques associés dans le dossier."""
    for entry, result in results:
        if result.status not in (APPLICABLE, APPLICABLE_SOUS_RESERVE):
            continue
        label = (entry.label or entry.text or "").strip()
        pattern = _match_advantage_pattern(label)
        if not pattern:
            continue

        confirms = _ADVANTAGE_CONFIRMS.get(pattern, ())
        for key in confirms:
            if case.has(key):
                continue
            case.set_fact(
                key,
                FACT_LABELS.get(key, key.replace("_", " ")),
                DEDUCED,
                derived_from=[f"advantage:{label}"],
                rule_id=f"advantage_graph:{pattern}",
                confirmed_by_advantage=label,
            )

        reinforces = _ADVANTAGE_REINFORCES.get(pattern, ())
        for key in reinforces:
            if case.has(key):
                fact = case.get_fact(key)
                if fact and not fact.confirmed_by_advantage:
                    fact.confirmed_by_advantage = label
                continue
            if case.intent and case.intent.has(key):
                case.set_fact(
                    key,
                    FACT_LABELS.get(key, key.replace("_", " ")),
                    DEDUCED,
                    derived_from=[f"advantage_reinforce:{label}"],
                    rule_id=f"advantage_reinforce:{pattern}",
                    confirmed_by_advantage=label,
                )

    return case


def evaluate_advantages_with_case(
    entries: List[LegalFactEntry],
    question: str,
    project,
    *,
    case: Optional[LegalCase] = None,
) -> Tuple[LegalCase, List[Tuple[LegalFactEntry, ApplicabilityResult]]]:
    """Évaluation en deux passes : dossier → avantages → renforcement graphe → réévaluation."""
    from investment_engine.agents.legal_applicability import evaluate_entry_applicability
    from investment_engine.agents.legal_case_builder import build_legal_case

    dossier = case or build_legal_case(question, project)
    results: List[Tuple[LegalFactEntry, ApplicabilityResult]] = []

    for entry in entries or []:
        if not entry or entry.fact_type not in ("advantage", "beneficiary"):
            continue
        result = evaluate_entry_applicability(
            entry, question, project, legal_case=dossier,
        )
        results.append((entry, result))

    dossier = apply_advantage_graph_reinforcement(dossier, entries, results)

    upgraded: List[Tuple[LegalFactEntry, ApplicabilityResult]] = []
    for entry, result in results:
        if result.status == CONDITIONNEL:
            new_result = evaluate_entry_applicability(
                entry, question, project, legal_case=dossier,
            )
            if new_result.status != result.status:
                upgraded.append((entry, new_result))
                result = new_result
        entry.applicability_status = result.status
        entry.applicability_reason = result.reason
        entry.unsatisfied_conditions = list(result.unsatisfied_conditions)
        entry.applicability_score = result.score

    if upgraded:
        dossier = apply_advantage_graph_reinforcement(dossier, entries, upgraded)

    return dossier, results
