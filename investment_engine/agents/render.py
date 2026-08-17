"""Renderer — transforme KnowledgeGraph en réponse lisible (déterministe, sans SLM)."""

from __future__ import annotations

import re
from typing import List, Optional, Set, Tuple

from investment_engine.agents.base import (
    AdvantageTier,
    ArticleBlock,
    DomainKnowledge,
    KnowledgeGraph,
    LegalFactEntry,
    MergedResult,
)
from investment_engine.agents.fact_classifier import is_displayable, rank_fact_entries
from investment_engine.agents.fact_fusion import (
    dedupe_fact_list,
    filter_presentable_facts,
    fact_dedupe_key,
    is_presentable_fact,
    sort_article_blocks,
    tier_stars,
)
from investment_engine.agents.fact_merge import domains_phrase
from investment_engine.agents.fact_quality import normalize_sources, strip_sources_sections
from investment_engine.agents.harmonize import harmonize_knowledge
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

MAX_FACTS_PER_SECTION = 10

_CUMUL_ICONS = {
    "compatible": "✔ compatible",
    "conditional": "✔ compatible sous conditions",
    "verify": "⚠ nécessite une vérification",
    "incompatible": "✘ incompatible",
}

_CONFIDENCE_TONE = {
    "Très élevé": "Les éléments ci-dessous reposent sur une base documentaire solide.",
    "Élevé": "Les dispositions identifiées sont étayées par plusieurs sources concordantes.",
    "Moyen": "Certains points méritent une confirmation auprès des textes complets.",
    "Faible": "Les informations disponibles restent partielles ; prudence recommandée.",
}

_DOMAIN_SHORT: dict[LegalDomain, str] = {
    "finance": "Loi de finances",
    "investment": "Loi sur l'investissement",
    "exchange": "Code des changes",
}

_DOMAIN_LABELS_RENDER: dict[LegalDomain, str] = {
    "finance": "lois de finances",
    "investment": "loi sur l'investissement",
    "exchange": "code des changes",
}


def _top_facts(entries: List[LegalFactEntry], limit: int = MAX_FACTS_PER_SECTION) -> List[LegalFactEntry]:
    return rank_fact_entries(entries, limit=limit)


def _format_entry_sources(entry: LegalFactEntry) -> str:
    if not entry.sources:
        return ""
    # Toujours dédupliquer
    sources = list(dict.fromkeys(entry.sources))
    if len(entry.domains) > 1 and len(sources) > 1:
        parts: List[str] = []
        for i, domain in enumerate(entry.domains):
            src = sources[i] if i < len(sources) else sources[0]
            short = _DOMAIN_SHORT.get(domain, domain)
            parts.append(f"{short} — {src}")
        return " ; ".join(parts)
    if len(sources) > 1:
        return " ; ".join(sources[:3])
    return sources[0]


def _format_fact_inline(entry: LegalFactEntry) -> str:
    """Citation inline courte pour traçabilité immédiate."""
    text = (entry.label or entry.text or "").strip().rstrip(".")
    if not text:
        return ""
    cited = _format_entry_sources(entry)
    if cited:
        return f"{text} ({cited})"
    if len(entry.domains) > 1:
        return f"{text} {domains_phrase(entry.domains)}"
    return text


def _render_enriched_fact(
    entry: LegalFactEntry,
    *,
    strict: bool = True,
    section: str = "any",
    show_conditions: bool = True,
    show_exceptions: bool = True,
    show_sources: bool = True,
) -> List[str]:
    """Bloc fiche : intitulé + nature + bénéficiaires + description + source."""
    if strict and not is_displayable(entry, section=section):
        return []
    if not entry.text or entry.fact_type == "other":
        return []

    lines: List[str] = []
    title = (entry.label or entry.text).strip().rstrip(".")
    if title and title[0].islower() and not title.lower().startswith("prime"):
        return []

    lines.append(f"• {title}")

    if entry.nature and entry.nature.casefold() not in title.casefold():
        lines.append(f"  Nature : {entry.nature}")

    if entry.beneficiaries:
        ben = " ; ".join(dict.fromkeys(entry.beneficiaries[:3]))
        lines.append(f"  Bénéficiaires : {ben}")

    if entry.description and entry.description.casefold() != title.casefold():
        lines.append(f"  {entry.description.rstrip('.')}.")
    elif " : " in (entry.text or "") and entry.label:
        _, _, desc = entry.text.partition(" : ")
        if desc.strip() and desc.strip().casefold() != title.casefold():
            lines.append(f"  {desc.strip().rstrip('.')}.")

    if show_conditions:
        for cond in (entry.conditions or [])[:2]:
            if cond and not cond.casefold().startswith("le bénéfice"):
                lines.append(f"  Conditions : {cond.rstrip('.')}.")

    if show_exceptions:
        for exc in (getattr(entry, "exceptions", None) or [])[:2]:
            if exc:
                lines.append(f"  Exceptions : {exc.rstrip('.')}.")

    if show_sources:
        cited = _format_entry_sources(entry)
        if cited:
            if " + " in cited or ";" in cited:
                lines.append(f"  Sources : {cited}")
            else:
                lines.append(f"  Source : {cited}")
    return lines


def _collect_shared_conditions(entries: List[LegalFactEntry]) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for entry in entries or []:
        for cond in entry.conditions or []:
            key = re.sub(r"\s+", " ", (cond or "").strip().casefold())
            if not key or key in seen or key.startswith("le bénéfice"):
                continue
            seen.add(key)
            out.append(cond.strip().rstrip("."))
    return out[:6]


def _collect_shared_exceptions(
    advantages: List[LegalFactEntry],
    restrictions: List[LegalFactEntry],
) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for entry in list(advantages or []) + list(restrictions or []):
        values = list(getattr(entry, "exceptions", None) or [])
        if entry.fact_type == "restriction" and (entry.description or entry.label):
            values.append(entry.description or entry.label)
        for exc in values:
            key = re.sub(r"\s+", " ", (exc or "").strip().casefold())
            if re.search(r"v[ée]hicule|mat[ée]riel|exclu", key):
                key = "vehicules_materiels_exclus"
                exc = "Certains véhicules et matériels sont exclus du régime préférentiel"
            if not key or key in seen:
                continue
            seen.add(key)
            out.append((exc or "").strip().rstrip("."))
    return out[:4]


