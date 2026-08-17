"""AnswerFilter — cohérence du rendu pour les branches juridiques rejetées.

Pipeline :
  LegalApplicability → AnswerFilter → Render

Si une branche est explicitement rejetée (entretien / dossier) :
- les avantages présentés comme APPLICABLE de cette branche sont
  rétrogradés en CONDITIONNEL (droit potentiel, profil incomplet) ;
- les CONDITIONNEL / SOUS_RESERVE sont conservés ;
- les NON_APPLICABLE (incompatibilité juridique) restent distincts ;
- seules les obligations / conditions orphelines de branche sont purgées.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from investment_engine.agents.base import (
    AdvantageApplicability,
    ConditionalAdvantage,
    ExclusionReasoning,
    LegalReasoning,
    LegalRisk,
    ReservedAdvantage,
)
from investment_engine.agents.legal_benefit import infer_legal_benefit
from investment_engine.agents.legal_case import LegalCase
from investment_engine.agents.legal_interview import _is_negative_investment_answer

# Branche racine → faits / exigences qui en dépendent
_BRANCH_DEPENDENT_FACTS: Dict[str, Tuple[str, ...]] = {
    "investment": (
        "investment",
        "equipment_purchase",
        "equipment_eligibility",
        "investment_agreement",
        "tourism_project",
        "industry_project",
        "renewable_energy",
        "agriculture",
        "regional_development_zone",
        "study_project",
        "value_added_growth",
        "company_creation",
        "sme",
        "startup",
        "export",
    ),
    "import_activity": (
        "import_activity",
        "equipment_purchase",
        "equipment_eligibility",
        "customs",
    ),
    "export": ("export",),
    "company_creation": ("company_creation", "sme", "startup"),
    "tourism_project": ("tourism_project",),
    "exchange": ("exchange", "foreign_currency", "own_foreign_currency", "code_changes"),
}

# Patterns textuels liés à une branche rejetée (conditions / libellés)
_BRANCH_TEXT_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "investment": (
        r"projet\s+d['']?investissement",
        r"investissement\s+[eé]ligible",
        r"\binvestissement\b",
        r"acquisition\s+d['']?[eé]quipements?",
        r"[eé]quipements?",
        r"importation\s+de\s+biens",
        r"biens\s+d['']?[eé]quipement",
        r"tva\s+[eé]quipements?",
        r"suspension\s+de\s+tva",
        r"prime\s+(pme|de\s+d[eé]veloppement|des?\s+[eé]tudes|[àa]\s+l['']?investissement)",
        r"primes?\s+d['']?investissement",
        r"aide\s+financi[eè]re\s+[àa]\s+l['']?investissement",
        r"zone\s+de\s+d[eé]veloppement\s+r[eé]gional",
        r"\bzdr\b",
        r"valeur\s+ajout",
        r"cr[ée]ation\s+d['']?entreprise",
        r"projet\s+industriel",
        r"projet\s+touristique",
        r"activit[eé]\s+exportat",
        r"modalit",
        r"[eé]ligibilit",
        r"conditions?\s+d['']?[eé]ligibilit",
        r"respect(?:er)?\s+(?:des\s+|les\s+)?conditions",
        r"respecter\s+les\s+modalit",
        r"justificatifs?\s+requis",
        r"textes?\s+applicables",
        r"cessation|arr[eê]t.{0,25}(?:activit|projet)",
        r"perte.{0,30}(?:avantage|b[eé]n[eé]fice|incitation|prime)",
        r"activit[eé].{0,20}projet",
        r"retrait.{0,25}(?:avantage|b[eé]n[eé]fice|prime)",
    ),
    "import_activity": (
        r"importation",
        r"douan",
        r"biens\s+d['']?[eé]quipement",
        r"[eé]quipements?",
    ),
    "export": (
        r"exportat",
        r"totalement\s+exportat",
    ),
    "company_creation": (
        r"cr[ée]ation\s+d['']?entreprise",
        r"\bpme\b",
        r"startup",
    ),
    "tourism_project": (
        r"tourist",
    ),
    "exchange": (
        r"code\s+des\s+changes",
        r"devises?",
        r"change\b",
        r"rapatriement",
        r"transfert\s+de\s+fonds",
    ),
}

# Formulations orphelines à supprimer si la branche investissement est rejetée
# (plus aucun avantage d'investissement conservé pour les justifier)
_INVESTMENT_ORPHAN_ADMIN: Tuple[str, ...] = (
    r"modalit",
    r"[eé]ligibilit",
    r"justificatif",
    r"textes?\s+applicables",
    r"respect(?:er)?\s+(?:des\s+|les\s+)?conditions",
    r"appui\s+du\s+dossier",
    r"appr[eé]ciation\s+de\s+l['']?administration",
    r"effectivit[eé]\s+des\s+avantages",
    r"cessation|arr[eê]t.{0,25}(?:activit|projet)",
    r"perte.{0,30}(?:avantage|b[eé]n[eé]fice)",
    r"activit[eé].{0,20}projet",
)

NO_APPLICABLE_ADVANTAGE_MESSAGE = (
    "Les textes consultés ne prévoient pas d'avantage particulier dans la situation décrite."
)

EXCHANGE_ONLY_OBLIGATIONS_MESSAGE = (
    "Les textes consultés encadrent uniquement les obligations générales "
    "sans accorder d'avantage spécifique."
)

# Réponses d'entretien → branche racine rejetée
_ANSWER_FIELD_BRANCH: Dict[str, str] = {
    "has_investment": "investment",
    "situation_tre": "investment",
    "has_company_creation": "company_creation",
    "export_activity": "export",
    "export_totale": "export",
    "import_investisseur": "import_activity",
    "import_projet": "import_activity",
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _is_negative_answer(raw: str) -> bool:
    rn = _normalize(raw or "")
    if not rn:
        return False
    if rn.startswith("oui"):
        return False
    return (
        rn.startswith("non")
        or "personnel" in rn
        or "fiscal" in rn
        or "salari" in rn
        or rn in ("hors zdr", "je ne sais pas")
    )


def detect_rejected_branches(
    legal_case: Optional[LegalCase] = None,
    answers: Optional[Dict[str, str]] = None,
) -> Set[str]:
    """Identifie les branches / faits explicitement rejetés (pas seulement absents)."""
    rejected: Set[str] = set()
    answers = dict(answers or {})

    if legal_case is not None:
        rejected.update(legal_case.negated or set())
        if legal_case.intent and legal_case.intent.negated:
            rejected.update(legal_case.intent.negated)

    for field_id, branch in _ANSWER_FIELD_BRANCH.items():
        raw = answers.get(field_id) or ""
        if not raw or raw in ("__pending__", "placeholder", "__answered__"):
            continue
        if field_id in ("has_investment", "situation_tre"):
            if _is_negative_investment_answer(raw):
                rejected.add(branch)
        elif _is_negative_answer(raw):
            rejected.add(branch)

    for key in ("cadre_juridique_choix", "cadre_juridique"):
        raw = answers.get(key) or ""
        if not raw or raw in ("__pending__", "placeholder", "__answered__"):
            continue
        rn = _normalize(raw)
        if "tous" in rn:
            break
        if "invest" in rn or "creation" in rn or (
            "entreprise" in rn and "salari" not in rn
        ):
            break
        rejected.add("investment")
        break

    # Négation textuelle dans la question enrichie
    qn = _normalize((legal_case.question if legal_case else "") or "")
    if re.search(
        r"(pas|sans|aucun)\s+(de\s+)?projet\s+d['']?investissement|"
        r"n['']ai\s+pas\s+de\s+projet\s+d['']?investissement|"
        r"sans\s+investissement",
        qn,
    ):
        rejected.add("investment")

    # Cascade : branche racine → faits dépendants
    expanded: Set[str] = set(rejected)
    for root in list(rejected):
        for dep in _BRANCH_DEPENDENT_FACTS.get(root, (root,)):
            expanded.add(dep)
    return expanded


def apply_rejected_branches_to_case(
    legal_case: LegalCase,
    answers: Optional[Dict[str, str]] = None,
) -> LegalCase:
    """Marque dans le dossier les faits appartenant aux branches rejetées."""
    rejected = detect_rejected_branches(legal_case, answers)
    if rejected:
        legal_case.negate(*sorted(rejected))
    return legal_case


def _text_belongs_to_rejected(text: str, rejected: Set[str]) -> bool:
    if not text or not rejected:
        return False
    rn = _normalize(text)
    # Conserver les phrases narratives qui nient la branche (pas les libellés courts)
    if len(rn.split()) > 12 and re.search(
        r"(pas|sans|aucun|n['']est\s+pas|ne\s+dispose\s+pas|"
        r"n['']a\s+pas|hors\s+sujet|rejet[ée]?)",
        rn,
    ):
        # Sauf si la phrase porte encore un dispositif d'investissement concret
        if not re.search(
            r"importation\s+de\s+biens|suspension\s+de\s+tva|prime\s+|équipement",
            rn,
        ):
            return False
    for root, patterns in _BRANCH_TEXT_PATTERNS.items():
        if root not in rejected:
            continue
        for pat in patterns:
            if re.search(pat, rn):
                return True
    # Orphelins admin si investissement rejeté
    if "investment" in rejected:
        for pat in _INVESTMENT_ORPHAN_ADMIN:
            if re.search(pat, rn):
                return True
    return False


def _advantage_belongs_to_rejected(label: str, rejected: Set[str]) -> bool:
    if not label or not rejected:
        return False
    if _text_belongs_to_rejected(label, rejected):
        return True
    try:
        from investment_engine.agents.base import LegalFactEntry

        benefit = infer_legal_benefit(
            LegalFactEntry(text=label, label=label, fact_type="advantage")
        )
        reqs = set(benefit.resolve_blocking_facts() or []) | set(
            benefit.hard_requirements or []
        )
        if reqs & rejected:
            return True
    except Exception:
        pass
    return False


def _filter_strings(items: Iterable[str], rejected: Set[str]) -> List[str]:
    out: List[str] = []
    for item in items or []:
        text = (item or "").strip()
        if not text:
            continue
        if _text_belongs_to_rejected(text, rejected):
            continue
        out.append(text)
    return out


def has_retained_advantages(reasoning: LegalReasoning) -> bool:
    """True s'il reste au moins un avantage exploitable après filtrage."""
    applicable = [
        a
        for a in (reasoning.advantage_applicability or [])
        if getattr(a, "status", "APPLICABLE") == "APPLICABLE"
    ]
    return bool(
        applicable
        or (reasoning.reserved_advantages or [])
        or (reasoning.conditional_advantages or [])
    )


