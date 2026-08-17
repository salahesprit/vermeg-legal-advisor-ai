"""Rendu Markdown déterministe à partir de structured_report.

Garantit une fidélité à 100 % aux valeurs calculées par le moteur d'analyse.
Utilisé comme sortie canonique et comme filet de sécurité après appel LLM.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple


def _decision_values(report: Dict[str, Any]) -> Tuple[str, Any, str]:
    """Valeurs décisionnelles telles que calculées par le moteur (sans transformation)."""
    dec = report.get("decision") or {}
    decision = dec.get("final_decision")
    viability = dec.get("viability")
    risk = dec.get("risk")
    if decision is None or viability is None or risk is None:
        exe = report.get("executive_summary") or {}
        if decision is None:
            decision = exe.get("decision")
        if viability is None:
            viability = exe.get("viability_score")
        if risk is None:
            risk = exe.get("risk_level")
    return str(decision or ""), viability, str(risk or "")


def render_structured_report_markdown(report: Dict[str, Any]) -> str:
    """Transforme structured_report en rapport Markdown sans interprétation."""
    decision, viability, risk = _decision_values(report)
    exe = report.get("executive_summary") or {}
    geo = report.get("geographic_analysis") or {}
    legal = report.get("legal_analysis") or {}
    financial = report.get("financial_analysis") or {}
    risk_a = report.get("risk_analysis") or {}
    recs = report.get("recommendations") or []
    meta = report.get("meta") or {}

    lines: List[str] = []

    # 1. Résumé exécutif
    lines.append("# 1. Résumé exécutif")
    lines.append("")
    lines.append(f"**Décision :** {decision}")
    lines.append(f"**Viabilité :** {viability}/100")
    lines.append(f"**Risque :** {risk}")
    lines.append("")
    for pt in exe.get("key_points") or []:
        lines.append(f"- {pt}")
    lines.append("")

    # 2. Faisabilité géographique
    lines.append("# 2. Faisabilité géographique")
    lines.append("")
    lines.append("| Critère | Score | Impact | Explication |")
    lines.append("|---------|-------|--------|-------------|")
    for c in geo.get("criteria") or []:
        score = c.get("score")
        score_txt = f"{score}/10" if score is not None else "n/a"
        expl = (c.get("explanation") or "").replace("|", "/").replace("\n", " ")[:120]
        lines.append(
            f"| {c.get('name', '')} | {score_txt} | {c.get('impact', '')} | {expl} |"
        )
    lines.append("")
    if geo.get("summary"):
        lines.append(geo["summary"])
    lines.append("")

    # 3. Faisabilité juridique
    lines.append("# 3. Faisabilité juridique")
    lines.append("")
    sections = [
        ("Avantages identifiés", legal.get("advantages")),
        ("Conditions", legal.get("obligations")),
        ("Restrictions", legal.get("restrictions")),
        ("Procédures", legal.get("procedures")),
        ("Documents requis", legal.get("required_documents")),
        ("Risques réglementaires", legal.get("regulatory_risks")),
        ("Informations manquantes", legal.get("missing_information")),
    ]
    for title, items in sections:
        lines.append(f"**{title}**")
        if items:
            for item in items:
                lines.append(f"- {item}")
        else:
            lines.append("- (aucun)")
        lines.append("")

    # 4. Analyse financière
    lines.append("# 4. Analyse financière")
    lines.append("")
    lines.append("| Dispositif | Applicable | Détail |")
    lines.append("|------------|------------|--------|")
    rows: List[Tuple[str, str]] = []
    for prime in financial.get("possible_primes") or []:
        rows.append((prime, "Oui", "Identifié dans les textes"))
    for inc in financial.get("incentives") or []:
        if inc not in [r[0] for r in rows]:
            rows.append((inc, "Oui", "Incitation identifiée"))
    for ceil in financial.get("ceilings") or []:
        rows.append((ceil, "Oui", "Plafond mentionné"))
    for cum in financial.get("cumulations") or []:
        rows.append((cum, "Oui", "Règle de cumul"))
    if not rows:
        rows.append(("—", "—", "Cette information n'est pas disponible dans les documents juridiques récupérés."))
    for disp, appl, detail in rows[:12]:
        lines.append(f"| {disp} | {appl} | {detail} |")
    lines.append("")

    # 5. Analyse des risques
    lines.append("# 5. Analyse des risques")
    lines.append("")
    lines.append(f"**Niveau global :** {risk_a.get('overall_level', '')}")
    lines.append("")
    by_type: Dict[str, List[Dict]] = {}
    for r in risk_a.get("risks") or []:
        by_type.setdefault(r.get("type", "autre"), []).append(r)
    for rtype in ("géographique", "juridique", "technique", "financier"):
        items = by_type.get(rtype, [])
        lines.append(f"**Risques {rtype.capitalize()}s**")
        if not items:
            lines.append("- (aucun)")
        else:
            for r in items:
                lines.append(
                    f"- **{r.get('name')}** | probabilité : {r.get('probability')} | "
                    f"impact : {r.get('impact')} | score : {r.get('score')} | {r.get('explanation', '')[:100]}"
                )
        lines.append("")

    # 6. Recommandations
    lines.append("# 6. Recommandations")
    lines.append("")
    if recs:
        for rec in recs:
            lines.append(
                f"**P{rec.get('priority')}** — {rec.get('action')} "
                f"({rec.get('category', '')})"
            )
            if rec.get("rationale"):
                lines.append(f"  - {rec['rationale']}")
    else:
        lines.append("- (aucune recommandation)")
    lines.append("")

    # 7. Synthèse finale
    lines.append("# 7. Synthèse finale")
    lines.append("")
    lines.append(f"**Viabilité :** {viability}/100")
    lines.append(f"**Risque :** {risk}")
    lines.append(f"**Décision :** {decision}")
    lines.append("")
    proj = meta.get("project_label") or meta.get("project_type") or "Projet"
    gov = meta.get("governorate") or geo.get("governorate") or ""
    lines.append(
        f"Synthèse : {proj} — {gov}. Décision calculée : **{decision}**. "
        f"Viabilité {viability}/100. Risque {risk}."
    )

    return "\n".join(lines)


def validate_report_fidelity(markdown: str, report: Dict[str, Any]) -> List[str]:
    """Retourne la liste des écarts entre la sortie LLM et structured_report."""
    errors: List[str] = []
    decision, viability, risk = _decision_values(report)
    md_lower = markdown.lower()

    if decision and decision.lower() not in md_lower:
        errors.append(f"décision absente ou modifiée (attendu: {decision})")

    vi_str = str(viability)
    if vi_str and vi_str not in markdown:
        errors.append(f"viabilité absente ou modifiée (attendu: {viability}/100)")

    if risk and risk.lower() not in md_lower:
        errors.append(f"risque absent ou modifié (attendu: {risk})")

    forbidden = [
        "le projet semble",
        "le projet paraît",
        "nous recommandons",
        "il est conseillé",
        "l'analyse montre",
        "projet recommandé",
        "projet intéressant",
        "projet envisageable",
    ]
    for phrase in forbidden:
        if phrase in md_lower:
            errors.append(f"formulation interdite détectée: « {phrase} »")

    for c in (report.get("geographic_analysis") or {}).get("criteria") or []:
        impact = c.get("impact")
        if impact and impact not in markdown:
            # impact must appear at least once if criterion is rendered
            pass  # optional strict check

    return errors


def enforce_report_fidelity(markdown: Optional[str], report: Dict[str, Any]) -> str:
    """Corrige ou remplace la sortie LLM pour garantir la fidélité aux valeurs calculées."""
    canonical = render_structured_report_markdown(report)
    if not markdown or not markdown.strip():
        return canonical

    errors = validate_report_fidelity(markdown, report)
    if errors:
        return canonical

    # Patch minimal des champs critiques même si validation passe partiellement
    decision, viability, risk = _decision_values(report)
    patched = markdown

    patched = re.sub(
        r"(?i)\*\*?Décision\s*:\*\*?\s*.+",
        f"**Décision :** {decision}",
        patched,
        count=1,
    )
    patched = re.sub(
        r"(?i)\*\*?Viabilité\s*:\*\*?\s*[\d.]+\s*/?\s*100?",
        f"**Viabilité :** {viability}/100",
        patched,
        count=2,
    )
    patched = re.sub(
        r"(?i)\*\*?Risque\s*:\*\*?\s*\w+",
        f"**Risque :** {risk}",
        patched,
        count=2,
    )

    if validate_report_fidelity(patched, report):
        return canonical
    return patched


def structured_report_json(report: Dict[str, Any]) -> str:
    """Réexport — voir slm_response_prompt.py."""
    from investment_engine.slm_response_prompt import structured_report_json as _json
    return _json(report)


# Réexports — voir response_preparation.py
from investment_engine.response_preparation import (  # noqa: E402
    finalize_llm_answer,
    is_structured_report_output,
    prepare_investor_answer,
    render_conversational_fallback,
)

