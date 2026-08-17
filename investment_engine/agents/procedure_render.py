"""Rendu déterministe d'un ProcedureFlow déjà construit.

Ce module ne déduit aucune étape et ne modifie aucune donnée juridique.
"""

from __future__ import annotations

from typing import Any, Optional


def get_procedure_flow(knowledge: Any) -> Optional[Any]:
    """Retourne le ProcedureFlow attaché au graphe, sans le reconstruire."""
    direct = getattr(knowledge, "procedure_flow", None)
    if direct is not None:
        return direct

    reasoning = getattr(knowledge, "legal_reasoning", None)
    if reasoning is None:
        return None

    flow = getattr(reasoning, "procedure_flow", None)
    if flow is not None:
        return flow

    report = getattr(reasoning, "legal_report", None)
    return getattr(report, "procedure_flow", None) if report is not None else None


NO_EXPLICIT_STEPS_MESSAGE = (
    "Aucune démarche administrative explicite n'est décrite dans les textes consultés."
)


def has_procedure_steps(knowledge: Any) -> bool:
    """True si un ProcedureFlow existant a des étapes OU des conditions.

    Les conditions seules suffisent : le rendu procédural les présente alors
    sous « Conditions à respecter », sans fabriquer de fausses démarches.
    """
    flow = get_procedure_flow(knowledge)
    if flow is None:
        return False
    return bool(getattr(flow, "steps", None) or getattr(flow, "conditions", None))


def _render_steps(flow: Any) -> list:
    parts: list = ["**Démarches**", ""]
    steps = sorted(
        list(getattr(flow, "steps", None) or []),
        key=lambda step: int(getattr(step, "order", 0) or 0),
    )
    for index, step in enumerate(steps, start=1):
        order = int(getattr(step, "order", 0) or index)
        title = str(getattr(step, "title", "") or f"Étape {order}").strip()
        parts.extend([f"{order}. **{title}**", ""])

        description = str(getattr(step, "description", "") or "").strip()
        if description:
            parts.extend([description, ""])

        authority = str(getattr(step, "authority", "") or "").strip()
        if authority:
            parts.append(f"- Autorité compétente : {authority}")

        if bool(getattr(step, "mandatory", True)):
            parts.append("- Caractère : obligatoire")

        conditions = [
            str(item).strip()
            for item in (getattr(step, "conditions", None) or [])
            if str(item).strip()
        ]
        if conditions:
            parts.append("- Conditions : " + " ; ".join(conditions))

        legal_basis = [
            str(item).strip()
            for item in (getattr(step, "legal_basis", None) or [])
            if str(item).strip()
        ]
        if legal_basis:
            parts.append("- Base juridique : " + " ; ".join(legal_basis))

        notes = str(getattr(step, "notes", "") or "").strip()
        if notes:
            parts.append(f"- Notes : {notes}")
        parts.append("")
    return parts


def _render_conditions(flow: Any) -> list:
    conditions = list(getattr(flow, "conditions", None) or [])
    if not conditions:
        return []
    parts: list = ["**Conditions à respecter**", ""]
    for cond in conditions:
        text = str(getattr(cond, "text", "") or "").strip()
        if not text:
            continue
        basis = [
            str(item).strip()
            for item in (getattr(cond, "legal_basis", None) or [])
            if str(item).strip()
        ]
        if basis:
            parts.append(f"• {text} ({' ; '.join(basis)})")
        else:
            parts.append(f"• {text}")
    parts.append("")
    return parts


def procedure_steps_renderer(knowledge: Any) -> str:
    """Sérialise démarches et conditions déjà construites par ProcedureFlowBuilder."""
    flow = get_procedure_flow(knowledge)
    if flow is None or not (
        getattr(flow, "steps", None) or getattr(flow, "conditions", None)
    ):
        raise ValueError(
            "procedure_steps_renderer requiert un ProcedureFlow avec étapes ou conditions"
        )

    parts = ["### Réponse", "", f"**{getattr(flow, 'title', 'Démarches')}**", ""]

    summary = str(getattr(flow, "summary", "") or "").strip()
    if summary:
        parts.extend([summary, ""])

    if getattr(flow, "steps", None):
        parts.extend(_render_steps(flow))
    else:
        parts.extend([NO_EXPLICIT_STEPS_MESSAGE, ""])

    parts.extend(_render_conditions(flow))

    global_basis = [
        str(item).strip()
        for item in (getattr(flow, "legal_basis", None) or [])
        if str(item).strip()
    ]
    if global_basis:
        parts.extend(["**Textes applicables**", ""])
        parts.extend(f"- {source}" for source in global_basis)
        parts.append("")

    if getattr(flow, "steps", None) and bool(getattr(flow, "incomplete", False)):
        parts.extend(
            [
                "_La chronologie est limitée aux étapes explicitement établies "
                "par les textes consultés._",
                "",
            ]
        )

    return "\n".join(parts).rstrip()


__all__ = [
    "NO_EXPLICIT_STEPS_MESSAGE",
    "get_procedure_flow",
    "has_procedure_steps",
    "procedure_steps_renderer",
]