def _retained_advantage_labels(reasoning: LegalReasoning) -> List[str]:
    labels: List[str] = []
    for adv in reasoning.advantage_applicability or []:
        if getattr(adv, "status", "APPLICABLE") == "APPLICABLE":
            labels.append(adv.advantage_label)
    for adv in reasoning.reserved_advantages or []:
        labels.append(adv.advantage_label)
    for adv in reasoning.conditional_advantages or []:
        labels.append(adv.advantage_label)
    return labels


def _loss_risks_from_domain_views(
    reasoning: LegalReasoning,
    domain_views: Optional[List[Any]],
) -> List[LegalRisk]:
    """Risques de perte d'avantages liés aux dispositifs encore retenus."""
    retained = {_normalize(l) for l in _retained_advantage_labels(reasoning)}
    if not retained or not domain_views:
        return []

    risks: List[LegalRisk] = []
    for view in domain_views:
        view_labels = {
            _normalize((e.label or e.text or ""))
            for e in (getattr(view, "advantages", None) or [])
        }
        if not (view_labels & retained):
            continue
        for entry in getattr(view, "loss_of_benefits", None) or []:
            label = (getattr(entry, "label", None) or getattr(entry, "text", None) or "").strip().rstrip(".")
            if not label:
                continue
            risks.append(
                LegalRisk(
                    description=f"Perte des avantages en cas de : {label.lower()}.",
                    category="cessation",
                )
            )
    return risks


