"""MarkdownRenderer — display(PresentationModel) uniquement (passif)."""

from __future__ import annotations

from typing import List

from investment_engine.presentation.model import (
    PresentationItem,
    PresentationModel,
    PresentationSection,
)


def _render_item_card(item: PresentationItem) -> List[str]:
    lines: List[str] = []
    title = (item.title or "").strip().rstrip(".")
    if not title:
        return []
    badge_txt = ""
    if item.badges:
        badge_txt = f" _{', '.join(item.badges)}_"
    lines.append(f"• {title}{badge_txt}")
    if item.subtitle and item.subtitle.casefold() != title.casefold():
        lines.append(f"  _{item.subtitle}_")
    if item.description:
        desc = item.description.strip().rstrip(".")
        if desc and desc.casefold() != title.casefold():
            lines.append(f"  {desc}.")
    for detail in item.detail_lines:
        d = str(detail).strip().rstrip(".")
        if d:
            lines.append(f"  {d}.")
    if item.references:
        lines.append(f"  Fondements : {' ; '.join(item.references)}.")
    lines.append("")
    return lines


def _render_item_simple(item: PresentationItem, *, bullet: str = "•") -> List[str]:
    title = (item.title or "").strip()
    if not title:
        return []
    line = f"{bullet} {title}"
    if item.badges:
        line += f" ({', '.join(item.badges)})"
    return [line]


def _render_section(section: PresentationSection) -> List[str]:
    parts: List[str] = []
    title = (section.title or "").strip()
    style = (section.display_style or "card").lower()

    if title:
        parts.extend([f"**{title}**", ""])

    summary = (section.summary or "").strip()
    if summary:
        parts.append(summary)
        parts.append("")

    if style == "table" and section.table_headers and section.table_rows:
        headers = section.table_headers
        parts.append("| " + " | ".join(headers) + " |")
        parts.append("| " + " | ".join("---" for _ in headers) + " |")
        for row in section.table_rows:
            cells = list(row) + [""] * max(0, len(headers) - len(row))
            parts.append("| " + " | ".join(str(c) for c in cells[: len(headers)]) + " |")
        parts.append("")
        return parts

    if style == "pipeline" and section.items:
        # Pipeline visuel : Étape 1 → Étape 2 → …
        chain = " → ".join(
            (it.title or "").strip() for it in section.items if (it.title or "").strip()
        )
        if chain:
            parts.append(chain)
            parts.append("")
        for i, it in enumerate(section.items, start=1):
            t = (it.title or "").strip()
            if t:
                parts.append(f"**Étape {i}.** {t}")
                if it.description:
                    parts.append(f"  {it.description.strip()}")
                parts.append("")
        return parts

    if style == "steps" and section.items:
        for i, it in enumerate(section.items, start=1):
            t = (it.title or "").strip()
            if t:
                parts.append(f"{i}. {t}")
                for d in it.detail_lines:
                    parts.append(f"   - {d}")
        parts.append("")
        return parts

    if style == "checklist" and section.items:
        for it in section.items:
            parts.extend(_render_item_simple(it, bullet="☐"))
        parts.append("")
        return parts

    if style == "callout" and section.items:
        for it in section.items:
            parts.extend(_render_item_simple(it, bullet="⚠"))
        parts.append("")
        return parts

    if style in ("list", "context", "references", "prose", "summary"):
        for it in section.items:
            parts.extend(_render_item_simple(it, bullet="•"))
        parts.append("")
        return parts

    # card (défaut) + children
    for it in section.items:
        parts.extend(_render_item_card(it))

    for child in section.children or []:
        parts.extend(_render_section(child))

    return parts


def display(model: PresentationModel) -> str:
    """Rend le PresentationModel en Markdown — aucune décision métier."""
    if model is None:
        return ""

    parts: List[str] = ["### " + ((model.title or "Réponse").strip() or "Réponse"), ""]

    if model.subtitle:
        parts.append(f"_{model.subtitle.strip()}_")
        parts.append("")

    intro = (model.introduction or "").strip()
    summary = (model.summary or "").strip()
    if intro:
        parts.extend(["**Synthèse**", "", intro, ""])
        if summary and summary.casefold() != intro.casefold():
            parts.append(summary)
            parts.append("")
    elif summary:
        parts.extend(["**Synthèse**", "", summary, ""])

    for block in model.ordered_blocks or []:
        parts.extend(_render_section(block))

    if model.notes:
        parts.extend(["**Articles juridiques**", ""])
        for note in model.notes:
            n = str(note).strip()
            if n:
                parts.append(n if n.startswith("•") else f"• {n}")
        parts.append("")

    if model.references:
        parts.extend(["**Références**", ""])
        for ref in model.references:
            r = str(ref).strip()
            if r:
                parts.append(f"• {r}")
        parts.append("")

    if model.footer:
        parts.extend(["**Conclusion**", "", model.footer.strip(), ""])

    # Nettoyage lignes vides excessives
    text = "\n".join(parts).strip()
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text


__all__ = ["display"]
