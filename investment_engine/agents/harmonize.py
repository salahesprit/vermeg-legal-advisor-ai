"""Knowledge Harmonizer — organise MergedResult en KnowledgeGraph (sans SLM)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from investment_engine.agents.base import (
    Conflict,
    CoverageReport,
    CrossReference,
    DomainKnowledge,
    KnowledgeGraph,
    LegalEvent,
    LegalFactEntry,
    MergedResult,
    ProjectContext,
)
from investment_engine.agents.fact_classifier import (
    FactType,
    build_fact_entry,
    classify_fact_type,
    compute_fact_scores,
    enrich_fact_metadata,
    is_real_legal_condition,
    normalize_trait_label,
    rank_fact_entries,
)
from investment_engine.agents.fact_merge import (
    collect_regulatory_obligations,
    domain_label_list,
    domains_phrase,
    merge_cross_domain_advantages,
    similar_fact_texts,
)
from investment_engine.agents.fact_quality import (
    filter_exploitable_facts,
    is_exploitable_fact,
    normalize_sources,
    resolve_source_for_text,
)
from investment_engine.agents.fact_fusion import (
    build_advantage_tiers,
    build_article_blocks,
    build_business_synthesis,
    build_cumul_conditions,
    build_legal_reasoning,
    build_short_answer,
    collect_unified_conditions,
    compute_legal_confidence,
    detect_legal_conflicts,
    fact_belongs_to_domain,
    filter_domain_facts,
    filter_presentable_facts,
    finalize_knowledge_for_render,
    has_legal_proof,
    is_presentable_fact,
    merge_advantages_with_sources,
    sort_article_blocks,
    sort_sources_by_priority,
    split_obligations_by_relevance,
    build_consultation_conclusion,
    unify_domain_conditions,
)
from investment_engine.agents.exchange_reasoning import build_exchange_reasoning
from investment_engine.agents.base import DomainKnowledge
from investment_engine.agents.fact_dedupe import (
    dedupe_domain_facts,
    filter_sources_for_domain,
    merge_fact_entries,
)
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

_ROMAN = ("I", "II", "III", "IV", "V")

_DOMAIN_BASE_TITLES: Dict[LegalDomain, str] = {
    "finance": "Loi de finances",
    "investment": "Loi sur l'investissement",
    "exchange": "Code des changes",
    "company": "Code des sociétés commerciales",
}

_DOMAIN_LABELS: Dict[LegalDomain, str] = {
    "finance": "la loi de finances",
    "investment": "la loi sur l'investissement",
    "exchange": "le code des changes",
    "company": "le code des sociétés commerciales",
}

_ADVANTAGE_KEYS: Dict[LegalDomain, Tuple[str, ...]] = {
    "finance": (
        "fiscal_advantages", "customs_advantages", "tax_benefits",
        "advantages", "financial_advantages",
    ),
    "investment": ("financial_incentives", "financial_aids", "advantages"),
    "exchange": ("advantages", "export_rules", "foreign_currency"),
    # Le Code des sociétés n'octroie pas d'avantages : il fixe des formalités.
    "company": (),
}

_OBLIGATION_KEYS: Dict[LegalDomain, Tuple[str, ...]] = {
    "finance": ("required_documents", "procedures"),
    "investment": ("procedures",),
    "exchange": ("procedures", "required_documents", "restrictions"),
    "company": ("procedures", "required_documents"),
}

_CONDITION_KEYS: Tuple[str, ...] = ("conditions", "eligibility", "withdrawal_conditions")
_BENEFICIARY_KEYS: Tuple[str, ...] = ("beneficiaries",)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def _dedupe(items: List[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for item in items:
        key = re.sub(r"\s+", " ", (item or "").strip().casefold())
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def _extract_project_context(question: str) -> Optional[ProjectContext]:
    q = _normalize(question)
    traits: List[str] = []
    person_profile: List[str] = []

    from knowledge.person_type_extraction import is_tre_person_question
    from knowledge.multi_query_retrieval import is_tre_context

    if is_tre_person_question(question) or is_tre_context(question):
        person_profile = [
            "Personne physique",
            "Tunisien Résidant à l'Étranger (TRE)",
        ]
        traits.append("Tunisien Résidant à l'Étranger (TRE)")

    if re.search(r"totalement\s+exportatric|entreprise\s+exportatric|societe\s+exportatric|totally\s+export", q):
        traits.append("Entreprise totalement exportatrice")
    elif re.search(r"exportatric|exportation|commerce\s+exterieur|exporting", q):
        traits.append("Activité exportatrice")

    if re.search(r"zone\s+de\s+developpement\s+regional|\bzdr\b", q):
        traits.append("Zone de développement régional")

    project_type = None
    if re.search(r"\bprojet\s+agricole\b|agroindustriel", q):
        traits.append("Projet agricole / agroindustriel")
        project_type = "Projet agricole"
    elif re.search(r"centrale\s+(?:photovoltaique|solaire)|parc\s+eolien", q):
        traits.append("Projet d'énergies renouvelables")
        project_type = "Projet énergies renouvelables"
    elif re.search(r"creer\s+(?:une\s+)?societe|creation\s+d['']?entreprise", q):
        traits.append("Création d'entreprise")
        project_type = "Création d'entreprise"

    if not traits and not person_profile:
        return None

    if person_profile and not project_type:
        label = "Profil TRE"
    elif project_type:
        label = project_type
    else:
        label = " / ".join(traits[:2])

    traits = [normalize_trait_label(t) for t in traits]
    return ProjectContext(
        label=normalize_trait_label(label),
        traits=traits,
        person_profile=person_profile,
    )


def _trait_flags(project: Optional[ProjectContext]) -> Dict[str, bool]:
    traits = " ".join(project.traits).casefold() if project else ""
    return {
        "export": "export" in traits,
        "zdr": "développement régional" in traits or "zdr" in traits,
        "creation": "création" in traits or "entreprise" in traits,
    }


def _bullets_from_agent(
    agent,
    keys: Tuple[str, ...],
    question: str = "",
    *,
    skip_question_filter: bool = False,
) -> List[str]:
    items: List[str] = []
    rich = agent.rich_extraction or {}
    facts = agent.facts
    for key in keys:
        bucket = rich.get(key)
        if isinstance(bucket, list):
            items.extend(str(x) for x in bucket if x)
    if facts:
        for key in keys:
            bucket = getattr(facts, key, None)
            if isinstance(bucket, list):
                items.extend(str(x) for x in bucket if x)
    return filter_exploitable_facts(
        _dedupe(items),
        domain=getattr(agent, "domain", None),
        question=question or getattr(agent, "question", ""),
        skip_question_filter=skip_question_filter,
    )


def _sources_for_agent(agent, domain: Optional[LegalDomain] = None) -> List[str]:
    sources = list(agent.sources or [])
    if not sources and agent.facts:
        sources = list(agent.facts.sources or [])
    sources = _dedupe(sources)
    dom = domain or getattr(agent, "domain", None)
    if dom:
        return filter_sources_for_domain(sources, dom)
    return sources


def _provenance_source(text: str, agent, domain: Optional[LegalDomain] = None) -> List[str]:
    """Résout la source d'un fait : provenance réelle d'abord, heuristique ensuite."""
    import unicodedata as _ud

    def _norm(t: str) -> str:
        t = _ud.normalize("NFKD", t or "")
        t = "".join(ch for ch in t if not _ud.combining(ch))
        return re.sub(r"\s+", " ", t.lower()).strip()

    # 1. Chercher dans fact_provenance (provenance réelle du chunk)
    facts = getattr(agent, "facts", None)
    if facts and hasattr(facts, "fact_provenance") and facts.fact_provenance:
        key = _norm(text)
        if key in facts.fact_provenance:
            src = facts.fact_provenance[key]
            if src:
                return filter_sources_for_domain([src], domain) if domain else [src]

    # 2. Fallback : heuristique de correspondance textuelle
    fallback = _sources_for_agent(agent, domain)
    return resolve_source_for_text(
        text, agent.articles or [], fallback, domain=domain,
    )


def _build_domain_entry(
    text: str,
    domain: LegalDomain,
    agent,
    conditions: Optional[List[str]] = None,
) -> LegalFactEntry:
    """Construit un fait domaine via le parser juridique (objets métier uniquement)."""
    from investment_engine.agents.legal_fact_parser import parse_legal_fact

    q = getattr(agent, "question", "")
    sources = _provenance_source(text, agent, domain)
    clean_conditions = _eligible_condition_bullets(agent, question=q, domain=domain) if not conditions else [
        c for c in conditions
        if parse_legal_fact(c, domain=domain, question=q, forced_category=FactType.CONDITION)
    ]

    built = build_fact_entry(
        text, domain, sources, question=q, conditions=clean_conditions[:3],
    )
    if built:
        built.domains = [domain]
        built.sources = filter_sources_for_domain(built.sources, domain)
        return enrich_fact_metadata(built)

    parsed = parse_legal_fact(text, domain=domain, sources=sources, question=q)
    if parsed:
        parsed.domains = [domain]
        parsed.sources = filter_sources_for_domain(parsed.sources, domain)
        return enrich_fact_metadata(parsed)
    return LegalFactEntry(text="", domains=[domain])


def _entry(text: str, domain: LegalDomain, agent, conditions: Optional[List[str]] = None) -> LegalFactEntry:
    q = getattr(agent, "question", "")
    if not is_exploitable_fact(text, domain=domain, question=q):
        return LegalFactEntry(text="", domains=[domain])
    sources = _provenance_source(text, agent, domain)
    clean_conditions = filter_exploitable_facts(conditions or [], domain=domain, question=q)
    built = build_fact_entry(
        text, domain, sources, question=q, conditions=clean_conditions[:3],
    )
    if built:
        return enrich_fact_metadata(built)
    return LegalFactEntry(text="", domains=[domain])



def _sort_entries(entries: List[LegalFactEntry], limit: int = 12) -> List[LegalFactEntry]:
    return rank_fact_entries(entries, limit=limit)


def _route_entry(
    entry: LegalFactEntry,
    *,
    conditions: List[LegalFactEntry],
    obligations: List[LegalFactEntry],
    restrictions: List[LegalFactEntry],
    loss_of_benefits: List[LegalFactEntry],
    sanctions: List[LegalFactEntry],
    beneficiaries: List[LegalFactEntry],
) -> None:
    if not entry.text:
        return
    ft = entry.fact_type
    if ft == FactType.ADVANTAGE.value:
        return
    if ft == FactType.LOSS_OF_BENEFITS.value:
        loss_of_benefits.append(entry)
    elif ft == FactType.SANCTION.value:
        sanctions.append(entry)
    elif ft == FactType.RESTRICTION.value:
        restrictions.append(entry)
    elif ft in (FactType.OBLIGATION.value, FactType.PROCEDURE.value):
        obligations.append(entry)
    elif ft == FactType.BENEFICIARY.value:
        beneficiaries.append(entry)
    elif ft == FactType.CONDITION.value:
        if not entry.sources:
            return
        if not is_real_legal_condition(entry.label or entry.text):
            entry.fact_type = FactType.DESCRIPTION.value
            entry.category = FactType.DESCRIPTION.value
            beneficiaries.append(entry)
            return
        conditions.append(entry)
    elif ft in (FactType.DESCRIPTION.value, FactType.DEFINITION.value):
        beneficiaries.append(entry)


def _eligible_condition_bullets(agent, question: str = "", domain: Optional[LegalDomain] = None) -> List[str]:
    domain = domain or getattr(agent, "domain", None)
    q = question or getattr(agent, "question", "")
    return [
        c for c in _bullets_from_agent(agent, _CONDITION_KEYS, question=q, skip_question_filter=True)
        if classify_fact_type(c, question=q, domain=domain) == FactType.CONDITION
    ]


def _agent_for(merged: MergedResult, domain: LegalDomain):
    for agent in merged.agent_results or []:
        if agent.domain == domain:
            return agent
    return None


def _domain_advantages(
    merged_advantages: List[LegalFactEntry],
    domain: LegalDomain,
    agent,
    question: str = "",
) -> List[LegalFactEntry]:
    """Avantages propres à un corpus (transversaux exclus pour éviter les doublons)."""
    covered_multi = {
        (a.label or a.text).casefold()
        for a in merged_advantages
        if domain in a.domains and len(a.domains) > 1
    }
    singles = filter_domain_facts(
        [
            a for a in merged_advantages
            if domain in a.domains and len(a.domains) == 1
        ],
        domain,
    )

    if not agent:
        return _sort_entries(merge_advantages_with_sources(singles), limit=8)

    conditions = _eligible_condition_bullets(agent, question=question, domain=domain)
    bullets = _bullets_from_agent(
        agent, _ADVANTAGE_KEYS.get(domain, ()), question=question, skip_question_filter=True,
    )
    entries: List[LegalFactEntry] = list(singles)
    seen = {(e.label or e.text).casefold() for e in entries}
    for b in bullets:
        b_key = b.casefold()
        if b_key in covered_multi or b_key in seen:
            continue
        if any(similar_fact_texts(b, c) for c in covered_multi):
            continue
        entry = _build_domain_entry(b, domain, agent, conditions)
        if not entry.text:
            continue
        if entry.fact_type not in (FactType.ADVANTAGE.value, FactType.BENEFICIARY.value):
            continue
        if not fact_belongs_to_domain(entry, domain):
            continue
        if any(similar_fact_texts(entry.label or entry.text, s) for s in seen):
            continue
        entries.append(entry)
        seen.add((entry.label or entry.text).casefold())
    return _sort_entries(merge_advantages_with_sources(entries), limit=8)


def _domain_view(
    merged: MergedResult,
    domain: LegalDomain,
    title: str,
    merged_advantages: List[LegalFactEntry],
) -> DomainKnowledge:
    agent = _agent_for(merged, domain)
    conditions: List[LegalFactEntry] = []
    restrictions: List[LegalFactEntry] = []
    loss_of_benefits: List[LegalFactEntry] = []
    sanctions: List[LegalFactEntry] = []
    beneficiaries: List[LegalFactEntry] = []
    obligations: List[LegalFactEntry] = []

    if agent:
        cond_bullets = _bullets_from_agent(
            agent, _CONDITION_KEYS, question=merged.question, skip_question_filter=True,
        )
        for bullet in cond_bullets:
            entry = _build_domain_entry(bullet, domain, agent)
            if not fact_belongs_to_domain(entry, domain):
                continue
            _route_entry(
                entry,
                conditions=conditions,
                obligations=obligations,
                restrictions=restrictions,
                loss_of_benefits=loss_of_benefits,
                sanctions=sanctions,
                beneficiaries=beneficiaries,
            )
        ben_bullets = _bullets_from_agent(
            agent, _BENEFICIARY_KEYS, question=merged.question, skip_question_filter=True,
        )
        for bullet in ben_bullets:
            entry = _build_domain_entry(bullet, domain, agent)
            if not fact_belongs_to_domain(entry, domain):
                continue
            _route_entry(
                entry,
                conditions=conditions,
                obligations=obligations,
                restrictions=restrictions,
                loss_of_benefits=loss_of_benefits,
                sanctions=sanctions,
                beneficiaries=beneficiaries,
            )
        if ob_keys := _OBLIGATION_KEYS.get(domain, ()):
            ob_bullets = _bullets_from_agent(
                agent, ob_keys, question=merged.question, skip_question_filter=True,
            )
            for bullet in ob_bullets:
                entry = _build_domain_entry(bullet, domain, agent)
                if not fact_belongs_to_domain(entry, domain):
                    continue
                _route_entry(
                    entry,
                    conditions=conditions,
                    obligations=obligations,
                    restrictions=restrictions,
                    loss_of_benefits=loss_of_benefits,
                    sanctions=sanctions,
                    beneficiaries=beneficiaries,
                )

    advantages = _domain_advantages(merged_advantages, domain, agent, merged.question)

    # Pas de « perte des avantages » (cessation) dans le code des changes
    if domain == "exchange":
        loss_of_benefits = []

    view = DomainKnowledge(
        domain=domain,
        title=title,
        advantages=dedupe_domain_facts(advantages, domain),
        obligations=dedupe_domain_facts(_sort_entries(obligations, limit=6), domain),
        conditions=dedupe_domain_facts(_sort_entries(conditions, limit=8), domain),
        restrictions=dedupe_domain_facts(_sort_entries(restrictions, limit=4), domain),
        loss_of_benefits=dedupe_domain_facts(_sort_entries(loss_of_benefits, limit=4), domain),
        sanctions=dedupe_domain_facts(_sort_entries(sanctions, limit=4), domain),
        beneficiaries=dedupe_domain_facts(_sort_entries(beneficiaries, limit=6), domain),
        queried=agent is not None,
    )
    view = unify_domain_conditions(view)
    from investment_engine.agents.fact_provenance import prune_orphan_domain_view

    return prune_orphan_domain_view(view)


def _ordered_domains(domains: List[LegalDomain]) -> List[LegalDomain]:
    return [d for d in DOMAIN_ORDER if d in domains]


def _title_for_index(domain: LegalDomain, index: int) -> str:
    roman = _ROMAN[index] if index < len(_ROMAN) else str(index + 1)
    return f"{roman}. {_DOMAIN_BASE_TITLES.get(domain, domain)}"


def _view_has_displayable(view: Optional[DomainKnowledge]) -> bool:
    return bool(view and view.has_content)


def _build_cross_links(
    domains: List[LegalDomain],
    project: Optional[ProjectContext],
    views: List[DomainKnowledge],
    *,
    merged_advantages: Optional[List[LegalFactEntry]] = None,
    regulatory: Optional[List[LegalFactEntry]] = None,
) -> List[CrossReference]:
    """Interactions construites uniquement à partir des faits réellement présents."""
    links: List[CrossReference] = []
    flags = _trait_flags(project)
    view_map = {v.domain: v for v in views}
    inv = view_map.get("investment")
    fin = view_map.get("finance")
    exch = view_map.get("exchange")
    has_inv = _view_has_displayable(inv)
    has_fin = _view_has_displayable(fin)
    has_exch = _view_has_displayable(exch) or bool(regulatory)
    multi = [a for a in (merged_advantages or []) if len(a.domains) > 1]

    if flags["export"] and has_inv and has_exch:
        links.append(
            CrossReference(
                relation="statut_exportateur",
                source_domain="investment",
                target_domain="exchange",
                description=(
                    "Le statut d'entreprise totalement exportatrice ouvre droit aux avantages "
                    "prévus par la loi sur l'investissement. Toutefois, les opérations en devises "
                    "demeurent soumises au code des changes (domiciliation, justificatifs, "
                    "régime du commerce extérieur)."
                ),
            )
        )

    if flags["zdr"] and has_inv and has_fin:
        links.append(
            CrossReference(
                relation="zdr_cumul",
                source_domain="investment",
                target_domain="finance",
                description=(
                    "L'implantation en zone de développement régional peut ouvrir droit aux "
                    "primes prévues par la loi sur l'investissement ainsi qu'à certains avantages "
                    "fiscaux issus des lois de finances, sous réserve des conditions propres à "
                    "chaque texte."
                ),
            )
        )

    if has_fin and has_inv and (multi or not flags["zdr"]):
        links.append(
            CrossReference(
                relation="cumul_possible",
                source_domain="finance",
                target_domain="investment",
                description=(
                    "Les avantages fiscaux de la loi de finances peuvent se cumuler avec les "
                    "incitations de la loi sur l'investissement lorsque les conditions "
                    "d'éligibilité de chaque texte sont respectées."
                ),
            )
        )

    if has_exch and (has_fin or has_inv):
        is_tre = bool(
            project
            and any("TRE" in t or "Étranger" in t or "etranger" in t.casefold() for t in project.traits)
        )
        if is_tre and has_fin:
            # Une seule interaction naturelle (évite troncature SLM sur 3 phrases)
            links.append(
                CrossReference(
                    relation="tre_memo_interaction",
                    source_domain="finance",
                    target_domain="exchange",
                    description=(
                        "Les avantages fiscaux et douaniers prévus par les lois de finances "
                        "s'articulent avec les obligations du Code des changes. "
                        "Les régimes peuvent être cumulés lorsque les conditions propres à chaque "
                        "texte sont respectées. Les opérations financières demeurent toutefois "
                        "soumises aux règles du Code des changes, notamment pour les transferts "
                        "de devises et les justificatifs exigés."
                    ),
                )
            )
        else:
            links.append(
                CrossReference(
                    relation="obligation_parallele",
                    source_domain="exchange",
                    target_domain="finance" if has_fin else "investment",
                    description=(
                        "Les obligations du code des changes (domiciliation, justificatifs, "
                        "régime des devises) demeurent applicables indépendamment des avantages "
                        "fiscaux ou des incitations à l'investissement."
                    ),
                )
            )

    return _dedupe_cross_links(links)


def _dedupe_cross_links(links: List[CrossReference]) -> List[CrossReference]:
    seen: set = set()
    out: List[CrossReference] = []
    for link in links:
        key = (link.relation, link.source_domain, link.target_domain)
        if key in seen:
            continue
        seen.add(key)
        out.append(link)
    return out


def _build_timeline(merged: MergedResult) -> List[LegalEvent]:
    events: List[LegalEvent] = []
    for item in merged.facts.deadlines or []:
        detail = re.sub(r"^Délai\s*:\s*", "", item, flags=re.I).strip()
        events.append(LegalEvent(label="Délai légal", detail=detail, domain="finance"))
    return events[:4]


def _build_conflicts(merged: MergedResult) -> List[Conflict]:
    conflicts: List[Conflict] = []
    for note in merged.conflicts or []:
        domains: List[str] = []
        if "loi de finances" in note.casefold():
            domains.append("finance")
        if "loi sur l'investissement" in note.casefold() or "investissement" in note.casefold():
            domains.append("investment")
        if "code des changes" in note.casefold():
            domains.append("exchange")
        conflicts.append(
            Conflict(
                conflict_type="prime_divergente" if "prime" in note.casefold() else "divergence",
                domains=domains or list(merged.domains),
                description=note,
            )
        )
    return conflicts


def _build_recommendations(
    domains: List[LegalDomain],
    project: Optional[ProjectContext],
    regulatory: List[LegalFactEntry],
    views: List[DomainKnowledge],
    merged_advantages: List[LegalFactEntry],
) -> List[str]:
    """Recommandations dérivées des faits réellement présents dans le graphe."""
    is_tre = bool(
        project
        and (
            project.person_profile
            or any("TRE" in t or "Étranger" in t for t in project.traits)
        )
    )
    if is_tre:
        return [
            "Avant tout investissement :",
            "vérifier son statut de Tunisien Résidant à l'Étranger (TRE)",
            "vérifier l'éligibilité du projet d'investissement",
            "préparer les justificatifs exigés par l'administration",
            "consulter les procédures douanières applicables à l'importation d'équipements",
            "s'assurer du respect des obligations du Code des changes "
            "(transferts de devises, opérations financières)",
        ]

    recs: List[str] = []
    view_map = {v.domain: v for v in views}
    inv = view_map.get("investment")
    fin = view_map.get("finance")

    if inv and inv.has_content:
        presentable_adv = filter_presentable_facts(inv.advantages)
        if inv.conditions:
            cond_label = inv.conditions[0].label or inv.conditions[0].text
            if not cond_label.casefold().startswith("le bénéfice"):
                recs.append(
                    "Vérifier l'éligibilité au régime de la loi sur l'investissement "
                    f"({cond_label.rstrip('.')})."
                )
            else:
                recs.append(
                    "Vérifier l'éligibilité au régime de la loi sur l'investissement "
                    "(agrément, nature du projet, localisation)."
                )
        else:
            recs.append(
                "Vérifier l'éligibilité au régime de la loi sur l'investissement "
                "(agrément, nature du projet, localisation)."
            )
        for adv in presentable_adv[:1]:
            if not has_legal_proof(adv):
                continue
            adv_label = adv.label or adv.text
            if adv_label and not adv_label[0].islower():
                src_hint = adv.sources[0] if adv.sources else ""
                if src_hint:
                    recs.append(
                        f"Vérifier l'application de {adv_label} au regard du texte cité "
                        f"({src_hint})."
                    )

    if project and any("développement régional" in t for t in project.traits):
        if fin and fin.has_content:
            recs.append(
                "Confirmer l'implantation en zone de développement régional "
                "et les avantages fiscaux y afférents."
            )
        elif inv and inv.has_content:
            recs.append(
                "Confirmer l'implantation en zone de développement régional "
                "au regard des primes d'investissement applicables."
            )

    if project and any("export" in t.casefold() for t in project.traits):
        recs.append(
            "Documenter le caractère exportateur de l'activité "
            "(attestations, opérations de commerce extérieur)."
        )

    reg_text = " ".join(o.text.casefold() for o in regulatory)
    if regulatory:
        if "domiciliation" in reg_text:
            recs.append(
                "Respecter l'obligation de domiciliation bancaire des recettes en devises."
            )
        else:
            recs.append(
                "S'assurer du respect des obligations de change "
                f"({regulatory[0].text.rstrip('.')})."
            )
    elif "exchange" in domains:
        recs.append(
            "S'assurer du respect des obligations de domiciliation et des "
            "justificatifs exigés par le code des changes."
        )

    if merged_advantages:
        presentable_multi = filter_presentable_facts(merged_advantages)
        if presentable_multi:
            recs.append(
                "Vérifier le cumul éventuel des avantages communs aux différents textes."
            )

    return _dedupe(recs)[:5]


def _build_executive_summary(
    domains: List[LegalDomain],
    project: Optional[ProjectContext],
    cross_links: List[CrossReference],
    merged_advantages: List[LegalFactEntry],
    speech_act: str = "",
) -> List[str]:
    lines: List[str] = []
    ordered = _ordered_domains(domains)
    # Une question fermée n'est pas une demande d'avantages : le cadrage TRE
    # « avantages applicables » ne doit pas s'y substituer (§3.11).
    is_yes_no = str(speech_act or "").strip().lower() == "yes_no"
    is_tre = bool(project and project.person_profile) and not is_yes_no

    if is_tre:
        lines.append(
            "La question concerne les avantages applicables aux Tunisiens "
            "résidant à l'étranger."
        )
        lines.append("Elle relève simultanément de :")
        for i, d in enumerate(ordered):
            suffix = " ;" if i < len(ordered) - 1 else "."
            lines.append(f"• {_DOMAIN_LABELS[d]}{suffix}")
        return lines[:8]

    if project and project.traits:
        lines.append("Votre projet concerne :")
        for trait in project.traits:
            label = trait[0].lower() + trait[1:] if trait else trait
            lines.append(f"• {label} ;")
        if lines and lines[-1].endswith(" ;"):
            lines[-1] = lines[-1][:-2] + "."
        lines.append("")

    if len(ordered) >= 2:
        lines.append("Il relève simultanément de :")
        for i, d in enumerate(ordered):
            suffix = " ;" if i < len(ordered) - 1 else "."
            lines.append(f"• {_DOMAIN_LABELS[d]}{suffix}")
        if not is_yes_no:
            lines.append(
                "Les avantages sont cumulables lorsque les conditions propres à chaque texte sont respectées."
            )
    elif ordered:
        lines.append(f"La question relève principalement de {_DOMAIN_LABELS[ordered[0]]}.")

    multi = filter_presentable_facts([a for a in merged_advantages if len(a.domains) > 1])
    if multi and not is_yes_no:
        lines.append(
            "Certains avantages ou incitations se retrouvent dans plusieurs textes "
            f"{domains_phrase(multi[0].domains)}."
        )

    return lines[:10]


def _detect_unanswered(
    question: str,
    domains: List[LegalDomain],
    views: List[DomainKnowledge],
    regulatory_obligations: Optional[List[LegalFactEntry]] = None,
    exchange_reasoning: Optional[Any] = None,
) -> List[str]:
    q = _normalize(question)
    unanswered: List[str] = []
    view_map = {v.domain: v for v in views}

    if re.search(r"fiscal|tva|exoneration|avantages?\s+fiscaux?", q):
        finance = view_map.get("finance")
        if finance and not finance.has_content:
            unanswered.append("Avantages fiscaux détaillés non retrouvés dans les extraits.")

    if re.search(r"investissement|prime\s+d['']?investissement|loi\s+d['']?investissement", q):
        inv = view_map.get("investment")
        if inv and not inv.has_content:
            unanswered.append("Incitations de la loi sur l'investissement non précisées.")

    if re.search(r"change|domiciliation|devise|exportation|obligations?\s+du\s+code", q):
        exch = view_map.get("exchange")
        has_exchange_content = bool(
            (exch and exch.has_content)
            or (regulatory_obligations or [])
            or (exchange_reasoning and getattr(exchange_reasoning, "has_content", lambda: False)())
        )
        if not has_exchange_content:
            unanswered.append("Obligations du code des changes non identifiées.")

    return _dedupe(unanswered)


_DOMAIN_SUMMARY_THEMES: Dict[LegalDomain, str] = {
    "finance": "avantages fiscaux",
    "investment": "primes d'investissement",
    "exchange": "obligations du code des changes",
    "company": "formalités du code des sociétés commerciales",
}


def _enrich_merged_advantages(entries: List[LegalFactEntry]) -> List[LegalFactEntry]:
    out: List[LegalFactEntry] = []
    for entry in entries:
        enriched = enrich_fact_metadata(entry)
        if not enriched.label:
            enriched.label = enriched.text.rstrip(".")
        out.append(enriched)
    return out


def _build_conclusion(
    domains: List[LegalDomain],
    project: Optional[ProjectContext],
    conflicts: List[Conflict],
    unanswered: List[str],
    views: Optional[List[DomainKnowledge]] = None,
) -> List[str]:
    lines: List[str] = []
    is_tre = bool(
        project
        and (
            project.person_profile
            or any("TRE" in t or "Étranger" in t for t in project.traits)
        )
    )
    has_fin = any(v.domain == "finance" and v.has_content for v in (views or []))
    has_exch = any(v.domain == "exchange" and v.has_content for v in (views or []))

    if is_tre and (has_fin or "finance" in domains) and (has_exch or "exchange" in domains):
        lines.append(
            "En pratique, un Tunisien résidant à l'étranger peut bénéficier de régimes "
            "préférentiels prévus par les lois de finances, mais il reste soumis aux "
            "obligations du Code des changes, notamment pour les transferts de devises "
            "et les opérations financières."
        )
        return lines

    presentable_any = any(
        filter_presentable_facts(v.advantages)
        for v in (views or [])
    )
    inv_ok = any(
        v.domain == "investment" and v.has_content
        and filter_presentable_facts(v.advantages)
        for v in (views or [])
    )

    if len(domains) >= 2 and presentable_any:
        lines.append(
            "En conclusion, votre projet est susceptible de bénéficier de plusieurs régimes "
            "d'incitation juridique."
        )
    elif presentable_any:
        lines.append(
            "En conclusion, les textes consultés permettent d'identifier un cadre juridique "
            "applicable à votre question."
        )
    else:
        lines.append(
            "En conclusion, les textes consultés fournissent un cadre juridique partiel ; "
            "l'applicabilité concrète des dispositifs reste à confirmer."
        )

    deps: List[str] = []
    if project and any("export" in t.casefold() for t in project.traits):
        deps.append("du caractère exportateur effectivement documenté")
    if project and any("développement régional" in t for t in project.traits):
        deps.append("de la localisation en zone de développement régional")
    if inv_ok or ("investment" in domains and not views):
        deps.append("de l'éligibilité au régime de la loi sur l'investissement")
    if conflicts:
        deps.append("de la concordance entre les dispositifs cités par chaque corpus")
    if unanswered:
        deps.append("des informations complémentaires non retrouvées dans les extraits")

    if deps:
        lines.append("Le bénéfice effectif dépend notamment :")
        for i, dep in enumerate(deps[:4]):
            suffix = ";" if i < min(len(deps), 4) - 1 else "."
            lines.append(f"• {dep}{suffix}")

    return lines


def _build_next_steps(
    recommendations: List[str],
    unanswered: List[str],
    domains: List[LegalDomain],
) -> List[str]:
    steps = list(recommendations[:3])
    if unanswered:
        steps.append("Compléter les informations manquantes identifiées dans l'analyse.")
    if "investment" in domains and "Vérifier l'éligibilité" not in " ".join(steps):
        steps.append("Vérifier l'agrément ou l'éligibilité au régime de la loi sur l'investissement.")
    return _dedupe(steps)[:5]


def _build_risk_points(
    conflicts: List[Conflict],
    views: List[DomainKnowledge],
    regulatory: List[LegalFactEntry],
) -> List[str]:
    risks: List[str] = []
    for conflict in conflicts:
        risks.append(conflict.description)
    for view in views:
        for entry in view.loss_of_benefits[:2]:
            risks.append(f"Perte possible des avantages : {entry.text}")
        for entry in view.sanctions[:1]:
            risks.append(entry.text)
    if regulatory and not any("domiciliation" in r.casefold() for r in risks):
        risks.append("Non-respect des obligations de change (domiciliation, justificatifs).")
    return _dedupe(risks)[:5]


def _build_coverage(
    domains: List[LegalDomain],
    views: List[DomainKnowledge],
    articles_count: int,
    conflicts: List[Conflict],
) -> CoverageReport:
    view_map = {v.domain: v for v in views}
    status = {
        d: bool(view_map.get(d) and (view_map[d].queried or view_map[d].has_content))
        for d in _ordered_domains(domains)
    }
    covered = sum(1 for ok in status.values() if ok)
    total = len(status) or 1
    conflict_n = len(conflicts)

    if covered == total and conflict_n == 0 and articles_count >= 3:
        level = "élevé"
        summary = "Niveau de confiance élevé : plusieurs textes convergent et couvrent les domaines visés."
    elif covered >= max(1, total - 1) and conflict_n <= 1:
        level = "modéré"
        summary = "Niveau de confiance modéré : la plupart des domaines sont couverts."
    else:
        level = "limité"
        summary = "Niveau de confiance limité : certains domaines ou points restent partiellement documentés."

    return CoverageReport(
        domain_status=status,
        articles_used=articles_count,
        conflicts_count=conflict_n,
        level=level,
        summary=summary,
    )


def harmonize_knowledge(
    merged: MergedResult,
    question: str = "",
    profile_answers: Optional[Dict[str, str]] = None,
    *,
    speech_act: Optional[str] = None,
) -> KnowledgeGraph:
    """Organise la fusion en graphe de connaissance pour Renderer / SLM rédacteur."""
    from investment_engine.legal_profile import (
        build_legal_profile,
        enrich_question_with_profile,
        profile_complete,
    )

    q = question or merged.question

    # Sentinel posé par investment_assistant.py quand READY_TO_SEARCH est atteint :
    # la clarification est terminée, le profil est complet par définition.
    _clarification_done = (profile_answers or {}).get("__clarification_complete__") == "true"

    legal_profile = build_legal_profile(q, profile_answers)

    # Quand la clarification est terminée, forcer le statut "complete" pour que
    # render.py ne déclenche pas un second cycle de profilage.
    if _clarification_done and legal_profile.status == "incomplete":
        legal_profile = legal_profile.__class__(
            status="complete",
            profile_type=legal_profile.profile_type,
            issue=legal_profile.issue,
            missing_information=[],
            questions=[],
            answers=legal_profile.answers,
            confidence=legal_profile.confidence,
        )

    if not _clarification_done and not profile_complete(legal_profile):
        return KnowledgeGraph(
            question=q,
            legal_profile=legal_profile,
            has_exploitable_content=False,
            short_answer=[
                "La réponse dépend d'informations qui ne figurent pas dans votre question.",
                "Pour vous répondre précisément, j'ai besoin de quelques informations complémentaires.",
            ],
        )

    if legal_profile.answers:
        q = enrich_question_with_profile(q, legal_profile)

    domains = _ordered_domains(list(merged.domains))
    project = _extract_project_context(q)

    merged_advantages = merged.merged_advantages or merge_cross_domain_advantages(
        merged.agent_results or [], q,
    )
    transversal = filter_presentable_facts(
        merge_fact_entries(
            _enrich_merged_advantages(
                _sort_entries(
                    [a for a in merged_advantages if a.text and len(a.domains) > 1],
                    limit=12,
                )
            )
        )
    )
    regulatory_obligations = collect_regulatory_obligations(merged.agent_results or [], q)

    domain_views = [
        _domain_view(merged, d, _title_for_index(d, i), merged_advantages)
        for i, d in enumerate(domains)
    ]

    try:
        from investment_engine.agents.advantage_lifecycle_trace import (
            adv_lifecycle_enabled,
            log_entries,
        )

        if adv_lifecycle_enabled():
            for view in domain_views:
                log_entries(
                    "6.KnowledgeGraph.domain_views[*].advantages",
                    view.advantages or [],
                    extra=f"domain={view.domain} (pré-finalize)",
                )
    except Exception:
        pass

    conflicts = _build_conflicts(merged)
    cross_links = _build_cross_links(
        domains,
        project,
        domain_views,
        merged_advantages=transversal,
        regulatory=regulatory_obligations,
    )
    executive_summary = _build_executive_summary(
        domains, project, cross_links, transversal, speech_act=speech_act,
    )
    exchange_reasoning = build_exchange_reasoning(
        q,
        domain_views,
        regulatory_obligations=regulatory_obligations,
    )
    unanswered = _detect_unanswered(
        q, domains, domain_views, regulatory_obligations, exchange_reasoning,
    )
    coverage = _build_coverage(domains, domain_views, len(merged.articles), conflicts)
    recommendations = _build_recommendations(
        domains, project, regulatory_obligations, domain_views, transversal,
    )
    if project and project.person_profile:
        next_steps = list(recommendations)
    else:
        next_steps = _build_next_steps(recommendations, unanswered, domains)
    risk_points = _build_risk_points(conflicts, domain_views, regulatory_obligations)
    person_profile = list(project.person_profile) if project and project.person_profile else []

    all_advantages: List[LegalFactEntry] = []
    for view in domain_views:
        all_advantages.extend(view.advantages or [])
    all_advantages.extend(transversal or [])

    pre_views = [
        DomainKnowledge(
            domain=v.domain,
            title=v.title,
            advantages=list(v.advantages or []),
            obligations=list(v.obligations or []),
            conditions=list(v.conditions or []),
            restrictions=list(v.restrictions or []),
            loss_of_benefits=list(v.loss_of_benefits or []),
            sanctions=list(v.sanctions or []),
            beneficiaries=list(v.beneficiaries or []),
            queried=v.queried,
        )
        for v in domain_views
    ]
    raw_transversal = list(transversal or [])

    (
        domain_views,
        transversal,
        regulatory_obligations,
        recommendations,
        article_blocks,
        advantage_tiers,
    ) = finalize_knowledge_for_render(
        domain_views=domain_views,
        merged_advantages=transversal,
        regulatory_obligations=regulatory_obligations,
        recommendations=recommendations,
        articles=list(merged.articles),
    )

    try:
        from investment_engine.agents.advantage_lifecycle_trace import (
            adv_lifecycle_enabled,
            log_entries,
        )

        if adv_lifecycle_enabled():
            for view in domain_views:
                log_entries(
                    "6.KnowledgeGraph.domain_views[*].advantages",
                    view.advantages or [],
                    extra=f"domain={view.domain} (post-finalize)",
                )
            log_entries(
                "6.merged_advantages_transversal",
                transversal or [],
                extra="post-finalize",
            )
    except Exception:
        pass

    from investment_engine.agents.legal_applicability import (
        annotate_advantages,
        filter_tiers_to_applicable,
    )

    all_for_applicability: List[LegalFactEntry] = []
    for view in domain_views:
        all_for_applicability.extend(view.advantages or [])
    all_for_applicability.extend(transversal or [])
    annotate_advantages(all_for_applicability, q, project)

    advantage_tiers = build_advantage_tiers(all_for_applicability)
    advantage_tiers = filter_tiers_to_applicable(advantage_tiers)

    legal_conflicts = detect_legal_conflicts(domain_views, merged.conflicts or [])
    normalized_sources = sort_sources_by_priority(normalize_sources(list(merged.sources)))
    cumul_conditions = build_cumul_conditions(
        q,
        domains,
        domain_views,
        cross_links,
        conflicts,
        legal_conflicts,
        project=project,
        all_sources=normalized_sources,
    )
    legal_confidence = compute_legal_confidence(
        merged=merged,
        domain_views=domain_views,
        article_blocks=article_blocks,
        conflicts=conflicts,
        legal_conflicts=legal_conflicts,
        has_exploitable=merged.has_exploitable_content,
    )
    presentable_count = sum(
        1 for view in domain_views for a in (view.advantages or []) if is_presentable_fact(a)
    )
    presentable_count += sum(1 for a in transversal if is_presentable_fact(a))

    all_obligations: List[LegalFactEntry] = []
    for view in domain_views:
        all_obligations.extend(view.obligations or [])
    all_obligations.extend(regulatory_obligations or [])
    _, ancillary_obligations = split_obligations_by_relevance(q, all_obligations)
    exchange_reasoning = build_exchange_reasoning(
        q,
        domain_views,
        regulatory_obligations=regulatory_obligations,
        ancillary_obligations=ancillary_obligations,
    )
    unanswered = _detect_unanswered(
        q, domains, domain_views, regulatory_obligations, exchange_reasoning,
    )
    unified_conditions = collect_unified_conditions(
        domain_views, cumul_conditions, transversal,
    )
    conclusion = build_consultation_conclusion(
        q, domains, project, domain_views, ancillary_obligations,
    )
    short_answer = build_short_answer(
        q, domains, legal_confidence, presentable_count, project=project,
    )
    business_synthesis = build_business_synthesis(
        q, domain_views, unified_conditions, transversal, project=project,
    )
    if business_synthesis.key_advantages:
        synth_lines = [
            business_synthesis.why_summary,
            business_synthesis.conditions_summary,
        ]
        executive_summary = [l for l in synth_lines if l] or executive_summary

    legal_reasoning = build_legal_reasoning(
        question=q,
        domains=domains,
        project=project,
        domain_views=domain_views,
        merged_advantages=transversal,
        unified_conditions=unified_conditions,
        cumul_conditions=cumul_conditions,
        legal_conflicts=legal_conflicts,
        legal_confidence=legal_confidence,
        article_blocks=article_blocks,
        sources=normalized_sources,
        cross_links=cross_links,
        ancillary_obligations=ancillary_obligations,
        conclusion=conclusion,
        pre_views=pre_views,
        raw_transversal=raw_transversal,
        articles=list(merged.articles),
        regulatory_obligations=regulatory_obligations,
        exchange_reasoning=exchange_reasoning,
        guidance_answers=profile_answers,
        procedure_payloads=[
            payload
            for result in (merged.agent_results or [])
            for payload in (getattr(result, "procedure_payloads", None) or [])
        ],
        speech_act=speech_act,
    )

    return KnowledgeGraph(
        question=q,
        domains=domains,
        facts=merged.facts,
        articles=list(merged.articles),
        sources=normalized_sources,
        collections_queried=list(merged.collections_queried),
        project=project,
        domain_views=domain_views,
        merged_advantages=transversal,
        regulatory_obligations=regulatory_obligations,
        cross_links=cross_links,
        timeline=_build_timeline(merged),
        conflicts=conflicts,
        executive_summary=executive_summary,
        conclusion=conclusion,
        coverage=coverage,
        recommendations=recommendations,
        unanswered=unanswered,
        next_steps=next_steps,
        risk_points=risk_points,
        person_profile=person_profile,
        has_exploitable_content=merged.has_exploitable_content,
        short_answer=short_answer,
        article_blocks=article_blocks,
        advantage_tiers=advantage_tiers,
        cumul_conditions=cumul_conditions,
        legal_conflicts=legal_conflicts,
        legal_confidence=legal_confidence,
        unified_conditions=unified_conditions,
        ancillary_obligations=ancillary_obligations,
        business_synthesis=business_synthesis,
        legal_reasoning=legal_reasoning,
        legal_profile=legal_profile,
    )