def _format_sources_block(sources: List[str]) -> str:
    if not sources:
        return ""
    grouped = _group_sources_by_domain(sources)
    lines = ["**Sources principales**", ""]
    if not any(grouped.values()):
        lines.extend(f"• {src}" for src in sources)
        return "\n".join(lines)
    order = ("finance", "investment", "exchange", "company", "other")
    titles = {
        "finance": "Loi de finances",
        "investment": "Loi sur l'investissement",
        "exchange": "Code des changes",
        "company": "Code des sociétés commerciales",
        "other": "Autres",
    }
    for key in order:
        items = grouped.get(key) or []
        if not items:
            continue
        lines.append(titles[key])
        lines.extend(f"• {src}" for src in items)
        lines.append("")
    return "\n".join(lines).rstrip()


def _group_sources_by_domain(sources: List[str]) -> dict:
    from investment_engine.legal_references import classify_citation_domain

    groups: dict = {
        "finance": [],
        "investment": [],
        "exchange": [],
        "company": [],
        "other": [],
    }
    for src in sources:
        domain = classify_citation_domain(src)
        key = domain if domain in groups else "other"
        groups[key].append(src)
    return groups


def format_sources_block(sources: List[str]) -> str:
    return _format_sources_block(sources)


def append_sources_to_answer(answer: str, sources: List[str]) -> str:
    """Ajoute la bibliographie finale sans retirer les sources inline des faits."""
    text = (answer or "").strip()
    clean_sources = normalize_sources(sources)
    if not text or not clean_sources:
        return text
    block = _format_sources_block(clean_sources)
    if "**Sources**" in text or "**Sources principales**" in text:
        return text
    return f"{text}\n\n{block}" if block else text


def _render_fact_lines(
    entries: List[LegalFactEntry],
    *,
    section: str = "any",
    strict: bool = True,
    enriched: bool = False,
    show_conditions: bool = True,
    show_exceptions: bool = True,
    show_sources: bool = True,
    limit: int = MAX_FACTS_PER_SECTION,
) -> List[str]:
    lines: List[str] = []
    for entry in _top_facts(entries, limit=limit):
        if enriched:
            lines.extend(
                _render_enriched_fact(
                    entry,
                    strict=strict,
                    section=section,
                    show_conditions=show_conditions,
                    show_exceptions=show_exceptions,
                    show_sources=show_sources,
                )
            )
        else:
            if strict and not is_displayable(entry, section=section):
                continue
            if not entry.text or entry.fact_type == "other":
                continue
            if not enriched and not show_sources:
                label = (entry.label or entry.text or "").strip().rstrip(".")
                if label:
                    lines.append(f"• {label}")
                continue
            line = _format_fact_inline(entry)
            if line:
                lines.append(f"• {line}" if not line.startswith("•") else line)
    return lines


def render_knowledge_graph(kg: KnowledgeGraph) -> str:
    """Produit la réponse à partir du KnowledgeGraph harmonisé."""
    try:
        from investment_engine.agents.advantage_lifecycle_trace import log_renderer

        log_renderer(kg)
    except Exception:
        pass

    if kg.legal_profile and kg.legal_profile.status == "incomplete":
        return _render_profile_clarification(kg.legal_profile)

    if not kg.domains:
        return (
            "### Réponse\n\n"
            "Les textes juridiques indexés ne permettent pas de répondre à cette question."
        )

    # Branche comparaison : tableau dynamique (faits uniquement)
    from investment_engine.agents.comparison_render import (
        render_comparison_table,
        should_render_comparison,
    )

    if should_render_comparison(kg.question):
        return render_comparison_table(kg)

    return _render_production_graph(kg)


def _render_profile_clarification(profile) -> str:
    """Demande les informations manquantes avant réponse juridique."""
    from investment_engine.legal_profile import profile_clarification_intro

    parts: List[str] = ["### Réponse", ""]
    parts.extend(profile_clarification_intro(profile))

    for i, question in enumerate(profile.questions or [], start=1):
        parts.append(f"**{i}. {question.prompt}**")
        parts.append("")
        for opt in question.options:
            parts.append(f"○ {opt}")
        parts.append("")

    if not profile.questions and profile.missing_information:
        parts.append("Informations encore nécessaires :")
        for field in profile.missing_information:
            parts.append(f"• {field}")
        parts.append("")

    parts.append(
        "_Au regard des textes consultés, une réponse fiable nécessite "
        "de préciser ces éléments avant d'identifier les dispositifs applicables._"
    )
    return "\n".join(parts).strip()


def _is_title_only_report_advantage(adv) -> bool:
    """True si l'avantage n'est qu'un intitulé d'article sans fait."""
    try:
        from investment_engine.agents.legal_fact_parser import is_article_title_like
    except ImportError:
        is_article_title_like = None  # type: ignore

    label = (getattr(adv, "label", None) or "").strip()
    desc = (getattr(adv, "description", None) or "").strip()
    if getattr(adv, "has_substantive_fact", None):
        if adv.has_substantive_fact:
            return False
    if desc and desc.casefold() != label.casefold():
        return False
    if getattr(adv, "beneficiaries", None) or getattr(adv, "conditions", None) or getattr(adv, "exceptions", None):
        return False
    if getattr(adv, "frequency", None):
        return False
    if is_article_title_like and is_article_title_like(label):
        return True
    # Titre générique sans substance
    if re.match(
        r"^(?:r[ée]vision|avantages?|dispositions?|mesures?)\b",
        label,
        re.I,
    ) and not desc:
        return True
    return False