def _rebuild_risks_for_retained(
    reasoning: LegalReasoning,
    *,
    ancillary_obligations: Optional[List[Any]] = None,
    legal_conflicts: Optional[List[Any]] = None,
    domain_views: Optional[List[Any]] = None,
) -> List[LegalRisk]:
    """Risques dérivés uniquement des avantages conservés."""
    risks: List[LegalRisk] = list(
        _loss_risks_from_domain_views(reasoning, domain_views)
    )
    ex = reasoning.exchange_reasoning
    if ex and getattr(ex, "active", False) and ancillary_obligations:
        risks.append(
            LegalRisk(
                description=(
                    "Les obligations du code des changes demeurent applicables "
                    "indépendamment des régimes d'incitation."
                ),
                category="exchange",
            )
        )
    if legal_conflicts:
        risks.append(
            LegalRisk(
                description=(
                    "Un contrôle approfondi de l'administration peut être nécessaire "
                    "en raison de divergences entre textes."
                ),
                category="administration",
            )
        )
    risks.append(
        LegalRisk(
            description=(
                "L'effectivité des avantages reste subordonnée au respect "
                "des conditions et à l'appréciation de l'administration."
            ),
            category="administration",
        )
    )
    return risks[:5]


def _rebuild_exchange_only_risks(
    reasoning: LegalReasoning,
    *,
    ancillary_obligations: Optional[List[Any]] = None,
) -> List[LegalRisk]:
    """Risques lorsqu'aucun avantage n'est retenu mais le change peut s'appliquer."""
    ex = reasoning.exchange_reasoning
    if ex and getattr(ex, "active", False) and ancillary_obligations:
        return [
            LegalRisk(
                description=(
                    "Les obligations du code des changes demeurent applicables."
                ),
                category="exchange",
            )
        ]
    return []


