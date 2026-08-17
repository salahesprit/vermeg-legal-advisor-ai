"""Validation d'applicabilité juridique — raisonnement en 4 statuts.

Pipeline (indépendant du RAG) :
  1. Profil → intentions → profil juridique de l'avantage
  2. Validation ordonnée

Statuts :
  NON_APPLICABLE              — bénéficiaire incompatible
  CONDITIONNEL                — hard requirement absent (contexte principal manquant)
  APPLICABLE_SOUS_RESERVE     — hard OK, exigences administratives non vérifiables
  APPLICABLE                  — toutes les conditions établies explicitement
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, List, Optional, Tuple

from investment_engine.agents.base import (
    AdvantageTier,
    DomainKnowledge,
    LegalFactEntry,
)
from investment_engine.agents.legal_benefit import (
    ADMINISTRATIVE_VALIDATION,
    HARD_BENEFICIARY_KEYS,
    LEGAL_MODALITIES,
    REQUIRED_JUSTIFICATIFS,
    SOFT_BENEFICIARY_KEYS,
    LegalBenefit,
    conditional_reason_for_missing,
    humanize_admin,
    humanize_missing,
    infer_legal_benefit,
    reserved_reason_for_admin,
)
from investment_engine.agents.legal_intent import LegalIntent, extract_legal_intent
from investment_engine.agents.legal_profile_extractor import LegalUserProfile, extract_legal_profile
from investment_engine.agents.legal_case import LegalCase

APPLICABLE = "APPLICABLE"
APPLICABLE_SOUS_RESERVE = "APPLICABLE_SOUS_RESERVE"
CONDITIONNEL = "CONDITIONNEL"
NON_APPLICABLE = "NON_APPLICABLE"

CONFIDENCE_BASE = 70
CONFIDENCE_SOFT_STEP = 10

# Exigences administratives jamais déductibles de la seule question utilisateur
_NEVER_VERIFIABLE_ADMIN = frozenset({
    LEGAL_MODALITIES,
    REQUIRED_JUSTIFICATIFS,
    ADMINISTRATIVE_VALIDATION,
})


@dataclass
class UserContext:
    """Rétrocompatibilité — façade sur LegalIntent (sans inférence économique)."""

    is_tre: bool = False
    is_salarie: bool = False
    is_retraite: bool = False
    is_pme: bool = False
    is_startup: bool = False
    is_exportateur: bool = False
    is_totalement_exportatrice: bool = False
    has_investment_project: bool = False
    has_zdr: bool = False
    has_equipment: bool = False
    has_agriculture: bool = False
    has_renewable_energy: bool = False
    traits: List[str] = field(default_factory=list)

    def satisfies(self, key: str) -> bool:
        mapping = {
            "investissement": self.has_investment_project,
            "investment": self.has_investment_project,
            "zdr": self.has_zdr,
            "regional_development_zone": self.has_zdr,
            "exportateur": self.is_exportateur or self.is_totalement_exportatrice,
            "export": self.is_exportateur or self.is_totalement_exportatrice,
            "equipement": self.has_equipment,
            "equipment_purchase": self.has_equipment,
            "agriculture": self.has_agriculture,
            "energie_renouvelable": self.has_renewable_energy,
            "renewable_energy": self.has_renewable_energy,
            "salarie": self.is_salarie,
            "salary": self.is_salarie,
            "retraite": self.is_retraite,
            "retirement": self.is_retraite,
            "pme": self.is_pme,
            "sme": self.is_pme,
            "startup": self.is_startup,
            "tre": self.is_tre,
            "tourism_project": False,
            "company_creation": False,
        }
        return bool(mapping.get(key, False))


@dataclass
class ApplicabilityResult:
    status: str
    reason: str = ""
    score: int = 0
    unsatisfied_conditions: List[str] = field(default_factory=list)
    legal_conditions: List[str] = field(default_factory=list)
    administrative_conditions: List[str] = field(default_factory=list)
    matched_beneficiaries: List[str] = field(default_factory=list)
    required_beneficiaries: List[str] = field(default_factory=list)
    legal_benefit: Optional[LegalBenefit] = None
    legal_intent: Optional[LegalIntent] = None
    legal_case: Optional[LegalCase] = None


def _ctx_has(case: Optional[LegalCase], intent: LegalIntent, key: str) -> bool:
    if case is not None:
        return case.has(key)
    return intent.has(key)


def _intent_from_context(ctx: UserContext) -> LegalIntent:
    return LegalIntent(
        investment=ctx.has_investment_project,
        company_creation=False,
        salary=ctx.is_salarie,
        retirement=ctx.is_retraite,
        sme=ctx.is_pme,
        startup=ctx.is_startup,
        export=ctx.is_exportateur or ctx.is_totalement_exportatrice,
        tre=ctx.is_tre,
        personal=ctx.is_tre or ctx.is_salarie or ctx.is_retraite,
        regional_development_zone=ctx.has_zdr,
        equipment_purchase=ctx.has_equipment,
        agriculture=ctx.has_agriculture,
        renewable_energy=ctx.has_renewable_energy,
    )


def extract_user_context(question: str, project: Optional[Any] = None) -> UserContext:
    """Rétrocompatibilité — délègue à ``extract_legal_intent``."""
    intent = extract_legal_intent(question, project)
    traits = [str(t) for t in (getattr(project, "traits", None) or [])]
    return UserContext(
        is_tre=intent.tre,
        is_salarie=intent.salary,
        is_retraite=intent.retirement,
        is_pme=intent.sme,
        is_startup=intent.startup,
        is_exportateur=intent.export,
        is_totalement_exportatrice=bool(
            intent.export and "totalement exportatrice" in " ".join(traits).casefold()
        ),
        has_investment_project=intent.investment,
        has_zdr=intent.regional_development_zone,
        has_equipment=intent.equipment_purchase,
        has_agriculture=intent.agriculture,
        has_renewable_energy=intent.renewable_energy,
        traits=traits,
    )


def _profile_matches_beneficiary(
    ben: str,
    intent: LegalIntent,
    profile: Optional[LegalUserProfile],
    case: Optional[LegalCase] = None,
) -> bool:
    if _ctx_has(case, intent, ben):
        return True
    if not profile:
        return False
    mapping = {
        "tre": profile.tre,
        "sme": profile.sme,
        "startup": profile.entrepreneur,
        "export": profile.export_company,
        "salary": profile.employee,
        "retirement": profile.retiree,
        "natural_person": profile.natural_person,
    }
    return bool(mapping.get(ben, False))


def _check_beneficiary_compatibility(
    benefit: LegalBenefit,
    intent: LegalIntent,
    profile: Optional[LegalUserProfile],
    case: Optional[LegalCase] = None,
) -> Tuple[bool, List[str], List[str]]:
    """Étape 1 — compatibilité du bénéficiaire (hard vs soft)."""
    if not benefit.beneficiaries:
        return True, [], []

    hard_bens = [b for b in benefit.beneficiaries if b in HARD_BENEFICIARY_KEYS]
    soft_bens = [b for b in benefit.beneficiaries if b in SOFT_BENEFICIARY_KEYS]

    matched: List[str] = []
    for ben in benefit.beneficiaries:
        if _profile_matches_beneficiary(ben, intent, profile, case):
            matched.append(humanize_missing(ben, "beneficiary"))

    if hard_bens:
        if not any(_profile_matches_beneficiary(b, intent, profile, case) for b in hard_bens):
            missing = [humanize_missing(b, "beneficiary") for b in hard_bens]
            return False, matched, missing
        return True, matched, []

    if soft_bens:
        if not any(_profile_matches_beneficiary(b, intent, profile, case) for b in soft_bens):
            missing = [humanize_missing(b, "beneficiary") for b in soft_bens]
            return False, matched, missing
        return True, matched, []

    if matched:
        return True, matched, []
    missing = [humanize_missing(b, "beneficiary") for b in benefit.beneficiaries]
    return False, matched, missing


def _check_hard_requirements(
    benefit: LegalBenefit,
    intent: LegalIntent,
    case: Optional[LegalCase] = None,
) -> Tuple[bool, List[str], List[str]]:
    """Étape 2 — prérequis indispensables (hard)."""
    missing_keys: List[str] = []
    missing_labels: List[str] = []
    for key in benefit.all_hard_requirements():
        if not _ctx_has(case, intent, key):
            missing_keys.append(key)
            missing_labels.append(humanize_missing(key))
    return not missing_keys, missing_keys, missing_labels


def _admin_requirement_verified(
    key: str,
    intent: LegalIntent,
    case: Optional[LegalCase] = None,
) -> bool:
    """True uniquement si l'exigence administrative est explicitement établie."""
    if key in _NEVER_VERIFIABLE_ADMIN:
        return False
    return _ctx_has(case, intent, key)