def _render_report_advantage(adv, *, show_unsatisfied: bool = False) -> List[str]:
    """Fiche structurée pour un ReportAdvantage (fait juridique, pas titre seul)."""
    if _is_title_only_report_advantage(adv):
        try:
            from investment_engine.agents.advantage_lifecycle_trace import removed

            removed(
                fonction="_render_report_advantage",
                raison="titre seul / pas de fait substantiel (is_title_only)",
                content=adv,
                article="; ".join(list(getattr(adv, "sources", None) or [])[:2]),
            )
        except Exception:
            pass
        return []

    lines: List[str] = []
    label = (adv.label or "").strip().rstrip(".")
    desc = (getattr(adv, "description", None) or "").strip().rstrip(".")

    # Afficher le fait (description) en tête ; le label sert si description absente
    head = desc if desc and desc.casefold() != label.casefold() else label
    if not head:
        return []
    lines.append(f"• {head}")

    beneficiaries = list(getattr(adv, "beneficiaries", None) or [])
    if beneficiaries:
        lines.append(f"  Bénéficiaires : {' ; '.join(dict.fromkeys(beneficiaries[:3]))}.")

    for cond in list(getattr(adv, "conditions", None) or [])[:3]:
        if cond and not str(cond).casefold().startswith("le bénéfice"):
            lines.append(f"  Conditions : {str(cond).rstrip('.')}.")

    freq = (getattr(adv, "frequency", None) or "").strip()
    if freq:
        lines.append(f"  Fréquence : {freq.rstrip('.')}.")
    duration = (getattr(adv, "duration", None) or "").strip()
    if duration:
        lines.append(f"  Durée : {duration.rstrip('.')}.")

    for exc in list(getattr(adv, "exceptions", None) or [])[:2]:
        if exc:
            lines.append(f"  Exceptions : {str(exc).rstrip('.')}.")

    sources = list(getattr(adv, "sources", None) or [])
    if sources:
        lines.append(f"  Fondements : {' ; '.join(dict.fromkeys(sources[:5]))}.")

    if getattr(adv, "motif", None) and not beneficiaries and not sources:
        # Motif générique peu utile si déjà des faits
        pass

    if getattr(adv, "admin_verifications", None):
        lines.append("  Vérifications administratives :")
        for ac in adv.admin_verifications[:3]:
            lines.append(f"    • {ac}")

    if getattr(adv, "reason", None):
        lines.append(f"  — {adv.reason}")

    if show_unsatisfied:
        for uc in list(getattr(adv, "unsatisfied", None) or [])[:2]:
            lines.append(f"  • {uc}")

    lines.append("")
    return lines


def _render_from_legal_report(kg: KnowledgeGraph) -> Optional[str]:
    """Façade : Presentation Layer (LegalTheme → PresentationModel → display).

    Le moteur métier reste inchangé ; cette fonction ne fait que consommer
    LegalReport et déléguer au renderer passif.
    """
    lr = kg.legal_reasoning
    if not lr or not lr.legal_report:
        return None

    try:
        from investment_engine.presentation import present_knowledge_graph

        body = present_knowledge_graph(kg)
        if body:
            return body
    except Exception:
        pass

    # Fallback minimal si la Presentation Layer ne produit rien
    return _render_from_legal_report_legacy(kg)


def _render_from_legal_report_legacy(kg: KnowledgeGraph) -> Optional[str]:
    """Chemin legacy (listes plates) — filet de sécurité rétrocompat."""
    lr = kg.legal_reasoning
    if not lr or not lr.legal_report:
        return None
    report = lr.legal_report
    parts: List[str] = ["### Réponse", ""]

    # 1. Synthèse
    if report.executive_summary:
        parts.extend(["**Synthèse**", ""])
        parts.extend(report.executive_summary)
        parts.append("")
    elif kg.short_answer or kg.executive_summary:
        short = kg.short_answer or kg.executive_summary[:2]
        parts.extend(short)
        parts.append("")

    # 2. Avantages (applicables → sous réserve → conditionnels → non applicables)
    applicable_blocks: List[str] = []
    for adv in report.applicable_advantages or []:
        applicable_blocks.extend(_render_report_advantage(adv))
    if applicable_blocks:
        parts.extend(["**Avantages applicables**", ""])
        parts.extend(applicable_blocks)

    reserved_blocks: List[str] = []
    for adv in report.reserved_advantages or []:
        reserved_blocks.extend(_render_report_advantage(adv))
    if reserved_blocks:
        parts.extend(["**Avantages applicables sous réserve**", ""])
        parts.extend(reserved_blocks)

    conditional_blocks: List[str] = []
    for adv in report.conditional_advantages or []:
        conditional_blocks.extend(_render_report_advantage(adv, show_unsatisfied=True))
    if conditional_blocks:
        parts.extend(["**Avantages soumis à conditions**", ""])
        parts.extend(conditional_blocks)

    non_app_blocks: List[str] = []
    for adv in report.non_applicable_advantages or []:
        non_app_blocks.extend(_render_report_advantage(adv, show_unsatisfied=True))
    if non_app_blocks:
        parts.extend(["**Avantages non applicables**", ""])
        parts.extend(non_app_blocks)

    # 3. Conditions
    if report.remaining_conditions:
        parts.extend(["**Conditions**", ""])
        parts.extend(f"• {c}" for c in report.remaining_conditions)
        parts.append("")

    # 4. Exceptions / Limites
    if report.limitations:
        parts.extend(["**Exceptions et limites**", ""])
        parts.extend(f"• {lim}" for lim in report.limitations)
        parts.append("")

    # 5. Articles / Fondements
    if report.legal_basis_grouped:
        parts.extend(["**Articles juridiques**", ""])
        parts.extend(report.legal_basis_grouped)
        parts.append("")
    elif report.legal_basis:
        parts.extend(["**Articles juridiques**", ""])
        parts.extend(f"• {s}" for s in report.legal_basis[:8])
        parts.append("")

    # 6. Obligations change / admin
    if report.code_changes and not report.administrative_obligations:
        parts.extend(["**Obligations du Code des changes**", ""])
        parts.extend(report.code_changes)
        parts.append("")

    if report.administrative_obligations:
        parts.extend(["**Obligations administratives**", ""])
        parts.extend(f"• {ob}" for ob in report.administrative_obligations)
        parts.append("")

    if report.exclusions:
        parts.extend(["**Éléments écartés**", ""])
        parts.extend(f"• {exc}" for exc in report.exclusions)
        parts.append("")

    if report.risks:
        parts.extend(["**Risques**", ""])
        parts.extend(f"• {r}" for r in report.risks)
        parts.append("")

    if lr.conflicts:
        parts.extend(["**Conflits juridiques**", ""])
        parts.extend(_render_reasoning_conflicts(lr.conflicts))
        parts.append("")
    elif kg.legal_conflicts:
        parts.extend(["**Conflits juridiques**", ""])
        parts.extend(_render_legal_conflicts(kg.legal_conflicts))
        parts.append("")

    if kg.unanswered:
        parts.extend(["**Informations non retrouvées**", ""])
        parts.extend(f"• {u}" for u in kg.unanswered)
        parts.append("")

    concl = report.conclusion or kg.conclusion
    if concl:
        parts.extend(["**Conclusion**", ""])
        parts.extend(concl)
        parts.append("")

    context_parts: List[str] = []
    if kg.person_profile:
        context_parts.append("Profil : " + " ; ".join(kg.person_profile[:4]))
    if report.legal_case_summary:
        context_parts.extend(report.legal_case_summary[:6])
    if report.legal_reasoning:
        context_parts.extend(report.legal_reasoning[:4])
    if context_parts:
        parts.extend(["**Contexte**", ""])
        parts.extend(f"• {c}" if not str(c).startswith("•") else str(c) for c in context_parts)
        parts.append("")

    body = "\n".join(parts).strip()
    if not kg.has_exploitable_content:
        body = (
            "### Réponse\n\n"
            "Les extraits consultés ne contiennent pas d'information suffisamment "
            "précise pour répondre sur tous les aspects de la question.\n\n"
            + body.split("### Réponse", 1)[-1].strip()
        )
    return body