def rebuild_derived_sections(
    reasoning: LegalReasoning,
    *,
    ancillary_obligations: Optional[List[Any]] = None,
    legal_conflicts: Optional[List[Any]] = None,
    domain_views: Optional[List[Any]] = None,
) -> LegalReasoning:
    """Reconstruit conditions / limites / risques depuis les avantages conservés."""
    reasoning.conditions = rebuild_conditions_from_retained(reasoning)

    if not has_retained_advantages(reasoning):
        reasoning.limitations = []
        reasoning.risks = _rebuild_exchange_only_risks(
            reasoning, ancillary_obligations=ancillary_obligations
        )
        if reasoning.exchange_reasoning and getattr(
            reasoning.exchange_reasoning, "active", False
        ):
            reasoning.conclusion = [EXCHANGE_ONLY_OBLIGATIONS_MESSAGE]
        else:
            reasoning.conclusion = [NO_APPLICABLE_ADVANTAGE_MESSAGE]
        return reasoning

    reasoning.limitations = []
    reasoning.risks = _rebuild_risks_for_retained(
        reasoning,
        ancillary_obligations=ancillary_obligations,
        legal_conflicts=legal_conflicts,
        domain_views=domain_views,
    )
    return reasoning


def finalize_report_after_filter(report: Any, reasoning: LegalReasoning) -> Any:
    """Purge les sections orphelines si aucun avantage n'est retenu."""
    if report is None:
        return report

    has_adv = bool(
        getattr(report, "applicable_advantages", None)
        or getattr(report, "reserved_advantages", None)
        or getattr(report, "conditional_advantages", None)
    )
    if has_adv:
        # Droits potentiels présents → jamais conclure « aucun avantage »
        report.conclusion = [
            c
            for c in (report.conclusion or [])
            if NO_APPLICABLE_ADVANTAGE_MESSAGE.casefold() not in (c or "").casefold()
        ]
        return report

    report.limitations = []
    report.remaining_conditions = []
    report.risks = [
        r
        for r in (report.risks or [])
        if re.search(r"code\s+des\s+changes|change", _normalize(str(r)), re.I)
    ]

    ex_active = (
        reasoning.exchange_reasoning
        and getattr(reasoning.exchange_reasoning, "active", False)
    )
    has_exchange_content = bool(
        (getattr(report, "code_changes", None) or [])
        or (getattr(report, "administrative_obligations", None) or [])
    )

    if not (report.conclusion or []):
        if ex_active or has_exchange_content:
            report.conclusion = [EXCHANGE_ONLY_OBLIGATIONS_MESSAGE]
        else:
            report.conclusion = [NO_APPLICABLE_ADVANTAGE_MESSAGE]

    return report


def rebuild_conditions_from_retained(reasoning: LegalReasoning) -> List[str]:
    """Conditions dérivées uniquement des avantages encore conservés."""
    derived: List[str] = []
    for adv in reasoning.conditional_advantages or []:
        derived.extend(adv.unsatisfied_conditions or [])
    for adv in reasoning.reserved_advantages or []:
        derived.extend(adv.administrative_conditions or [])
    for adv in reasoning.advantage_applicability or []:
        derived.extend(getattr(adv, "legal_conditions", None) or [])
    # Déduplique en conservant l'ordre
    seen: Set[str] = set()
    out: List[str] = []
    for text in derived:
        t = (text or "").strip()
        key = _normalize(t)
        if not t or key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


_PROFILE_INCOMPLETE_REASON = (
    "Votre profil ne remplit pas encore les conditions d'octroi prévues par les textes."
)


def _demote_to_conditional(
    adv: AdvantageApplicability,
    *,
    reason: str = _PROFILE_INCOMPLETE_REASON,
) -> ConditionalAdvantage:
    unsatisfied = list(getattr(adv, "legal_conditions", None) or [])
    if not unsatisfied:
        unsatisfied = ["Conditions d'octroi prévues par les textes"]
    return ConditionalAdvantage(
        advantage_label=adv.advantage_label,
        reason=reason,
        unsatisfied_conditions=unsatisfied,
        sources=[
            e.citation
            for e in (adv.evidence or [])
            if getattr(e, "citation", None)
        ],
    )