def _check_administrative_requirements(
    benefit: LegalBenefit,
    intent: LegalIntent,
    case: Optional[LegalCase] = None,
) -> Tuple[List[str], List[str], List[str]]:
    """Étape 3 — exigences administratives non vérifiables depuis la question.

    Retourne (clés en attente, libellés en attente, libellés établis).
    """
    pending_keys: List[str] = []
    pending_labels: List[str] = []
    verified_labels: List[str] = []

    admin_keys = list(dict.fromkeys(benefit.administrative_requirements or []))
    if not admin_keys:
        return pending_keys, pending_labels, verified_labels

    for key in admin_keys:
        label = humanize_admin(key)
        if _admin_requirement_verified(key, intent, case):
            verified_labels.append(label)
        else:
            pending_keys.append(key)
            pending_labels.append(label)

    return pending_keys, pending_labels, verified_labels


def _compute_confidence(
    benefit: LegalBenefit,
    intent: LegalIntent,
    matched_bens: List[str],
    case: Optional[LegalCase] = None,
) -> int:
    score = CONFIDENCE_BASE
    soft_reqs = list(benefit.soft_requirements or [])
    if soft_reqs:
        satisfied = sum(1 for s in soft_reqs if _ctx_has(case, intent, s))
        score += int((satisfied / len(soft_reqs)) * (100 - CONFIDENCE_BASE))
    elif matched_bens:
        score = min(100, score + CONFIDENCE_SOFT_STEP)
    else:
        score = min(100, score + 5)
    return min(100, max(0, score))