def _render_production_graph(kg: KnowledgeGraph) -> str:
    """Structure consultation : réponse → dossier → raisonnement → avantages."""
    consolidated = _render_from_legal_report(kg)
    if consolidated:
        return consolidated

    parts: List[str] = ["### Réponse", ""]

    # 1. Réponse directe
    short = kg.short_answer or (kg.executive_summary[:2] if kg.executive_summary else [])
    if short:
        parts.extend(short)
        parts.append("")

    if kg.person_profile:
        parts.extend(["**Profil identifié**", ""])
        parts.extend(f"• {p}" for p in kg.person_profile)
        parts.append("")

    # Avis juridique argumenté (raisonnement Phase 6)
    dossier_section = _render_case_dossier(kg)
    if dossier_section:
        parts.extend(dossier_section)
        parts.append("")

    opinion_section = _render_legal_opinion(kg)
    if opinion_section:
        parts.extend(opinion_section)
        parts.append("")

    # 2. Pourquoi ?
    why = _render_pourquoi(kg)
    if why:
        parts.extend(["**Pourquoi ?**", ""])
        parts.extend(why)
        parts.append("")

    # 3. Avantages applicables (APPLICABLE strict)
    adv_section = _render_main_advantages(kg)
    if adv_section:
        parts.extend(["**Avantages applicables**", ""])
        parts.extend(adv_section)
        parts.append("")

    # 3b. Avantages applicables sous réserve
    reserved_section = _render_reserved_advantages(kg)
    if reserved_section:
        parts.extend(["**Avantages applicables sous réserve**", ""])
        parts.extend(reserved_section)
        parts.append("")

    # 3c. Avantages soumis à conditions (CONDITIONNEL)
    conditional_section = _render_conditional_advantages(kg)
    if conditional_section:
        parts.extend(["**Avantages soumis à conditions**", ""])
        parts.extend(conditional_section)
        parts.append("")

    # 3d. Avantages non applicables (NON_APPLICABLE)
    non_applicable_section = _render_non_applicable_advantages(kg)
    if non_applicable_section:
        parts.extend(["**Avantages non applicables**", ""])
        parts.extend(non_applicable_section)
        parts.append("")

    # 3d. Code des changes — obligations et procédures
    exchange_section = _render_exchange_reasoning(kg)
    if exchange_section:
        parts.extend(["**Obligations du Code des changes**", ""])
        parts.extend(exchange_section)
        parts.append("")

    # 4. Conditions unifiées (sans doublon cumul / éligibilité)
    if kg.unified_conditions:
        parts.extend(["**Conditions**", ""])
        parts.extend(f"• {c}" for c in kg.unified_conditions)
        parts.append("")

    # 5. Limites
    limits_section = _render_global_limits(kg)
    if limits_section:
        parts.extend(["**Limites**", ""])
        parts.extend(limits_section)
        parts.append("")

    # 6. Autres obligations (change, faible pertinence)
    ancillary = _render_ancillary_obligations(kg)
    if ancillary:
        parts.extend(["**Autres obligations**", ""])
        parts.extend(ancillary)
        parts.append("")

    # Obligations centrales (hors change annexé)
    core_ob = _render_core_obligations(kg)
    if core_ob:
        parts.extend(["**Obligations**", ""])
        parts.extend(core_ob)
        parts.append("")

    # Conflits juridiques
    if kg.legal_reasoning and kg.legal_reasoning.conflicts:
        parts.extend(["**Conflits juridiques**", ""])
        parts.extend(_render_reasoning_conflicts(kg.legal_reasoning.conflicts))
        parts.append("")
    elif kg.legal_conflicts:
        parts.extend(["**Conflits juridiques**", ""])
        parts.extend(_render_legal_conflicts(kg.legal_conflicts))
        parts.append("")
    elif kg.conflicts:
        parts.extend(["**Points d'attention**", ""])
        parts.extend(f"• {c.description}" for c in kg.conflicts)
        parts.append("")

    # 7. Fondement juridique (preuves par article)
    foundation = _render_legal_foundation(kg)
    if foundation:
        parts.extend(["**Fondement juridique**", ""])
        parts.extend(foundation)
        parts.append("")

    if kg.recommendations and kg.legal_confidence and kg.legal_confidence.level in ("Moyen", "Faible"):
        parts.extend(["**Recommandations**", ""])
        for rec in kg.recommendations[:4]:
            parts.append(f"• {rec}")
        parts.append("")

    if kg.unanswered:
        parts.extend(["**Informations non retrouvées**", ""])
        parts.extend(f"• {u}" for u in kg.unanswered)
        parts.append("")

    # 8. Conclusion synthétique
    if kg.conclusion:
        parts.extend(["**Conclusion**", ""])
        parts.extend(kg.conclusion)
        parts.append("")

    body = "\n".join(parts).strip()
    if not kg.has_exploitable_content:
        body = (
            "### Réponse\n\n"
            "Les extraits consultés ne contiennent pas d'information suffisamment "
            "précise pour répondre sur tous les aspects de la question.\n\n"
            + body.split("### Réponse", 1)[-1].strip()
        )

    return body