def _filter_advantage_applicability(
    items: List[AdvantageApplicability],
    rejected: Set[str],
    *,
    demote_all: bool = False,
) -> Tuple[List[AdvantageApplicability], List[ConditionalAdvantage]]:
    """Retire les APPLICABLE de branche rejetée en les rétrogradant en CONDITIONNEL."""
    kept: List[AdvantageApplicability] = []
    demoted: List[ConditionalAdvantage] = []
    for adv in items or []:
        should_demote = demote_all or _advantage_belongs_to_rejected(
            adv.advantage_label, rejected
        )
        if should_demote:
            try:
                from investment_engine.agents.advantage_lifecycle_trace import removed

                removed(
                    fonction="AnswerFilter._filter_advantage_applicability",
                    raison=(
                        "rétrogradé CONDITIONNEL (profil/branche) "
                        f"rejected={sorted(rejected)}"
                    ),
                    content=adv.advantage_label,
                )
            except Exception:
                pass
            demoted.append(_demote_to_conditional(adv))
            continue
        reasons = _filter_strings(adv.applicable_because or [], rejected)
        kept.append(
            AdvantageApplicability(
                advantage_label=adv.advantage_label,
                applicable_because=reasons,
                evidence=list(adv.evidence or []),
                status=getattr(adv, "status", "APPLICABLE"),
                legal_conditions=_filter_strings(
                    getattr(adv, "legal_conditions", None) or [], rejected
                ),
            )
        )
    return kept, demoted


def _merge_conditionals(
    existing: List[ConditionalAdvantage],
    demoted: List[ConditionalAdvantage],
) -> List[ConditionalAdvantage]:
    seen = {_normalize(a.advantage_label) for a in (existing or [])}
    out = list(existing or [])
    for adv in demoted or []:
        key = _normalize(adv.advantage_label)
        if key in seen:
            continue
        seen.add(key)
        out.append(adv)
    return out


def _filter_conditional(
    items: List[ConditionalAdvantage],
    rejected: Set[str],
) -> List[ConditionalAdvantage]:
    """Conserve les avantages CONDITIONNEL (droits potentiels sous conditions).

    Le rejet de branche ne doit pas effacer un dispositif juridique identifié
    dans les textes : il reste affiché comme « soumis à conditions ».
    Les conditions d'obtention (unsatisfied) sont conservées pour le rendu.
    """
    del rejected  # branches rejetées n'effacent plus les droits potentiels
    kept: List[ConditionalAdvantage] = []
    for adv in items or []:
        kept.append(
            ConditionalAdvantage(
                advantage_label=adv.advantage_label,
                reason=adv.reason or "",
                unsatisfied_conditions=list(adv.unsatisfied_conditions or []),
                sources=list(adv.sources or []),
            )
        )
    return kept


def _filter_reserved(
    items: List[ReservedAdvantage],
    rejected: Set[str],
) -> List[ReservedAdvantage]:
    """Conserve les avantages SOUS RÉSERVE (droits potentiels)."""
    kept: List[ReservedAdvantage] = []
    for adv in items or []:
        kept.append(
            ReservedAdvantage(
                advantage_label=adv.advantage_label,
                reason=adv.reason or "",
                established_facts=_filter_strings(adv.established_facts or [], rejected),
                administrative_conditions=_filter_strings(
                    adv.administrative_conditions or [], rejected
                ),
                sources=list(adv.sources or []),
            )
        )
    return kept


def _filter_non_applicable(
    items: List[ConditionalAdvantage],
    rejected: Set[str],
) -> List[ConditionalAdvantage]:
    """Conserve les NON_APPLICABLE (incompatibilité juridique explicite).

    Ne pas les confondre avec CONDITIONNEL : ils restent dans leur section.
    """
    kept: List[ConditionalAdvantage] = []
    for adv in items or []:
        # Si le libellé appartient à une branche rejetée ET que la raison
        # n'est pas une incompatibilité de bénéficiaire, on peut omettre
        # les faux positifs d'investissement purement orphelins.
        label = adv.advantage_label or ""
        reason = adv.reason or ""
        if (
            _advantage_belongs_to_rejected(label, rejected)
            and not re.search(
                r"b[ée]n[ée]ficiaire|profil|ne correspond pas|incompatible",
                reason,
                re.I,
            )
        ):
            # Droit potentiel mal classé en non_applicable → ne pas afficher
            # comme exclusion définitive ; il aurait dû être CONDITIONNEL.
            continue
        kept.append(
            ConditionalAdvantage(
                advantage_label=label,
                reason=reason,
                unsatisfied_conditions=list(adv.unsatisfied_conditions or []),
                sources=list(adv.sources or []),
            )
        )
    return kept


def _filter_exclusions(
    items: List[ExclusionReasoning],
    rejected: Set[str],
) -> List[ExclusionReasoning]:
    kept: List[ExclusionReasoning] = []
    for exc in items or []:
        if _advantage_belongs_to_rejected(exc.advantage_label, rejected):
            continue
        kept.append(exc)
    return kept


