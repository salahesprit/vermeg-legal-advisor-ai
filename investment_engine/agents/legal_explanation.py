"""Explications juridiques argumentées — narratives partagées et par avantage."""

from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from investment_engine.agents.legal_case import DEDUCED, EXPLICIT, INFERRED, LegalCase
from investment_engine.agents.legal_intent import LegalIntent
from investment_engine.agents.legal_reasoning_rules import FACT_LABELS, dedupe_strings

# Narratives partagées — expliquées UNE seule fois dans le dossier
_SHARED_NARRATIVES: List[Dict] = [
    {
        "fact": "investment",
        "requires_any": ("company_creation", "industry_project", "tourism_project", "export"),
        "text": (
            "La création ou l'implantation d'une activité économique constitue "
            "juridiquement un projet d'investissement."
        ),
        "text_industry": (
            "La création d'une entreprise industrielle constitue un projet d'investissement."
        ),
    },
    {
        "fact": "economic_activity",
        "requires_any": ("company_creation", "industry_project"),
        "text": (
            "La création d'entreprise implique une activité économique au sens des textes "
            "d'incitation."
        ),
    },
    {
        "fact": "import_activity",
        "requires_any": ("equipment_purchase", "industry_project"),
        "text": (
            "L'importation d'équipements est explicitement mentionnée et relève des opérations "
            "douanières liées au projet."
        ),
    },
    {
        "fact": "exchange",
        "requires_any": ("own_foreign_currency", "import_activity"),
        "text": (
            "Le financement en devises propres et/ou l'importation impliquent des opérations "
            "relevant du Code des changes."
        ),
    },
]

_CERTAINTY_PREFIX = {
    EXPLICIT: "✓",
    DEDUCED: "✓",
    INFERRED: "≈",
}


def build_shared_narratives(case: LegalCase) -> List[str]:
    """Construit les explications juridiques communes au dossier (sans redondance)."""
    narratives: List[str] = []
    used_facts: Set[str] = set()

    for spec in _SHARED_NARRATIVES:
        fact_key = spec["fact"]
        if fact_key in used_facts or not case.has(fact_key):
            continue
        triggers = spec.get("requires_any", ())
        if triggers and not any(case.has(t) for t in triggers):
            continue

        if fact_key == "investment" and case.has("industry_project") and case.has("company_creation"):
            text = spec.get("text_industry", spec["text"])
        else:
            text = spec["text"]

        certainty = case.get_certainty(fact_key)
        if certainty == EXPLICIT:
            continue  # fait explicite — pas besoin de narrative déductive

        narratives.append(text)
        used_facts.add(fact_key)

    case.shared_narratives = dedupe_strings(narratives)
    return case.shared_narratives


def _fact_line(case: LegalCase, key: str, *, referenced: bool = False) -> str:
    fact = case.get_fact(key)
    label = fact.label if fact else FACT_LABELS.get(key, key.replace("_", " "))
    prefix = _CERTAINTY_PREFIX.get(fact.certainty if fact else DEDUCED, "✓")
    if referenced and fact and fact.certainty == DEDUCED:
        return f"→ {label} (cf. dossier)"
    return f"{prefix} {label}"


def build_applicable_explanation(
    label: str,
    case: LegalCase,
    matched_beneficiaries: List[str] | None = None,
    *,
    required_keys: Optional[List[str]] = None,
    sources: Optional[List[str]] = None,
) -> List[str]:
    """Justification juridique pour un avantage APPLICABLE."""
    lines: List[str] = []

    if case.shared_narratives:
        lines.append("Raisonnement juridique :")
        lines.extend(case.shared_narratives)
        lines.append("")

    if matched_beneficiaries:
        lines.append(f"✓ profil du demandeur : {', '.join(matched_beneficiaries[:2])}")

    relevant = required_keys or _relevant_facts_for_advantage(label, case)
    explicit_facts = [k for k in relevant if case.has(k) and case.get_certainty(k) == EXPLICIT]
    deduced_facts = [
        k for k in relevant
        if case.has(k) and case.get_certainty(k) in (DEDUCED, INFERRED)
        and k not in explicit_facts
    ]

    if explicit_facts:
        lines.append("Votre question confirme :")
        for key in explicit_facts:
            lines.append(_fact_line(case, key))

    referenced: Set[str] = set()
    for narrative in case.shared_narratives:
        for key in deduced_facts:
            if key in referenced:
                continue
            fact = case.get_fact(key)
            if fact and fact.certainty == DEDUCED and fact.derived_from:
                lines.append(_fact_line(case, key, referenced=True))
                referenced.add(key)

    remaining_deduced = [k for k in deduced_facts if k not in referenced]
    if remaining_deduced:
        lines.append("Éléments juridiquement établis :")
        for key in remaining_deduced:
            lines.append(_fact_line(case, key))

    if sources:
        src_text = ", ".join(sources[:3])
        lines.append(f"Fondement : {src_text}.")

    lines.append(
        "Ces éléments satisfont les conditions juridiques principales. "
        "Les formalités administratives relèvent de l'instruction du dossier "
        "sans remettre en cause l'applicabilité du dispositif."
    )
    return dedupe_strings(lines)