def _render_case_dossier(kg: KnowledgeGraph) -> List[str]:
    """Dossier juridique du demandeur — narratives partagées une seule fois."""
    lr = kg.legal_reasoning
    if not lr or not lr.case_summary:
        return []
    cs = lr.case_summary
    lines: List[str] = []
    if cs.shared_narratives:
        lines.append("**Dossier juridique**")
        lines.append("")
        lines.extend(cs.shared_narratives)
        lines.append("")
    elif cs.dossier_intro:
        lines.extend(cs.dossier_intro)
    return lines


def _render_legal_opinion(kg: KnowledgeGraph) -> List[str]:
    """Avis juridique : Avis → Analyse → Fondement → Risques → (renvoi conclusion)."""
    lr = kg.legal_reasoning
    if not lr or not lr.legal_opinion:
        return []
    op = lr.legal_opinion
    lines: List[str] = ["**Avis juridique**", ""]

    if op.avis:
        lines.extend(["**Avis**", "", op.avis, ""])

    if op.analyse:
        lines.append("**Analyse**")
        lines.append("")
        # Narratives dossier déjà affichées — ne pas répéter
        shared = set(
            (lr.case_summary.shared_narratives if lr.case_summary else []) or []
        )
        for item in op.analyse:
            if item in shared:
                continue
            lines.append(item)
        lines.append("")

    if lr.exclusions:
        lines.append("**Éléments écartés**")
        lines.append("")
        for exc in lr.exclusions[:4]:
            lines.append(f"*{exc.advantage_label}* non retenu :")
            lines.extend(f"- {r}" for r in exc.reasons[:3])
            lines.append("")

    if op.fondement:
        lines.append("**Fondement**")
        lines.append("")
        lines.append("Fondé sur :")
        for ev in op.fondement[:8]:
            lines.append(f"- {ev.citation}")
        lines.append("")

    if op.risques:
        lines.append("**Risques**")
        lines.append("")
        for risk in op.risques[:5]:
            lines.append(f"- {risk}")
        lines.append("")

    return lines


def _render_reasoning_conflicts(conflicts) -> List[str]:
    lines: List[str] = []
    for conflict in conflicts:
        lines.append(conflict.alert)
        lines.append(f"• Texte A : {conflict.text_a}")
        lines.append(f"• Texte B : {conflict.text_b}")
        lines.append(f"• Nature : {conflict.conflict_nature}")
        lines.append(f"• Recommandation : {conflict.recommendation}")
        lines.append("")
    return lines


def _render_pourquoi(kg: KnowledgeGraph) -> List[str]:
    """Explication métier — enrichie par le raisonnement juridique si disponible."""
    if kg.legal_reasoning and kg.legal_reasoning.analysis:
        lines = list(kg.legal_reasoning.analysis)
        if kg.legal_reasoning.cumul_analysis:
            lines.extend(kg.legal_reasoning.cumul_analysis.reasoning)
        return lines[:10]

    lines: List[str] = []
    ordered = [d for d in DOMAIN_ORDER if d in (kg.domains or [])]

    if len(ordered) >= 2:
        lines.append("Le projet relève simultanément :")
        for d in ordered:
            lines.append(f"- {_DOMAIN_LABELS_RENDER.get(d, d)}")
        lines.append("")

    has_exchange = "exchange" in ordered or bool(kg.ancillary_obligations)
    q_cf = (kg.question or "").casefold()
    is_cumul = bool(re.search(r"cumul|cumuler", q_cf))
    if has_exchange and is_cumul and not re.search(
        r"change|domiciliation|devise", q_cf,
    ):
        lines.append("Le code des changes n'empêche pas le cumul.")
        lines.append("Il impose uniquement certaines obligations.")
    elif kg.cross_links:
        for link in kg.cross_links[:2]:
            if link.description and link.description not in lines:
                lines.append(link.description)

    if not lines and kg.executive_summary:
        for item in kg.executive_summary[:4]:
            if item and not item.startswith("•"):
                lines.append(item)
            elif item:
                lines.append(item.lstrip("• ").strip())

    return lines[:8]


def _render_advantage_applicability(kg: KnowledgeGraph) -> List[str]:
    """Justification détaillée par avantage retenu (APPLICABLE uniquement)."""
    if not kg.legal_reasoning or not kg.legal_reasoning.advantage_applicability:
        return []
    lines: List[str] = []
    for adv in kg.legal_reasoning.advantage_applicability[:5]:
        if getattr(adv, "status", "APPLICABLE") != "APPLICABLE":
            continue
        lines.append(f"*{adv.advantage_label}* — applicable :")
        lines.extend(f"- {r}" for r in adv.applicable_because)
        lines.append("")
    return lines


def _render_exchange_reasoning(kg: KnowledgeGraph) -> List[str]:
    """Obligations, procédures et documents du Code des changes."""
    if not kg.legal_reasoning or not kg.legal_reasoning.exchange_reasoning:
        return []
    ex = kg.legal_reasoning.exchange_reasoning
    if not ex.active:
        return []

    lines: List[str] = []
    if ex.summary:
        lines.append(ex.summary)
        lines.append("")

    def _section(title: str, items: List[str]) -> None:
        if not items:
            return
        lines.append(f"*{title}*")
        lines.extend(f"• {item}" for item in items[:6])
        lines.append("")

    _section("Obligations", ex.obligations)
    _section("Procédures", ex.procedures)
    _section("Autorisations", ex.authorizations)
    _section("Documents requis", ex.documents)
    _section("Interdictions", ex.prohibitions)
    return lines