def filter_legal_reasoning(
    reasoning: LegalReasoning,
    legal_case: Optional[LegalCase] = None,
    answers: Optional[Dict[str, str]] = None,
    *,
    ancillary_obligations: Optional[List[Any]] = None,
    legal_conflicts: Optional[List[Any]] = None,
    domain_views: Optional[List[Any]] = None,
) -> LegalReasoning:
    """Supprime tout élément du raisonnement appartenant à une branche rejetée."""
    if legal_case is not None and answers:
        apply_rejected_branches_to_case(legal_case, answers)

    rejected = detect_rejected_branches(legal_case, answers)
    if not rejected:
        rebuild_derived_sections(
            reasoning,
            ancillary_obligations=ancillary_obligations,
            legal_conflicts=legal_conflicts,
            domain_views=domain_views,
        )
        return reasoning

    # Importation sans investisseur / sans projet : ne pas revendiquer d'APPLICABLE
    demote_all = "import_activity" in rejected
    kept_app, demoted = _filter_advantage_applicability(
        list(reasoning.advantage_applicability or []),
        rejected,
        demote_all=demote_all,
    )
    reasoning.advantage_applicability = kept_app
    # CONDITIONNEL / SOUS_RESERVE = droits potentiels → ne pas supprimer
    reasoning.conditional_advantages = _merge_conditionals(
        _filter_conditional(
            list(reasoning.conditional_advantages or []), rejected
        ),
        demoted,
    )
    reasoning.reserved_advantages = _filter_reserved(
        list(reasoning.reserved_advantages or []), rejected
    )
    reasoning.non_applicable_advantages = _filter_non_applicable(
        list(reasoning.non_applicable_advantages or []), rejected
    )
    reasoning.exclusions = _filter_exclusions(
        list(reasoning.exclusions or []), rejected
    )

    # Conditions / obligations / risques / textes — après purge des avantages
    reasoning.conditions = _filter_strings(
        rebuild_conditions_from_retained(reasoning), rejected
    )
    reasoning.limitations = _filter_strings(reasoning.limitations or [], rejected)
    reasoning.conclusion = _filter_strings(reasoning.conclusion or [], rejected)
    reasoning.analysis = _filter_strings(reasoning.analysis or [], rejected)
    reasoning.applicable_texts = _filter_strings(
        reasoning.applicable_texts or [], rejected
    )

    if reasoning.risks:
        kept_risks = []
        for risk in reasoning.risks:
            desc = getattr(risk, "description", "") or str(risk)
            if _text_belongs_to_rejected(desc, rejected):
                continue
            kept_risks.append(risk)
        reasoning.risks = kept_risks

    if reasoning.exchange_reasoning and "exchange" in rejected:
        reasoning.exchange_reasoning = None
    elif reasoning.exchange_reasoning:
        # N'ouvrir le détail changes que si le cadre le demande
        cadre = ""
        for key in ("cadre_juridique_choix", "cadre_juridique"):
            cadre = (answers or {}).get(key) or ""
            if cadre:
                break
        cn = _normalize(cadre)
        if "investment" in rejected and not (
            "change" in cn or "devise" in cn or "transfert" in cn
        ):
            reasoning.exchange_reasoning = None

    if reasoning.legal_opinion:
        opinion = reasoning.legal_opinion
        if hasattr(opinion, "conclusion") and opinion.conclusion:
            opinion.conclusion = _filter_strings(opinion.conclusion, rejected)
        if hasattr(opinion, "risques") and opinion.risques:
            opinion.risques = _filter_strings(opinion.risques, rejected)

    rebuild_derived_sections(
        reasoning,
        ancillary_obligations=ancillary_obligations,
        legal_conflicts=legal_conflicts,
        domain_views=domain_views,
    )
    return reasoning