def _build_conditional_reason(label: str, missing_keys: List[str], missing_labels: List[str]) -> str:
    return conditional_reason_for_missing(label, missing_keys, missing_labels)


def _build_non_applicable_reason(label: str, missing_bens: List[str]) -> str:
    ben_text = ", ".join(missing_bens) if missing_bens else "un autre profil de bénéficiaire"
    return (
        f"« {label} » concerne {ben_text}, "
        "ce qui ne correspond pas au profil décrit dans votre question."
    )


def _build_applicable_reason(
    label: str,
    matched_bens: List[str],
    score: int,
) -> str:
    if matched_bens:
        profil = ", ".join(matched_bens)
        return (
            f"« {label} » paraît applicable à votre profil ({profil}) "
            f"et l'ensemble des conditions juridiques principales est établi "
            f"(confiance : {score}/100)."
        )
    return (
        f"« {label} » — l'ensemble des conditions juridiques principales est établi "
        f"(confiance : {score}/100)."
    )


def evaluate_entry_applicability(
    entry: LegalFactEntry,
    question: str,
    project: Optional[Any] = None,
    *,
    user_ctx: Optional[UserContext] = None,
    legal_intent: Optional[LegalIntent] = None,
    legal_profile: Optional[LegalUserProfile] = None,
    legal_case: Optional[LegalCase] = None,
) -> ApplicabilityResult:
    """Évalue l'applicabilité à partir du dossier juridique du demandeur."""
    if not entry or entry.fact_type not in ("advantage", "beneficiary"):
        return ApplicabilityResult(status=APPLICABLE, score=100)

    if legal_case is None:
        from investment_engine.agents.legal_case_builder import build_legal_case
        legal_case = build_legal_case(question, project)

    profile = legal_profile or legal_case.profile or extract_legal_profile(question, project)
    intent = legal_intent or legal_case.intent or extract_legal_intent(question, project)
    if user_ctx and not legal_intent:
        intent = _intent_from_context(user_ctx)

    benefit = infer_legal_benefit(entry)
    label = benefit.label

    ben_ok, matched_bens, missing_bens = _check_beneficiary_compatibility(
        benefit, intent, profile, legal_case,
    )
    if not ben_ok:
        return ApplicabilityResult(
            status=NON_APPLICABLE,
            score=0,
            reason=_build_non_applicable_reason(label, missing_bens),
            unsatisfied_conditions=missing_bens,
            required_beneficiaries=benefit.beneficiaries,
            legal_benefit=benefit,
            legal_intent=intent,
            legal_case=legal_case,
        )

    hard_ok, missing_hard_keys, missing_hard_labels = _check_hard_requirements(
        benefit, intent, legal_case,
    )
    if not hard_ok:
        return ApplicabilityResult(
            status=CONDITIONNEL,
            score=_compute_confidence(benefit, intent, matched_bens, legal_case),
            reason=_build_conditional_reason(label, missing_hard_keys, missing_hard_labels),
            unsatisfied_conditions=missing_hard_labels,
            legal_conditions=benefit.display_conditions(),
            required_beneficiaries=benefit.beneficiaries,
            matched_beneficiaries=matched_bens,
            legal_benefit=benefit,
            legal_intent=intent,
            legal_case=legal_case,
        )

    legal_conditions = benefit.display_conditions()
    _, pending_admin_labels, _ = _check_administrative_requirements(
        benefit, intent, legal_case,
    )

    score = _compute_confidence(benefit, intent, matched_bens, legal_case)

    if pending_admin_labels:
        admin_for_display = benefit.display_administrative_conditions() or pending_admin_labels
        return ApplicabilityResult(
            status=APPLICABLE_SOUS_RESERVE,
            score=score,
            reason=reserved_reason_for_admin(label, admin_for_display),
            unsatisfied_conditions=[],
            legal_conditions=legal_conditions,
            administrative_conditions=admin_for_display,
            matched_beneficiaries=matched_bens,
            required_beneficiaries=benefit.beneficiaries,
            legal_benefit=benefit,
            legal_intent=intent,
            legal_case=legal_case,
        )

    return ApplicabilityResult(
        status=APPLICABLE,
        score=score,
        reason=_build_applicable_reason(label, matched_bens, score),
        unsatisfied_conditions=[],
        legal_conditions=legal_conditions,
        administrative_conditions=[],
        matched_beneficiaries=matched_bens,
        required_beneficiaries=benefit.beneficiaries,
        legal_benefit=benefit,
        legal_intent=intent,
        legal_case=legal_case,
    )


