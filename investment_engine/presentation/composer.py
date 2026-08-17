"""PresentationComposer — LegalReport / LegalTheme → PresentationModel.

Consomme uniquement les données métier déjà produites.
Ne recalcule ni conditions, ni obligations, ni applicabilité.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, List, Optional, Sequence, Set

from investment_engine.presentation.format_selector import (
    procedure_items_look_sequential,
    select_display_type,
)
from investment_engine.presentation.model import (
    PresentationItem,
    PresentationModel,
    PresentationSection,
)

_STATUS_BADGE = {
    "APPLICABLE": "Applicable",
    "APPLICABLE_SOUS_RESERVE": "Sous réserve",
    "CONDITIONNEL": "Sous conditions",
    "NON_APPLICABLE": "Non applicable",
    "OBLIGATION": "Obligation",
    "PROCEDURE": "Procédure",
}

_NON_ADV_SECTIONS = frozenset({"obligations", "procedures", "conditions", "risks"})
_NON_ADV_STATUS = frozenset({"OBLIGATION", "PROCEDURE"})


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().casefold())


def _dedupe_strings(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for raw in items or []:
        text = (raw or "").strip()
        if not text:
            continue
        key = _norm_key(text)
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _item_from_legal_item(it: Any) -> PresentationItem:
    status = (getattr(it, "applicability", "") or "").upper()
    badges: List[str] = []
    if status in _STATUS_BADGE:
        badges.append(_STATUS_BADGE[status])

    detail_lines: List[str] = []
    for ben in list(getattr(it, "beneficiaries", None) or [])[:3]:
        if ben:
            detail_lines.append(f"Bénéficiaires : {ben}")
    for cond in list(getattr(it, "conditions", None) or [])[:4]:
        if cond:
            detail_lines.append(f"Conditions : {cond}")
    for exc in list(getattr(it, "exceptions", None) or [])[:3]:
        if exc:
            detail_lines.append(f"Exceptions : {exc}")
    for un in list(getattr(it, "unsatisfied", None) or [])[:2]:
        if un:
            detail_lines.append(str(un))
    if getattr(it, "reason", None):
        detail_lines.append(str(it.reason))

    refs = _dedupe_strings(
        list(getattr(it, "articles", None) or [])
        or list(getattr(it, "sources", None) or [])
        or list(getattr(it, "legal_basis", None) or [])
    )
    desc = (getattr(it, "description", None) or "").strip()
    title = (getattr(it, "title", None) or "").strip()
    if desc and desc.casefold() == title.casefold():
        desc = ""

    return PresentationItem(
        title=title or desc or "Disposition",
        subtitle="",
        description=desc,
        badges=badges,
        references=refs[:6],
        detail_lines=_dedupe_strings(detail_lines),
    )


def _item_from_report_advantage(adv: Any, *, show_unsatisfied: bool = False) -> Optional[PresentationItem]:
    label = (getattr(adv, "label", None) or "").strip()
    desc = (getattr(adv, "description", None) or "").strip()
    if not label and not desc:
        return None
    # Ne pas inventer de substance : si titre seul sans faits, ignorer (filtre affichage)
    has_sub = bool(
        (desc and desc.casefold() != label.casefold())
        or getattr(adv, "beneficiaries", None)
        or getattr(adv, "conditions", None)
        or getattr(adv, "exceptions", None)
        or getattr(adv, "sources", None)
        or getattr(adv, "frequency", None)
    )
    if hasattr(adv, "has_substantive_fact"):
        try:
            has_sub = bool(adv.has_substantive_fact) or has_sub
        except Exception:
            pass
    if not has_sub and not (getattr(adv, "reason", None) or getattr(adv, "unsatisfied", None)):
        return None

    status = (getattr(adv, "status", "") or "").upper()
    badges = [_STATUS_BADGE[status]] if status in _STATUS_BADGE else []
    detail_lines: List[str] = []
    for ben in list(getattr(adv, "beneficiaries", None) or [])[:3]:
        detail_lines.append(f"Bénéficiaires : {ben}")
    for cond in list(getattr(adv, "conditions", None) or [])[:3]:
        if cond and not str(cond).casefold().startswith("le bénéfice"):
            detail_lines.append(f"Conditions : {cond}")
    freq = (getattr(adv, "frequency", None) or "").strip()
    if freq:
        detail_lines.append(f"Fréquence : {freq}")
    duration = (getattr(adv, "duration", None) or "").strip()
    if duration:
        detail_lines.append(f"Durée : {duration}")
    for exc in list(getattr(adv, "exceptions", None) or [])[:2]:
        detail_lines.append(f"Exceptions : {exc}")
    if getattr(adv, "reason", None):
        detail_lines.append(str(adv.reason))
    if show_unsatisfied:
        for uc in list(getattr(adv, "unsatisfied", None) or [])[:2]:
            detail_lines.append(str(uc))

    refs = _dedupe_strings(getattr(adv, "sources", None) or [])
    head_desc = desc if desc and desc.casefold() != label.casefold() else ""
    return PresentationItem(
        title=head_desc or label,
        subtitle=label if head_desc and label and head_desc.casefold() != label.casefold() else "",
        description="",
        badges=badges,
        references=refs[:5],
        detail_lines=_dedupe_strings(detail_lines),
    )


def _themes_from_report(report: Any) -> List[Any]:
    themes = list(getattr(report, "themes", None) or [])
    return [t for t in themes if getattr(t, "has_content", False)]


def _collect_procedure_labels(themes: Sequence[Any]) -> List[str]:
    labels: List[str] = []
    for theme in themes:
        for sec in getattr(theme, "sections", None) or []:
            key = (getattr(sec, "key", "") or "").lower()
            for it in getattr(sec, "items", None) or []:
                status = (getattr(it, "applicability", "") or "").upper()
                if key == "procedures" or status == "PROCEDURE":
                    title = (getattr(it, "title", "") or "").strip()
                    if title:
                        labels.append(title)
    return labels


def _compose_from_themes(
    report: Any,
    *,
    question: str,
    display_type: str,
) -> PresentationModel:
    themes = _themes_from_report(report)
    blocks: List[PresentationSection] = []
    all_refs: List[str] = []
    seen_item_keys: Set[str] = set()
    seen_detail_keys: Set[str] = set()

    # Synthèse : executive_summary métier ou concat summaries thèmes (présentation)
    exec_sum = list(getattr(report, "executive_summary", None) or [])
    theme_summaries = [t.summary for t in themes if (getattr(t, "summary", None) or "").strip()]
    summary_text = "\n".join(exec_sum).strip()
    if not summary_text and theme_summaries:
        # Un seul paragraphe si un thème, sinon listes courtes
        if len(theme_summaries) == 1:
            summary_text = theme_summaries[0]
        else:
            summary_text = ""

    for theme in themes:
        priority = int(getattr(theme, "priority", 50) or 50)
        theme_title = (getattr(theme, "title", None) or getattr(theme, "key", "") or "Dispositions").strip()
        theme_summary = (getattr(theme, "summary", None) or "").strip()
        if summary_text and theme_summary and _norm_key(theme_summary) == _norm_key(summary_text):
            # Éviter répétition synthèse globale / résumé thème
            section_summary = ""
        else:
            section_summary = theme_summary

        card_items: List[PresentationItem] = []
        checklist_items: List[PresentationItem] = []
        step_labels: List[str] = []
        risk_items: List[PresentationItem] = []

        for sec in getattr(theme, "sections", None) or []:
            sec_key = (getattr(sec, "key", "") or "").lower()
            for it in getattr(sec, "items", None) or []:
                status = (getattr(it, "applicability", "") or "").upper()
                title = (getattr(it, "title", "") or "").strip()
                ikey = _norm_key(f"{getattr(theme, 'key', '')}:{title}")
                if ikey in seen_item_keys:
                    continue

                if sec_key == "procedures" or status == "PROCEDURE":
                    if title:
                        step_labels.append(title)
                        seen_item_keys.add(ikey)
                    continue
                if sec_key == "obligations" or status == "OBLIGATION":
                    checklist_items.append(
                        PresentationItem(title=title or "Obligation", badges=["Obligation"])
                    )
                    seen_item_keys.add(ikey)
                    continue
                if sec_key == "risks":
                    risk_items.append(PresentationItem(title=title, badges=["Risque"]))
                    seen_item_keys.add(ikey)
                    continue

                pitem = _item_from_legal_item(it)
                # Dédup visuelle des detail_lines déjà vues globalement
                filtered_details = []
                for line in pitem.detail_lines:
                    dk = _norm_key(line)
                    if dk in seen_detail_keys:
                        continue
                    # Ne pas répéter une condition déjà dans remaining si identique courte
                    seen_detail_keys.add(dk)
                    filtered_details.append(line)
                pitem.detail_lines = filtered_details
                card_items.append(pitem)
                seen_item_keys.add(ikey)
                all_refs.extend(pitem.references)

        for src in getattr(theme, "articles", None) or []:
            all_refs.append(src)

        children: List[PresentationSection] = []
        if card_items:
            style = "card"
            if display_type == "checklist" and not step_labels:
                style = "checklist"
            children.append(
                PresentationSection(
                    title="",
                    items=card_items,
                    display_style=style,
                    priority=priority,
                )
            )
        if checklist_items:
            children.append(
                PresentationSection(
                    title="Obligations",
                    items=checklist_items,
                    display_style="checklist",
                    priority=priority,
                )
            )
        if step_labels:
            seq = procedure_items_look_sequential(step_labels) or display_type == "pipeline"
            children.append(
                PresentationSection(
                    title="Démarches",
                    items=[PresentationItem(title=lab) for lab in step_labels],
                    display_style="pipeline" if seq else "steps",
                    priority=priority,
                )
            )
        if risk_items:
            children.append(
                PresentationSection(
                    title="Points d'attention",
                    items=risk_items,
                    display_style="callout",
                    priority=priority,
                )
            )

        if not children and not section_summary and not (getattr(theme, "articles", None) or []):
            continue

        # Titre section : conserver le signal « Avantages » pour la hiérarchie visuelle
        # tout en exposant le thème métier (LegalTheme.title).
        block_title = theme_title
        if card_items:
            block_title = f"Avantages — {theme_title}"

        blocks.append(
            PresentationSection(
                title=block_title,
                summary=section_summary,
                items=[],
                display_style="card",
                priority=priority,
                children=children,
            )
        )

    # Conditions globales (liste plate) — dédup vs détails déjà affichés
    remaining = []
    for cond in getattr(report, "remaining_conditions", None) or []:
        if _norm_key(f"Conditions : {cond}") in seen_detail_keys:
            continue
        if _norm_key(cond) in seen_detail_keys:
            continue
        remaining.append(cond)
    if remaining:
        blocks.append(
            PresentationSection(
                title="Conditions",
                items=[PresentationItem(title=c) for c in _dedupe_strings(remaining)],
                display_style="checklist",
                priority=20,
            )
        )

    # Risques rapport
    risks = list(getattr(report, "risks", None) or [])
    if risks:
        blocks.append(
            PresentationSection(
                title="Risques",
                items=[PresentationItem(title=r) for r in _dedupe_strings(risks)],
                display_style="callout",
                priority=15,
            )
        )

    # Obligations admin
    admin = list(getattr(report, "administrative_obligations", None) or [])
    if admin:
        blocks.append(
            PresentationSection(
                title="Obligations administratives",
                items=[PresentationItem(title=o) for o in _dedupe_strings(admin)],
                display_style="checklist",
                priority=18,
            )
        )

    # Conclusion → footer
    conclusion = list(getattr(report, "conclusion", None) or [])
    footer = "\n".join(conclusion).strip()

    # Contexte
    context_items: List[PresentationItem] = []
    for line in list(getattr(report, "legal_case_summary", None) or [])[:6]:
        context_items.append(PresentationItem(title=str(line)))
    if context_items:
        blocks.append(
            PresentationSection(
                title="Contexte",
                items=context_items,
                display_style="context",
                priority=5,
            )
        )

    refs = _dedupe_strings(
        all_refs
        + list(getattr(report, "legal_basis", None) or [])
    )
    # Prefer grouped basis as notes if present
    notes: List[str] = []
    grouped = list(getattr(report, "legal_basis_grouped", None) or [])
    if grouped:
        notes = _dedupe_strings(grouped)

    return PresentationModel(
        title="Réponse",
        subtitle="",
        introduction="",
        display_type=display_type,
        ordered_blocks=blocks,
        summary=summary_text,
        references=refs[:12] if not notes else [],
        notes=notes,
        footer=footer,
        metadata={"source": "themes", "theme_count": len(themes)},
    )


def _compose_from_flat(report: Any, *, display_type: str) -> PresentationModel:
    """Fallback compat : listes plates LegalReport → blocs statut."""
    blocks: List[PresentationSection] = []
    all_refs: List[str] = []

    def _bucket(title: str, advantages: Sequence[Any], *, show_unsatisfied: bool = False) -> None:
        items: List[PresentationItem] = []
        for adv in advantages or []:
            pitem = _item_from_report_advantage(adv, show_unsatisfied=show_unsatisfied)
            if pitem:
                items.append(pitem)
                all_refs.extend(pitem.references)
        if items:
            blocks.append(
                PresentationSection(
                    title=title,
                    items=items,
                    display_style="card",
                    priority=50,
                )
            )

    _bucket("Avantages applicables", getattr(report, "applicable_advantages", None) or [])
    _bucket(
        "Avantages applicables sous réserve",
        getattr(report, "reserved_advantages", None) or [],
    )
    _bucket(
        "Avantages soumis à conditions",
        getattr(report, "conditional_advantages", None) or [],
        show_unsatisfied=True,
    )
    _bucket(
        "Avantages non applicables",
        getattr(report, "non_applicable_advantages", None) or [],
        show_unsatisfied=True,
    )

    remaining = list(getattr(report, "remaining_conditions", None) or [])
    if remaining:
        blocks.append(
            PresentationSection(
                title="Conditions",
                items=[PresentationItem(title=c) for c in _dedupe_strings(remaining)],
                display_style="list",
                priority=30,
            )
        )

    limitations = list(getattr(report, "limitations", None) or [])
    if limitations:
        blocks.append(
            PresentationSection(
                title="Exceptions et limites",
                items=[PresentationItem(title=x) for x in _dedupe_strings(limitations)],
                display_style="list",
                priority=25,
            )
        )

    grouped = list(getattr(report, "legal_basis_grouped", None) or [])
    basis = list(getattr(report, "legal_basis", None) or [])
    notes = _dedupe_strings(grouped) if grouped else []
    if not notes and basis:
        blocks.append(
            PresentationSection(
                title="Articles juridiques",
                items=[PresentationItem(title=s) for s in _dedupe_strings(basis)[:8]],
                display_style="references",
                priority=20,
            )
        )

    if getattr(report, "code_changes", None) and not getattr(report, "administrative_obligations", None):
        blocks.append(
            PresentationSection(
                title="Obligations du Code des changes",
                items=[
                    PresentationItem(title=str(x))
                    for x in getattr(report, "code_changes", None) or []
                ],
                display_style="list",
                priority=18,
            )
        )

    admin = list(getattr(report, "administrative_obligations", None) or [])
    if admin:
        blocks.append(
            PresentationSection(
                title="Obligations administratives",
                items=[PresentationItem(title=o) for o in _dedupe_strings(admin)],
                display_style="checklist",
                priority=18,
            )
        )

    exclusions = list(getattr(report, "exclusions", None) or [])
    if exclusions:
        blocks.append(
            PresentationSection(
                title="Éléments écartés",
                items=[PresentationItem(title=e) for e in _dedupe_strings(exclusions)],
                display_style="list",
                priority=12,
            )
        )

    risks = list(getattr(report, "risks", None) or [])
    if risks:
        blocks.append(
            PresentationSection(
                title="Risques",
                items=[PresentationItem(title=r) for r in _dedupe_strings(risks)],
                display_style="callout",
                priority=15,
            )
        )

    context_items = [
        PresentationItem(title=str(c))
        for c in list(getattr(report, "legal_case_summary", None) or [])[:6]
    ]
    context_items += [
        PresentationItem(title=str(c))
        for c in list(getattr(report, "legal_reasoning", None) or [])[:4]
    ]
    if context_items:
        blocks.append(
            PresentationSection(
                title="Contexte",
                items=context_items,
                display_style="context",
                priority=5,
            )
        )

    summary = "\n".join(getattr(report, "executive_summary", None) or []).strip()
    footer = "\n".join(getattr(report, "conclusion", None) or []).strip()

    return PresentationModel(
        title="Réponse",
        display_type=display_type,
        ordered_blocks=blocks,
        summary=summary,
        references=_dedupe_strings(all_refs + basis)[:12] if not notes else [],
        notes=notes,
        footer=footer,
        metadata={"source": "flat_lists"},
    )


def compose_presentation(
    report: Any,
    *,
    question: str = "",
    response_format: Optional[str] = None,
    unified_intent: Optional[str] = None,
    force_comparison: bool = False,
) -> Optional[PresentationModel]:
    """Construit un PresentationModel depuis LegalReport (themes prioritaires)."""
    if report is None:
        return None

    themes = _themes_from_report(report)
    proc_labels = _collect_procedure_labels(themes)
    sequential = procedure_items_look_sequential(proc_labels)
    display_type = select_display_type(
        question,
        theme_count=len(themes),
        has_procedure_items=bool(proc_labels) and bool(
            re.search(
                r"comment|procedure|demarche|etapes?",
                question or "",
                re.I,
            )
        ),
        sequential_procedure=sequential,
        response_format=response_format,
        unified_intent=unified_intent,
        force_comparison=force_comparison,
    )

    if themes:
        model = _compose_from_themes(report, question=question, display_type=display_type)
    else:
        model = _compose_from_flat(report, display_type=display_type)

    if not model.has_content:
        return None
    return model


def compose_from_knowledge(kg: Any) -> Optional[PresentationModel]:
    """Point d'entrée depuis KnowledgeGraph (consomme legal_report + champs affichables)."""
    lr = getattr(kg, "legal_reasoning", None)
    report = getattr(lr, "legal_report", None) if lr else None
    if report is None:
        return None
    question = getattr(kg, "question", "") or ""
    model = compose_presentation(report, question=question)
    if model is None:
        return None

    # Enrichissements d'affichage depuis le raisonnement déjà calculé (pas de recalcul)
    context_extra: List[PresentationItem] = []
    profile = list(getattr(kg, "person_profile", None) or [])
    if profile:
        context_extra.append(
            PresentationItem(title="Profil : " + " ; ".join(str(p) for p in profile[:4]))
        )

    opinion = getattr(lr, "legal_opinion", None) if lr else None
    avis = (getattr(opinion, "avis", None) or "").strip() if opinion else ""
    if avis:
        context_extra.append(PresentationItem(title=avis))

    if context_extra:
        # Fusionner dans un bloc Contexte existant ou en créer un
        existing = next(
            (b for b in model.ordered_blocks if (b.title or "").strip().casefold() == "contexte"),
            None,
        )
        if existing is not None:
            # Profil / avis avant les puces dossier
            existing.items = context_extra + list(existing.items or [])
        else:
            model.ordered_blocks.append(
                PresentationSection(
                    title="Contexte",
                    items=context_extra,
                    display_style="context",
                    priority=5,
                )
            )

    unanswered = list(getattr(kg, "unanswered", None) or [])
    if unanswered:
        model.ordered_blocks.append(
            PresentationSection(
                title="Informations non retrouvées",
                items=[PresentationItem(title=str(u)) for u in unanswered],
                display_style="list",
                priority=8,
            )
        )

    conflicts = list(getattr(lr, "conflicts", None) or []) if lr else []
    if not conflicts:
        conflicts = list(getattr(kg, "legal_conflicts", None) or [])
    if conflicts:
        items = []
        for c in conflicts:
            label = getattr(c, "description", None) or getattr(c, "summary", None) or str(c)
            items.append(PresentationItem(title=str(label)))
        model.ordered_blocks.append(
            PresentationSection(
                title="Conflits juridiques",
                items=items,
                display_style="callout",
                priority=12,
            )
        )

    return model


__all__ = [
    "compose_from_knowledge",
    "compose_presentation",
]