def _filter_legal_themes(
    themes: List[Any],
    rejected: Set[str],
    *,
    demote_all: bool = False,
) -> List[Any]:
    """Filtre la hiérarchie Theme → Section → Item (même règles que listes plates)."""
    if not themes or not rejected:
        return list(themes or [])

    out: List[Any] = []
    for theme in themes:
        new_sections: List[Any] = []
        for sec in getattr(theme, "sections", None) or []:
            new_items: List[Any] = []
            for item in getattr(sec, "items", None) or []:
                title = getattr(item, "title", "") or ""
                status = (getattr(item, "applicability", "") or "").upper()
                sec_key = (getattr(sec, "key", "") or "").lower()

                # Sections non-avantages : purger les libellés de branche rejetée
                if sec_key in ("obligations", "procedures", "conditions", "risks"):
                    if _text_belongs_to_rejected(title, rejected):
                        continue
                    item.conditions = _filter_strings(
                        getattr(item, "conditions", None) or [], rejected
                    )
                    item.obligations = _filter_strings(
                        getattr(item, "obligations", None) or [], rejected
                    )
                    item.procedures = _filter_strings(
                        getattr(item, "procedures", None) or [], rejected
                    )
                    item.risks = _filter_strings(
                        getattr(item, "risks", None) or [], rejected
                    )
                    new_items.append(item)
                    continue

                if status in ("CONDITIONNEL", "APPLICABLE_SOUS_RESERVE", "NON_APPLICABLE"):
                    item.unsatisfied = _filter_strings(
                        getattr(item, "unsatisfied", None) or [], rejected
                    ) or list(getattr(item, "unsatisfied", None) or [])
                    item.admin_verifications = _filter_strings(
                        getattr(item, "admin_verifications", None) or [], rejected
                    ) or list(getattr(item, "admin_verifications", None) or [])
                    item.conditions = _filter_strings(
                        getattr(item, "conditions", None) or [], rejected
                    ) or list(getattr(item, "conditions", None) or [])
                    new_items.append(item)
                    continue

                if demote_all or _advantage_belongs_to_rejected(title, rejected):
                    item.applicability = "CONDITIONNEL"
                    if not (getattr(item, "reason", None) or "").strip():
                        item.reason = _PROFILE_INCOMPLETE_REASON
                    if not getattr(item, "unsatisfied", None):
                        item.unsatisfied = [
                            "Conditions d'octroi prévues par les textes"
                        ]
                    new_items.append(item)
                    continue

                if getattr(item, "reason", None):
                    filtered_reason = _filter_strings([item.reason], rejected)
                    item.reason = (
                        "\n".join(filtered_reason) if filtered_reason else (item.reason or "")
                    )
                item.unsatisfied = _filter_strings(
                    getattr(item, "unsatisfied", None) or [], rejected
                )
                item.admin_verifications = _filter_strings(
                    getattr(item, "admin_verifications", None) or [], rejected
                )
                item.conditions = _filter_strings(
                    getattr(item, "conditions", None) or [], rejected
                )
                item.obligations = _filter_strings(
                    getattr(item, "obligations", None) or [], rejected
                )
                item.procedures = _filter_strings(
                    getattr(item, "procedures", None) or [], rejected
                )
                item.risks = _filter_strings(
                    getattr(item, "risks", None) or [], rejected
                )
                new_items.append(item)

            if new_items:
                sec.items = new_items
                new_sections.append(sec)

        theme.sections = new_sections
        theme.articles = _filter_strings(
            getattr(theme, "articles", None) or [], rejected
        )
        if getattr(theme, "has_content", False) or new_sections or theme.articles:
            out.append(theme)
    return out