def build_reserved_explanation(
    case: LegalCase,
    administrative_conditions: List[str],
    matched_beneficiaries: List[str] | None = None,
    *,
    advantage_label: str = "",
    sources: Optional[List[str]] = None,
) -> Tuple[str, List[str]]:
    """Justification pour APPLICABLE_SOUS_RESERVE."""
    summary = (
        "Le projet et le contexte juridique principal sont établis dans votre dossier. "
        "Les vérifications restantes sont uniquement administratives."
    )
    lines: List[str] = []

    if case.shared_narratives:
        lines.append("Le moteur considère que :")
        lines.extend(case.shared_narratives)

    if matched_beneficiaries:
        lines.append(f"✓ profil : {', '.join(matched_beneficiaries[:2])}")

    established = [
        k for k in case.established_keys()
        if k in ("investment", "equipment_purchase", "import_activity", "company_creation")
    ]
    if established:
        for key in established[:5]:
            lines.append(_fact_line(case, key))

    if administrative_conditions:
        lines.append("Vérifications administratives restantes :")
        for cond in administrative_conditions:
            lines.append(f"• {cond}")

    if sources:
        lines.append(f"Textes : {', '.join(sources[:2])}.")

    return summary, dedupe_strings(lines)


def build_established_facts(case: LegalCase, *, prefix: str = "✓ ") -> List[str]:
    """Liste des faits établis pour affichage."""
    facts: List[str] = []
    for key in case.established_keys():
        fact = case.get_fact(key)
        label = fact.label if fact else FACT_LABELS.get(key, key.replace("_", " "))
        facts.append(f"{prefix}{label}")
    return dedupe_strings(facts)


def build_dossier_summary(case: LegalCase) -> List[str]:
    """Résumé du dossier juridique pour l'avis global."""
    lines: List[str] = ["**Dossier juridique du demandeur**", ""]
    build_shared_narratives(case)

    if case.shared_narratives:
        lines.extend(case.shared_narratives)
        lines.append("")

    explicit = [k for k in case.established_keys() if case.get_certainty(k) == EXPLICIT]
    if explicit:
        lines.append("Faits explicitement mentionnés :")
        for key in explicit:
            lines.append(_fact_line(case, key))
        lines.append("")

    return lines


def _relevant_facts_for_advantage(label: str, case: LegalCase) -> List[str]:
    ln = label.casefold()
    keys: List[str] = []
    if "developpement regional" in ln or "zdr" in ln:
        keys.extend(["company_creation", "investment", "regional_development_zone", "industry_project"])
    if "equipement" in ln or "import" in ln:
        keys.extend(["investment", "equipment_purchase", "import_activity"])
    if "etude" in ln:
        keys.append("study_project")
    if "valeur ajoutee" in ln or "valeur ajoutée" in ln:
        keys.append("value_added_growth")
    if not keys:
        keys = case.established_keys()[:8]
    return keys


# Rétrocompatibilité LegalIntent
def build_applicable_explanation_from_intent(
    label: str,
    intent: LegalIntent,
    matched_beneficiaries: List[str] | None = None,
) -> List[str]:
    from investment_engine.agents.legal_case_builder import build_legal_case

    case = build_legal_case("", None)
    case.intent = intent
    for key, val in intent.to_dict().items():
        attr = key if key != "SME" else "sme"
        if val and hasattr(intent, attr):
            case.set_fact(
                attr if attr != "VAT" else "vat",
                FACT_LABELS.get(attr, attr),
                EXPLICIT,
            )
    build_shared_narratives(case)
    return build_applicable_explanation(label, case, matched_beneficiaries)
