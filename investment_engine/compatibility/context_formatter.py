"""Formatage du rapport pour enrichissement du contexte LLM."""

from __future__ import annotations

from typing import Optional

from investment_engine.models import CompatibilityReport


def format_compatibility_block(report: CompatibilityReport) -> str:
    """Produit le bloc texte injecté avant la question dans le prompt juridique."""
    zone_features = report.governorate_attributes
    active_geo = [
        key for key, val in zone_features.items()
        if isinstance(val, bool) and val and key in {
            "coastal", "desert", "oasis", "forest", "mountain",
            "mountainous", "development_region",
        }
    ]

    lines = [
        "=== CONTEXTE COMPATIBILITE INVESTISSEMENT ===",
        f"Type de projet : {report.project_label} ({report.project_type})",
        f"Gouvernorat : {report.governorate}",
        f"Zone homogène : {report.zone} ({report.zone_label})",
        f"Score de compatibilité : {report.score}/100 — {report.compatibility}",
        "",
        "Caractéristiques géographiques actives :",
    ]

    if active_geo:
        for feat in active_geo:
            lines.append(f"- {feat}")
    else:
        lines.append("- (aucune caractéristique dominante identifiée)")

    if report.matched_features:
        lines.append("")
        lines.append("Critères favorables satisfaits :")
        for feat in report.matched_features:
            lines.append(f"- {feat}")

    if report.missing_features:
        lines.append("")
        lines.append("Critères obligatoires non satisfaits :")
        for feat in report.missing_features:
            lines.append(f"- {feat}")

    if report.negative_features:
        lines.append("")
        lines.append("Critères défavorables présents :")
        for feat in report.negative_features:
            lines.append(f"- {feat}")

    if report.explanations:
        lines.append("")
        lines.append("Justification du score (règles explicables) :")
        for explanation in report.explanations[:8]:
            lines.append(f"- {explanation}")

    lines.append("")
    lines.append(
        "INSTRUCTION : Utilise ce contexte géographique pour interpréter les textes "
        "juridiques (loi d'investissement, décrets, code des changes, lois de finances) "
        "applicables à ce projet et à cette localisation. Ne contredis pas le score "
        "sans justification tirée des documents."
    )
    lines.append("")

    return "\n".join(lines)


def inject_compatibility_into_prompt(prompt: str, block: str) -> str:
    """Insère le bloc compatibilité avant la section QUESTION du prompt juridique."""
    marker = "=== QUESTION ==="
    if marker in prompt:
        return prompt.replace(marker, f"{block}{marker}", 1)
    return f"{prompt}\n\n{block}"