def _render_reserved_advantages(kg: KnowledgeGraph) -> List[str]:
    """Avantages applicables sous réserve — exigences administratives."""
    items = []
    if kg.legal_reasoning and kg.legal_reasoning.reserved_advantages:
        items = kg.legal_reasoning.reserved_advantages
    if not items:
        return []

    lines: List[str] = []
    for item in items[:6]:
        lines.append(f"• *{item.advantage_label}*")
        if item.reason:
            lines.append(f"  — {item.reason}")
        for fact in getattr(item, "established_facts", None) or []:
            lines.append(f"  {fact}")
        if item.administrative_conditions:
            lines.append("  Vérifications administratives restantes :")
            for ac in item.administrative_conditions[:4]:
                lines.append(f"    • {ac}")
        lines.append("")
    return lines


def _render_conditional_advantages(kg: KnowledgeGraph) -> List[str]:
    """Avantages identifiés dans les textes mais non confirmés pour le profil utilisateur."""
    conditional = []
    if kg.legal_reasoning and kg.legal_reasoning.conditional_advantages:
        conditional = kg.legal_reasoning.conditional_advantages
    if not conditional:
        return []

    lines: List[str] = []
    tre_intro = False
    q_cf = (kg.question or "").casefold()
    if "tre" in q_cf or "résidant" in q_cf or "etranger" in q_cf:
        tre_intro = True

    if tre_intro and conditional:
        lines.append(
            "En tant que TRE, certains dispositifs existent dans les textes consultés. "
            "Les avantages ci-dessous ne sont toutefois pas confirmés comme immédiatement "
            "applicables à votre situation :"
        )
        lines.append("")

    for item in conditional[:6]:
        lines.append(f"• *{item.advantage_label}*")
        if item.reason:
            lines.append(f"  — {item.reason}")
        elif item.unsatisfied_conditions:
            lines.append(
                "  — " + "; ".join(item.unsatisfied_conditions[:2])
            )
        lines.append("")

    return lines


def _render_non_applicable_advantages(kg: KnowledgeGraph) -> List[str]:
    """Avantages dont le bénéficiaire est incompatible avec le profil utilisateur."""
    items = []
    if kg.legal_reasoning and kg.legal_reasoning.non_applicable_advantages:
        items = kg.legal_reasoning.non_applicable_advantages
    if not items:
        return []

    lines: List[str] = [
        "Les dispositifs suivants figurent dans les textes consultés mais "
        "ne s'appliquent pas au profil décrit dans votre question :",
        "",
    ]
    for item in items[:6]:
        lines.append(f"• *{item.advantage_label}*")
        if item.reason:
            lines.append(f"  — {item.reason}")
        lines.append("")
    return lines


def _advantage_label(entry: LegalFactEntry) -> str:
    return (entry.label or entry.text or "").strip().rstrip(".")


def _render_main_advantages(kg: KnowledgeGraph) -> List[str]:
    """Avantages triés par tier — jamais de bloc article vide."""
    lines: List[str] = []
    seen: Set[Tuple[str, ...]] = set()

    for tier in kg.advantage_tiers or []:
        if tier.tier == "low" and not any(is_presentable_fact(e) for e in tier.entries):
            continue
        tier_lines: List[str] = []
        for entry in tier.entries:
            if getattr(entry, "applicability_status", "APPLICABLE") != "APPLICABLE":
                continue
            key = fact_dedupe_key(entry, include_sources=False)
            if key in seen:
                continue
            label = _advantage_label(entry)
            if not label or label[0].islower() and not label.lower().startswith("prime"):
                continue
            seen.add(key)
            stars = tier.stars or tier_stars(tier.tier)
            tier_lines.append(f"{stars} {label}".strip() if stars else f"• {label}")
        if tier_lines:
            if lines:
                lines.append("")
            lines.extend(tier_lines)

    if not lines:
        for view in kg.domain_views or []:
            for entry in filter_presentable_facts(view.advantages or [])[:6]:
                if getattr(entry, "applicability_status", "APPLICABLE") != "APPLICABLE":
                    continue
                key = fact_dedupe_key(entry, include_sources=False)
                if key in seen:
                    continue
                label = _advantage_label(entry)
                if label:
                    seen.add(key)
                    lines.append(f"• {label}")

    return lines


def _main_advantage_keys(kg: KnowledgeGraph) -> Set[Tuple[str, ...]]:
    keys: Set[Tuple[str, ...]] = set()
    for tier in kg.advantage_tiers or []:
        for entry in tier.entries or []:
            keys.add(fact_dedupe_key(entry, include_sources=False))
    return keys


def _render_legal_foundation(kg: KnowledgeGraph) -> List[str]:
    """Preuves juridiques par article — sans répéter les avantages du corps."""
    lines: List[str] = []
    blocks = sort_article_blocks(kg.article_blocks or [])
    main_keys = _main_advantage_keys(kg)

    for block in blocks:
        if not block.is_substantive:
            continue
        block_lines: List[str] = [f"**{block.article_ref}**"]
        for entry in block.advantages or []:
            if fact_dedupe_key(entry, include_sources=False) in main_keys:
                continue
            label = _advantage_label(entry)
            if label:
                block_lines.append(f"- {label}")
        for entry in block.conditions or []:
            label = _advantage_label(entry)
            if label:
                block_lines.append(f"- {label}")
        for entry in block.limits or []:
            label = _advantage_label(entry)
            if label:
                block_lines.append(f"- {label}")
        for entry in block.obligations or []:
            label = _advantage_label(entry)
            if label:
                block_lines.append(f"- {label}")

        if len(block_lines) <= 1:
            continue
        if lines:
            lines.append("")
        lines.extend(block_lines)

    return lines