def annotate_entry_applicability(
    entry: LegalFactEntry,
    question: str,
    project: Optional[Any] = None,
    *,
    user_ctx: Optional[UserContext] = None,
    legal_intent: Optional[LegalIntent] = None,
) -> ApplicabilityResult:
    """Annote un LegalFactEntry avec statut, score et raison."""
    profile = extract_legal_profile(question, project)
    intent = legal_intent or extract_legal_intent(question, project)
    result = evaluate_entry_applicability(
        entry,
        question,
        project,
        user_ctx=user_ctx,
        legal_intent=intent,
        legal_profile=profile,
    )
    entry.applicability_status = result.status
    entry.applicability_reason = result.reason
    entry.unsatisfied_conditions = list(result.unsatisfied_conditions)
    entry.applicability_score = result.score
    return result


def annotate_advantages(
    entries: Iterable[LegalFactEntry],
    question: str,
    project: Optional[Any] = None,
) -> LegalIntent:
    """Annote une liste d'avantages via dossier + graphe de dépendances."""
    from investment_engine.agents.legal_advantage_graph import evaluate_advantages_with_case

    adv_entries = [
        e for e in (entries or [])
        if e and e.fact_type in ("advantage", "beneficiary")
    ]
    if not adv_entries:
        return extract_legal_intent(question, project)
    case, _ = evaluate_advantages_with_case(adv_entries, question, project)
    return case.intent or extract_legal_intent(question, project)


def partition_by_applicability(
    entries: Iterable[LegalFactEntry],
) -> Tuple[
    List[LegalFactEntry],
    List[LegalFactEntry],
    List[LegalFactEntry],
    List[LegalFactEntry],
]:
    """Retourne (applicable, sous_réserve, conditionnel, non_applicable)."""
    applicable: List[LegalFactEntry] = []
    reserved: List[LegalFactEntry] = []
    conditional: List[LegalFactEntry] = []
    excluded: List[LegalFactEntry] = []
    for entry in entries or []:
        if not entry:
            continue
        status = getattr(entry, "applicability_status", None) or APPLICABLE
        if status == NON_APPLICABLE:
            excluded.append(entry)
        elif status == CONDITIONNEL:
            conditional.append(entry)
        elif status == APPLICABLE_SOUS_RESERVE:
            reserved.append(entry)
        else:
            applicable.append(entry)
    return applicable, reserved, conditional, excluded


def apply_applicability_to_domain_views(
    domain_views: List[DomainKnowledge],
    question: str,
    project: Optional[Any] = None,
) -> Tuple[List[LegalFactEntry], List[LegalFactEntry], List[LegalFactEntry]]:
    all_entries: List[LegalFactEntry] = []
    for view in domain_views or []:
        all_entries.extend(view.advantages or [])
    annotate_advantages(all_entries, question, project)
    conditional: List[LegalFactEntry] = []
    reserved: List[LegalFactEntry] = []
    excluded: List[LegalFactEntry] = []
    for view in domain_views or []:
        applicable, res, cond, excl = partition_by_applicability(view.advantages or [])
        view.advantages = applicable + res
        conditional.extend(cond)
        reserved.extend(res)
        excluded.extend(excl)
    return conditional, reserved, excluded


def filter_tiers_to_applicable(tiers: List[AdvantageTier]) -> List[AdvantageTier]:
    """Conserve uniquement les avantages strictement APPLICABLE dans les tiers."""
    out: List[AdvantageTier] = []
    for tier in tiers or []:
        filtered = [
            e for e in (tier.entries or [])
            if getattr(e, "applicability_status", APPLICABLE) == APPLICABLE
        ]
        if filtered:
            out.append(
                AdvantageTier(
                    tier=tier.tier,
                    label=tier.label,
                    stars=tier.stars,
                    entries=filtered,
                )
            )
    return out