def filter_legal_report(report: Any, rejected: Set[str]) -> Any:
    """Purge finale du LegalReport (sections construites après filtrage)."""
    if report is None or not rejected:
        return report

    demote_all = "import_activity" in rejected

    def _filter_applicable_only(items):
        """APPLICABLE de branche rejetée → rétrogradés en CONDITIONNEL."""
        kept = []
        demoted_reports = []
        for adv in items or []:
            label = getattr(adv, "label", "") or ""
            status = (getattr(adv, "status", "") or "").upper()
            if status in ("CONDITIONNEL", "APPLICABLE_SOUS_RESERVE", "NON_APPLICABLE"):
                kept.append(adv)
                continue
            if demote_all or _advantage_belongs_to_rejected(label, rejected):
                adv.status = "CONDITIONNEL"
                if not (getattr(adv, "reason", None) or "").strip():
                    adv.reason = _PROFILE_INCOMPLETE_REASON
                if not getattr(adv, "unsatisfied", None):
                    adv.unsatisfied = ["Conditions d'octroi prévues par les textes"]
                demoted_reports.append(adv)
                continue
            if getattr(adv, "reason", None):
                filtered_reason = _filter_strings([adv.reason], rejected)
                adv.reason = "\n".join(filtered_reason) if filtered_reason else (adv.reason or "")
            if getattr(adv, "unsatisfied", None):
                adv.unsatisfied = _filter_strings(adv.unsatisfied, rejected)
            if getattr(adv, "admin_verifications", None):
                adv.admin_verifications = _filter_strings(
                    adv.admin_verifications, rejected
                )
            kept.append(adv)
        return kept, demoted_reports

    def _keep_potential(items):
        """CONDITIONNEL / SOUS_RESERVE / NON_APPLICABLE : conserver, nettoyer textes."""
        kept = []
        for adv in items or []:
            if getattr(adv, "unsatisfied", None):
                adv.unsatisfied = _filter_strings(adv.unsatisfied, rejected) or list(
                    adv.unsatisfied or []
                )
            if getattr(adv, "admin_verifications", None):
                adv.admin_verifications = _filter_strings(
                    adv.admin_verifications, rejected
                ) or list(adv.admin_verifications or [])
            kept.append(adv)
        return kept

    applicable, demoted_app = _filter_applicable_only(report.applicable_advantages)
    report.applicable_advantages = applicable
    report.reserved_advantages = _keep_potential(report.reserved_advantages)
    report.conditional_advantages = _keep_potential(
        list(report.conditional_advantages or []) + demoted_app
    )
    report.non_applicable_advantages = _keep_potential(
        report.non_applicable_advantages
    )

    report.remaining_conditions = _filter_strings(
        report.remaining_conditions or [], rejected
    )
    report.administrative_obligations = _filter_strings(
        report.administrative_obligations or [], rejected
    )
    report.administrative_requirements = _filter_strings(
        getattr(report, "administrative_requirements", None) or [], rejected
    )
    report.risks = _filter_strings(report.risks or [], rejected)
    report.limitations = _filter_strings(report.limitations or [], rejected)
    report.conclusion = _filter_strings(report.conclusion or [], rejected)
    report.exclusions = _filter_strings(report.exclusions or [], rejected)
    report.legal_reasoning = _filter_strings(report.legal_reasoning or [], rejected)
    report.legal_basis = _filter_strings(report.legal_basis or [], rejected)
    report.legal_basis_grouped = _filter_strings(
        report.legal_basis_grouped or [], rejected
    )
    report.executive_summary = _filter_strings(
        report.executive_summary or [], rejected
    )
    if "investment" in rejected:
        report.code_changes = _filter_strings(report.code_changes or [], rejected)

    # Propager le filtrage sur la hiérarchie thèmes (source de vérité métier)
    if getattr(report, "themes", None):
        report.themes = _filter_legal_themes(
            report.themes, rejected, demote_all=demote_all
        )
        try:
            from investment_engine.agents.business_domain_structurer import (
                themes_to_business_domains,
            )

            report.domains = themes_to_business_domains(report.themes)
        except Exception:
            pass

    # Si plus aucun avantage : vider sections dérivées orphelines
    has_adv = bool(
        report.applicable_advantages
        or report.reserved_advantages
        or report.conditional_advantages
    )
    if has_adv:
        # Ne jamais laisser la conclusion « aucun avantage » si des droits potentiels existent
        report.conclusion = [
            c
            for c in (report.conclusion or [])
            if NO_APPLICABLE_ADVANTAGE_MESSAGE.casefold() not in (c or "").casefold()
        ]
        return report

    report.limitations = []
    report.remaining_conditions = []
    report.risks = _filter_strings(report.risks or [], rejected)
    report.risks = [
        r
        for r in (report.risks or [])
        if re.search(r"code\s+des\s+changes|change", _normalize(str(r)), re.I)
    ]
    if not report.conclusion:
        if report.code_changes or report.administrative_obligations:
            report.conclusion = [EXCHANGE_ONLY_OBLIGATIONS_MESSAGE]
        else:
            report.conclusion = [NO_APPLICABLE_ADVANTAGE_MESSAGE]
    report.administrative_obligations = _filter_strings(
        report.administrative_obligations or [], rejected
    )
    report.administrative_obligations = [
        o
        for o in (report.administrative_obligations or [])
        if not any(re.search(p, _normalize(o)) for p in _INVESTMENT_ORPHAN_ADMIN)
    ]

    return report


def filter_condition_list(
    conditions: Optional[List[str]],
    legal_case: Optional[LegalCase] = None,
    answers: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Filtre une liste de conditions au regard des branches rejetées."""
    rejected = detect_rejected_branches(legal_case, answers)
    if not rejected:
        return list(conditions or [])
    return _filter_strings(conditions or [], rejected)


class AnswerFilter:
    """Étape post-applicabilité : cohérence rendu ↔ dossier juridique final."""

    def __init__(
        self,
        legal_case: Optional[LegalCase] = None,
        answers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.legal_case = legal_case
        self.answers = dict(answers or {})
        if self.legal_case is not None:
            apply_rejected_branches_to_case(self.legal_case, self.answers)
        self.rejected_branches = detect_rejected_branches(
            self.legal_case, self.answers
        )

    def filter(
        self,
        reasoning: LegalReasoning,
        *,
        ancillary_obligations: Optional[List[Any]] = None,
        legal_conflicts: Optional[List[Any]] = None,
        domain_views: Optional[List[Any]] = None,
    ) -> LegalReasoning:
        return filter_legal_reasoning(
            reasoning,
            self.legal_case,
            self.answers,
            ancillary_obligations=ancillary_obligations,
            legal_conflicts=legal_conflicts,
            domain_views=domain_views,
        )

    def filter_conditions(self, conditions: Optional[List[str]]) -> List[str]:
        return filter_condition_list(
            conditions, self.legal_case, self.answers
        )

    def filter_report(self, report: Any) -> Any:
        return filter_legal_report(report, self.rejected_branches)
