"""Comparaison de gouvernorats pour un même type de projet."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from investment_engine.compact_report import LegalFacts
from investment_engine.geo.governorate_extractor import extract_governorates
from investment_engine.geo_brief import build_geographic_brief
from investment_engine.project_analyzer import get_project_analyzer
from investment_engine.query_extraction import InvestmentExtraction

_COMPARE_RE = re.compile(
    r"(?:"
    r"\bou\b|\bvs\.?\b|\bversus\b|"
    r"\bcompar(?:er|aison|e)\b|\bentre\b|"
    r"\bplut[oô]t\b|\bchoisir\b|\bquelle?\s+option\b|"
    r"\bmeilleur(?:e|s)?\b|\bquelle?\s+est\s+le\s+meilleur\b"
    r")",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def asks_governorate_comparison(question: str) -> bool:
    """True si la question oppose explicitement deux gouvernorats ou plus."""
    if not _COMPARE_RE.search(question or ""):
        return False
    return len(extract_governorates(question)) >= 2


@dataclass
class GovernorateComparisonRow:
    governorate: str
    sunshine: float
    climate: float
    grid: float
    development_region: bool
    overall: float
    brief_score: float
    advantages: List[str]


def _score_sunshine(brief) -> float:
    analyzer = get_project_analyzer(brief.project_type)
    return analyzer.compute_sector_score(brief)


def _score_climate(brief) -> float:
    attrs = brief.attributes or {}
    if attrs.get("desert"):
        return 10.0
    try:
        rain = float(attrs.get("annual_rainfall_mm") or 999)
        if rain < 150:
            return 9.5
        if rain < 250:
            return 8.5
        if rain < 400:
            return 7.0
    except (TypeError, ValueError):
        pass
    return 6.5


def _score_grid(brief) -> float:
    attrs = brief.attributes or {}
    if attrs.get("electric_grid"):
        return 9.0
    return 5.0


def _row_advantages(brief) -> List[str]:
    attrs = brief.attributes or {}
    adv: List[str] = []
    if attrs.get("annual_sunshine_hours"):
        try:
            adv.append(f"Ensoleillement {float(attrs['annual_sunshine_hours']):.0f} h/an")
        except (TypeError, ValueError):
            pass
    if attrs.get("electric_grid"):
        adv.append("Réseau électrique disponible")
    if attrs.get("development_region"):
        adv.append("Zone de développement régional")
    if attrs.get("desert"):
        adv.append("Climat désertique sec")
    return adv[:4]


def build_comparison_rows(
    project_type: str,
    governorates: List[str],
    *,
    legal_facts: Optional[LegalFacts] = None,
) -> List[GovernorateComparisonRow]:
    _ = legal_facts  # réservé pour extension juridique future
    rows: List[GovernorateComparisonRow] = []
    for gov in governorates:
        brief = build_geographic_brief(project_type, gov)
        sunshine = _score_sunshine(brief)
        climate = _score_climate(brief)
        grid = _score_grid(brief)
        rows.append(
            GovernorateComparisonRow(
                governorate=gov,
                sunshine=sunshine,
                climate=climate,
                grid=grid,
                development_region=bool((brief.attributes or {}).get("development_region")),
                overall=round(sunshine * 0.40 + climate * 0.30 + grid * 0.30, 1),
                brief_score=brief.score,
                advantages=_row_advantages(brief),
            )
        )
    return rows


def _yes_no(value: bool) -> str:
    return "Oui" if value else "Non"


def _grid_label(score: float) -> str:
    if score >= 8.0:
        return "bon"
    if score >= 6.0:
        return "moyen"
    return "limité"


def _format_governorate_profile(
    row: GovernorateComparisonRow,
    project_type: str,
) -> str:
    """Bloc détaillé par gouvernorat (potentiel, climat, réseau)."""
    brief = build_geographic_brief(project_type, row.governorate)
    attrs = brief.attributes or {}
    lines = [
        f"**{row.governorate}**",
        f"• Potentiel solaire : {row.sunshine:.1f}/10",
    ]
    sunshine_h = attrs.get("annual_sunshine_hours")
    if sunshine_h is not None:
        try:
            lines.append(f"• Ensoleillement : {float(sunshine_h):.0f} h/an")
        except (TypeError, ValueError):
            pass
    rain = attrs.get("annual_rainfall_mm")
    if rain is not None:
        try:
            lines.append(f"• Pluviométrie : {float(rain):.0f} mm/an")
        except (TypeError, ValueError):
            pass
    relief = attrs.get("relief_type") or attrs.get("relief") or ""
    if relief:
        lines.append(f"• Relief : {relief}")
    elif attrs.get("desert"):
        lines.append("• Relief : plat / désertique")
    lines.append(f"• Raccordement réseau : {_grid_label(row.grid)} ({row.grid:.1f}/10)")
    lines.append("• Cadre juridique : oui (loi investissement / incitations ENR)")
    if row.development_region:
        lines.append("• Zone de développement régional : oui")
    lines.append(f"• Score global : {row.overall:.1f}/10")
    return "\n".join(lines)


def _format_table(rows: List[GovernorateComparisonRow], *, project_type: str = "") -> str:
    headers = ["Critère"] + [r.governorate for r in rows]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]

    def row(label: str, values: List[str]) -> None:
        lines.append("| " + " | ".join([label] + values) + " |")

    row("Ensoleillement", [f"{r.sunshine:.0f}/10" for r in rows])
    row("Climat", [f"{r.climate:.0f}/10" for r in rows])
    row("Réseau électrique", [f"{r.grid:.0f}/10" for r in rows])
    rain_vals: List[str] = []
    for r in rows:
        brief = build_geographic_brief(project_type, r.governorate)
        rain = (brief.attributes or {}).get("annual_rainfall_mm")
        rain_vals.append(f"{float(rain):.0f} mm" if rain is not None else "—")
    row("Pluviométrie", rain_vals)
    row("Développement régional", [_yes_no(r.development_region) for r in rows])
    row("Score final", [f"{r.overall:.1f}" for r in rows])
    return "\n".join(lines)


def _build_conclusion(rows: List[GovernorateComparisonRow], project_label: str) -> str:
    if len(rows) < 2:
        return ""

    sorted_rows = sorted(rows, key=lambda r: r.overall, reverse=True)
    best = sorted_rows[0]
    second = sorted_rows[1]
    delta = best.overall - second.overall

    if delta < 0.3:
        adv_best = ", ".join(best.advantages[:2]) or "un profil géographique solide"
        adv_second = ", ".join(second.advantages[:2]) or "des atouts comparables"
        return (
            f"Les deux gouvernorats sont excellents pour une {project_label}. "
            f"{best.governorate} obtient un score légèrement supérieur ({best.overall:.1f}/10 vs "
            f"{second.overall:.1f}/10). {best.governorate} se distingue par {adv_best}, "
            f"tandis que {second.governorate} bénéficie de {adv_second.lower()}."
        )

    adv_best = ", ".join(best.advantages[:2]) or "un meilleur profil global"
    return (
        f"{best.governorate} obtient le meilleur score ({best.overall:.1f}/10) pour une "
        f"{project_label}, grâce notamment à {adv_best}. "
        f"{second.governorate} reste une option viable ({second.overall:.1f}/10) "
        f"si le foncier ou le raccordement réseau y est plus favorable."
    )


def build_governorate_comparison_answer(
    question: str,
    extraction: InvestmentExtraction,
    governorates: Optional[List[str]] = None,
) -> str:
    """Formate une comparaison tabulaire entre deux gouvernorats ou plus."""
    project_type = extraction.project_type or ""
    profile_label = extraction.project_label or project_type
    governorates = governorates or extract_governorates(question)

    if not project_type:
        return (
            "### Réponse\n\n"
            "Précisez le type de projet (solaire, textile, tourisme, etc.) "
            "pour comparer des gouvernorats."
        )

    if len(governorates) < 2:
        return (
            "### Réponse\n\n"
            "Indiquez au moins deux gouvernorats à comparer "
            "(ex. « Tozeur ou Kebili pour une ferme solaire »)."
        )

    rows = build_comparison_rows(project_type, governorates[:3])
    gov_list = " et ".join(governorates[:3])

    profile_blocks = [
        _format_governorate_profile(row, project_type) for row in rows[:2]
    ]

    parts = [
        "### Réponse",
        "",
        f"Comparaison pour une **{profile_label}** entre {gov_list} :",
        "",
    ]
    for block in profile_blocks:
        parts.extend([block, ""])

    parts.extend([
        "**Comparaison**",
        "",
        _format_table(rows, project_type=project_type),
        "",
        "**Résumé**",
        "",
        _build_conclusion(rows, profile_label),
        "",
        "Cette comparaison repose sur les données territoriales indexées. "
        "Pour une étude juridique détaillée (primes, aides, conditions), "
        "précisez le gouvernorat retenu.",
    ])
    return "\n".join(parts).strip()


def comparison_to_analysis(rows: List[GovernorateComparisonRow]) -> List[Dict[str, Any]]:
    return [
        {
            "governorate": r.governorate,
            "score": round(r.brief_score, 1),
            "overall_out_of_10": r.overall,
            "advantages": r.advantages,
        }
        for r in rows
    ]