def _render_ancillary_obligations(kg: KnowledgeGraph) -> List[str]:
    entries = dedupe_fact_list(kg.ancillary_obligations or [])
    if not entries:
        return []
    return _render_fact_lines(
        entries, section="obligation", strict=False, enriched=False, show_sources=False,
    )


def _render_core_obligations(kg: KnowledgeGraph) -> List[str]:
    ancillary_keys = {
        fact_dedupe_key(e, include_sources=False) for e in (kg.ancillary_obligations or [])
    }
    entries = _collect_global_entries(kg, "obligations")
    core = [e for e in entries if fact_dedupe_key(e, include_sources=False) not in ancillary_keys]
    if not core:
        return []
    return _render_fact_lines(
        core, section="obligation", strict=False, enriched=False, show_sources=False,
    )


def _advantages_in_blocks(kg: KnowledgeGraph) -> Set[Tuple[str, ...]]:
    keys: Set[Tuple[str, ...]] = set()
    for block in kg.article_blocks or []:
        for entry in block.advantages or []:
            keys.add(fact_dedupe_key(entry, include_sources=False))
    return keys


def _render_advantages_section(kg: KnowledgeGraph) -> List[str]:
    lines: List[str] = []
    in_blocks = _advantages_in_blocks(kg)

    if kg.article_blocks:
        for block in kg.article_blocks:
            block_lines = _render_article_block(block)
            if block_lines:
                if lines:
                    lines.append("")
                lines.extend(block_lines)

    # Avantages non rattachés à un article : affichés par tiers (tous les présentables)
    orphan_entries: List[LegalFactEntry] = []
    for tier in kg.advantage_tiers or []:
        for entry in tier.entries:
            key = fact_dedupe_key(entry, include_sources=False)
            if key in in_blocks:
                continue
            if is_presentable_fact(entry) or entry.question_match or entry.score >= 0.35:
                orphan_entries.append(entry)

    if orphan_entries:
        tiers = kg.advantage_tiers or []
        if not tiers:
            tiers = [AdvantageTier(tier="relevant", label="Pertinents", entries=orphan_entries)]
        for tier in tiers:
            group = [
                e for e in tier.entries
                if fact_dedupe_key(e, include_sources=False) not in in_blocks
                and (is_presentable_fact(e) or e.score >= 0.35)
            ]
            if not group:
                continue
            if tier.tier == "low" and not any(is_presentable_fact(e) for e in group):
                continue
            fact_lines = _render_fact_lines(
                group,
                section="advantage",
                strict=False,
                enriched=True,
                show_conditions=False,
                show_sources=False,
                limit=20,
            )
            if not fact_lines:
                continue
            if lines:
                lines.append("")
            lines.append(tier.label)
            lines.extend(fact_lines)

    if not lines:
        for view in kg.domain_views:
            grouped = _render_advantages_grouped(view.advantages, show_conditions=False)
            if grouped:
                lines.append(f"*{view.title}*")
                lines.extend(grouped)
                lines.append("")
    return lines


def _render_article_block(block: ArticleBlock) -> List[str]:
    if not block or not block.has_content:
        return []
    if block.article_ref.casefold() in ("_sans_article_", "sans article"):
        return []

    lines: List[str] = [f"**{block.article_ref}**"]

    if block.advantages:
        lines.append("Avantages")
        lines.extend(
            _render_fact_lines(
                block.advantages,
                section="advantage",
                strict=False,
                enriched=True,
                show_conditions=False,
                show_sources=False,
                limit=20,
            )
        )

    if block.sources:
        lines.append("Sources")
        for src in block.sources:
            lines.append(f"• {src}")

    return lines


def _render_article_block_advantages(block: ArticleBlock) -> List[str]:
    return _render_article_block(block)


def _collect_global_entries(kg: KnowledgeGraph, attr: str) -> List[LegalFactEntry]:
    entries: List[LegalFactEntry] = []
    for view in kg.domain_views or []:
        if attr == "limits":
            entries.extend(view.restrictions or [])
            entries.extend(view.loss_of_benefits or [])
        elif attr == "conditions":
            entries.extend(view.conditions or [])
        elif attr == "obligations":
            entries.extend(view.obligations or [])
    if attr == "obligations":
        entries.extend(kg.regulatory_obligations or [])
    return dedupe_fact_list(entries)


def _render_global_conditions(kg: KnowledgeGraph) -> List[str]:
    entries = _collect_global_entries(kg, "conditions")
    if not entries:
        return []
    return _render_fact_lines(
        entries, section="condition", strict=False, enriched=True, show_sources=False,
    )


def _render_global_limits(kg: KnowledgeGraph) -> List[str]:
    entries = _collect_global_entries(kg, "limits")
    if not entries:
        return []
    return _render_fact_lines(
        entries, section="restriction", strict=False, enriched=False, show_sources=False,
    )


def _render_global_obligations(kg: KnowledgeGraph) -> List[str]:
    entries = _collect_global_entries(kg, "obligations")
    if not entries:
        return []
    return _render_fact_lines(
        entries, section="obligation", strict=False, enriched=True, show_sources=False,
    )


def _render_legal_conflicts(conflicts) -> List[str]:
    lines: List[str] = []
    for i, conflict in enumerate(conflicts, start=1):
        if conflict.text_a and conflict.text_b:
            lines.append(f"**Conflit {i}** — {conflict.conflict_nature.replace('_', ' ')}")
            lines.append(f"• Texte A : {conflict.text_a}")
            if conflict.sources_a:
                lines.append(f"  Sources : {' ; '.join(conflict.sources_a[:2])}")
            lines.append(f"• Texte B : {conflict.text_b}")
            if conflict.sources_b:
                lines.append(f"  Sources : {' ; '.join(conflict.sources_b[:2])}")
        else:
            lines.append(f"• {conflict.text_a or conflict.conflict_nature}")
        lines.append("")
    return lines


def _render_domain_view(view: DomainKnowledge) -> List[str]:
    lines = [f"**{view.title}**", ""]

    shared_conditions = _collect_shared_conditions(
        list(view.advantages) + list(view.conditions)
    )
    shared_exceptions = _collect_shared_exceptions(view.advantages, view.restrictions)
    mutualize = bool(shared_conditions or shared_exceptions)

    advantage_lines_by_kind = _render_advantages_grouped(
        view.advantages,
        show_conditions=not mutualize,
        show_exceptions=not mutualize,
    )
    if advantage_lines_by_kind:
        lines.extend(advantage_lines_by_kind)

    obligation_lines = _render_fact_lines(
        view.obligations, section="obligation", strict=False, enriched=True,
    )
    if obligation_lines:
        if advantage_lines_by_kind:
            lines.append("")
        lines.append("Obligations")
        lines.extend(obligation_lines)

    if shared_conditions:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("Conditions générales")
        lines.extend(f"• {c}" for c in shared_conditions)
    else:
        condition_lines = _render_fact_lines(
            view.conditions, section="condition", strict=False, enriched=True,
        )
        if condition_lines:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("Conditions")
            lines.extend(condition_lines)

    if shared_exceptions:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("Exceptions")
        lines.extend(f"• {e}" for e in shared_exceptions)
        # Ne pas redoubler dans Restrictions si déjà mutualisé
        remaining_restrictions = [
            r for r in view.restrictions
            if not re.search(r"v[ée]hicule|mat[ée]riel|exclu", f"{r.label} {r.description}", re.I)
        ]
    else:
        remaining_restrictions = list(view.restrictions)

    beneficiary_lines = _render_fact_lines(
        view.beneficiaries, section="advantage", strict=False, enriched=True,
    )
    if beneficiary_lines:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("Bénéficiaires")
        lines.extend(beneficiary_lines)

    loss_lines = _render_fact_lines(view.loss_of_benefits, section="loss", strict=False, enriched=True)
    if loss_lines:
        lines.append("")
        lines.append("Perte des avantages")
        lines.extend(loss_lines)

    restriction_lines = _render_fact_lines(
        remaining_restrictions, section="restriction", strict=False, enriched=True,
    )
    if restriction_lines:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("Restrictions")
        lines.extend(restriction_lines)

    sanction_lines = _render_fact_lines(view.sanctions, section="sanction", strict=False, enriched=True)
    if sanction_lines:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("Sanctions")
        lines.extend(sanction_lines)

    if len(lines) <= 2:
        lines.append(
            "• Les dispositions propres à ce corpus sont renvoyées aux avantages communs "
            "ou aux interactions entre les textes, lorsque les extraits ne comportent pas "
            "d'autre fait distinct."
        )

    return lines


_ADVANTAGE_KIND_TITLES = (
    ("fiscal", "Avantages fiscaux"),
    ("customs", "Avantages douaniers"),
    ("financial", "Avantages financiers"),
    ("exchange", "Facultés de change"),
    ("other", "Avantages"),
)


def _render_advantages_grouped(
    entries: List[LegalFactEntry],
    *,
    show_conditions: bool = True,
    show_exceptions: bool = True,
) -> List[str]:
    """Regroupe les avantages : fiscaux / douaniers / financiers."""
    from investment_engine.agents.legal_fact_parser import classify_advantage_kind

    if not entries:
        return []

    # Dernier filet de déduplication sémantique avant affichage
    from investment_engine.agents.fact_fusion import dedupe_fact_list

    entries = dedupe_fact_list(entries)

    buckets: dict = {k: [] for k, _ in _ADVANTAGE_KIND_TITLES}
    for entry in entries:
        if not entry or entry.fact_type == "other":
            continue
        kind = classify_advantage_kind(entry)
        buckets.setdefault(kind, []).append(entry)

    lines: List[str] = []
    for kind, title in _ADVANTAGE_KIND_TITLES:
        group = buckets.get(kind) or []
        if not group:
            continue
        fact_lines = _render_fact_lines(
            group,
            section="advantage",
            strict=False,
            enriched=True,
            show_conditions=show_conditions,
            show_exceptions=show_exceptions,
        )
        if not fact_lines:
            continue
        if lines:
            lines.append("")
        lines.append(title)
        lines.extend(fact_lines)
    return lines


def _render_single_domain(kg: KnowledgeGraph) -> str:
    parts: List[str] = ["### Réponse", ""]

    if kg.executive_summary:
        parts.extend(["**En résumé**", ""])
        parts.extend(kg.executive_summary)
        parts.append("")

    if kg.merged_advantages:
        parts.extend(["**Avantages communs**", ""])
        parts.extend(
            _render_fact_lines(kg.merged_advantages, section="advantage", strict=False, enriched=True)
        )
        parts.append("")

    if kg.domain_views:
        parts.extend(_render_domain_view(kg.domain_views[0]))
    else:
        bullets: List[str] = []
        for attr in ("advantages", "tax_benefits", "financial_aids", "conditions", "procedures"):
            bullets.extend(getattr(kg.facts, attr, None) or [])
        if not bullets:
            return (
                "### Réponse\n\n"
                "Les textes retrouvés ne contiennent pas d'information exploitable sur ce point."
            )
        parts.extend(f"• {b}" for b in bullets[:8])

    if kg.conclusion:
        parts.append("")
        parts.extend(["**Conclusion**", ""])
        parts.extend(kg.conclusion)

    body = "\n".join(parts).strip()
    if kg.sources:
        # Résolution stricte : ne conserver que les sources prouvées par le body.
        from investment_engine.response_preparation import _resolve_used_sources
        from investment_engine.compact_report import LegalFacts as _LF
        _facts = getattr(kg, "facts", None) or _LF()
        _articles = list(getattr(kg, "articles", None) or [])
        _resolved = _resolve_used_sources(body, _facts, _articles)
        if _resolved:
            body = append_sources_to_answer(body, _resolved)
    return body


def render_merged_result(merged: MergedResult) -> str:
    """Pipeline complet Fusion → Harmonizer → Renderer."""
    kg = harmonize_knowledge(merged, merged.question)
    return render_knowledge_graph(kg)
