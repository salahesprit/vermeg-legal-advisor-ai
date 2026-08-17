"""Scores projet et reformulation des avantages juridiques pour réponses investisseur."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from investment_engine.compact_report import LegalFacts
from investment_engine.geo_brief import GeographicBrief
from investment_engine.project_analyzer import get_project_analyzer

_HUMANIZE_PATTERNS: List[tuple] = [
    (
        re.compile(r"d[ée]veloppement\s+r[ée]gional|zone\s+de\s+d[ée]veloppement", re.I),
        "Éligibilité aux primes de développement régional si les conditions sont remplies.",
    ),
    (
        re.compile(r"investissement\s+direct|loi\s+d['']?investissement|cadre\s+investissement", re.I),
        "Possibilité de bénéficier des aides prévues par la loi sur l'investissement.",
    ),
    (
        re.compile(r"comp[ée]titivit[ée]|valeur\s+ajout[ée]", re.I),
        "Primes destinées à améliorer la valeur ajoutée et la compétitivité du projet.",
    ),
    (
        re.compile(r"d[ée]veloppement\s+durable", re.I),
        "Aides au développement durable lorsque les conditions sont remplies.",
    ),
    (
        re.compile(r"exon[ée]ration|abattement|franchise\s+fiscale", re.I),
        "Allègements ou exonérations fiscales mentionnés dans les textes, sous conditions.",
    ),
    (
        re.compile(r"photovolta|[ée]nergie\s+renouvelable|centrale\s+solaire", re.I),
        "Dispositifs en faveur des énergies renouvelables et du photovoltaïque.",
    ),
    (
        re.compile(r"prime|subvention|aide\s+financ", re.I),
        "Primes ou subventions prévues par les textes consultés, sous conditions d'éligibilité.",
    ),
]


@dataclass
class ProjectScores:
    overall: float
    legal_framework: float
    sector_potential: float
    feasibility: float
    sector_label: str = "Potentiel solaire"

    @property
    def solar_potential(self) -> float:
        """Compatibilité ascendante — ancien nom du score sectoriel."""
        return self.sector_potential

    def to_dict(self) -> Dict[str, float]:
        return {
            "overall": self.overall,
            "legal_framework": self.legal_framework,
            "sector_potential": self.sector_potential,
            "solar_potential": self.sector_potential,
            "feasibility": self.feasibility,
            "sector_label": self.sector_label,
        }


def _round_score(value: float) -> float:
    return round(max(1.0, min(10.0, value)), 1)


def compute_legal_framework_score(facts: LegalFacts) -> float:
    if not facts.sources:
        return 3.0

    score = 5.5
    if facts.advantages or facts.financial_aids or facts.tax_benefits or facts.renewable_energy:
        score += 2.0
    if facts.financial_aids:
        score += 1.0
    if facts.conditions:
        score += 0.5
    if len(facts.sources) >= 3:
        score += 0.5
    return _round_score(score)


def compute_project_scores(brief: GeographicBrief, facts: LegalFacts) -> ProjectScores:
    analyzer = get_project_analyzer(brief.project_type)
    legal = compute_legal_framework_score(facts)
    sector = analyzer.compute_sector_score(brief)
    feasibility = analyzer.compute_feasibility(brief)
    w_legal, w_sector, w_feas = analyzer.weights
    overall = _round_score(legal * w_legal + sector * w_sector + feasibility * w_feas)
    return ProjectScores(
        overall=overall,
        legal_framework=legal,
        sector_potential=sector,
        feasibility=feasibility,
        sector_label=analyzer.sector_label,
    )


def humanize_legal_advantages(facts: LegalFacts) -> List[str]:
    raw: List[str] = []
    seen_raw: set = set()
    for item in (
        (facts.advantages or [])
        + (facts.financial_aids or [])
        + (facts.tax_benefits or [])
        + (facts.renewable_energy or [])
    ):
        if not item or re.search(r"\bannulation\b|\babrog", item, re.I):
            continue
        key = item.casefold()
        if key in seen_raw:
            continue
        seen_raw.add(key)
        raw.append(item)

    results: List[str] = []
    seen_out: set = set()
    for item in raw:
        humanized: Optional[str] = None
        for pattern, template in _HUMANIZE_PATTERNS:
            if pattern.search(item):
                humanized = template
                break
        if not humanized:
            snippet = re.sub(r"\s+", " ", item.strip())
            if len(snippet) > 90:
                snippet = snippet[:87].rsplit(" ", 1)[0] + "…"
            humanized = f"Dispositif juridique identifié dans les textes : {snippet}."
        if humanized.casefold() not in seen_out:
            seen_out.add(humanized.casefold())
            results.append(humanized)
    return results[:5]


def build_investment_conclusion(
    brief: GeographicBrief,
    scores: ProjectScores,
) -> str:
    analyzer = get_project_analyzer(brief.project_type)
    return analyzer.build_conclusion(
        brief, scores.legal_framework, scores.sector_potential, scores.feasibility,
    )


def format_scores_section(
    scores: ProjectScores,
    weights: Optional[tuple[float, float, float]] = None,
) -> str:
    lines = [
        f"Potentiel du projet : {scores.overall}/10",
        "",
        f"✓ {scores.sector_label} : {scores.sector_potential}/10",
        f"✓ Cadre juridique : {scores.legal_framework}/10",
        f"✓ Faisabilité : {scores.feasibility}/10",
    ]
    if weights:
        w_legal, w_sector, w_feas = weights
        lines.extend([
            "",
            "Score global :",
            f"• {int(w_sector * 100)} % {scores.sector_label}",
            f"• {int(w_legal * 100)} % Cadre juridique",
            f"• {int(w_feas * 100)} % Faisabilité",
        ])
    return "\n".join(lines)


def build_sector_nuance_sentence(brief: GeographicBrief) -> str:
    """Phrase modèle sectorielle pour l'analyse géographique."""
    return get_project_analyzer(brief.project_type).build_nuance_sentence(brief)


def build_solar_nuance_sentence(brief: GeographicBrief) -> str:
    """Alias compatibilité — préférer build_sector_nuance_sentence."""
    return build_sector_nuance_sentence(brief)


def scores_from_report(report: Dict[str, Any]) -> Optional[ProjectScores]:
    block = report.get("project_scores")
    if not isinstance(block, dict):
        return None
    try:
        return ProjectScores(
            overall=float(block["overall"]),
            legal_framework=float(block["legal_framework"]),
            sector_potential=float(block.get("sector_potential", block.get("solar_potential", 5.0))),
            feasibility=float(block["feasibility"]),
            sector_label=str(block.get("sector_label") or "Potentiel du secteur"),
        )
    except (KeyError, TypeError, ValueError):
        return None


def build_territorial_analysis_bullets(brief: GeographicBrief) -> List[str]:
    """Puces « Analyse territoriale » adaptées au type de projet."""
    from investment_engine.geo.zone_resolver import zone_recommendation_label, zone_short_id, resolve_zone

    attrs = brief.attributes or {}
    city_name = getattr(brief, "city", None) or ""
    city_rec = attrs.get("city_record") if isinstance(attrs.get("city_record"), dict) else {}

    if city_name:
        bullets: List[str] = [
            f"Ville : {city_name}",
            f"Gouvernorat : {brief.governorate}",
        ]
        pop = city_rec.get("population")
        if pop:
            bullets.append(f"Population : {int(pop):,}".replace(",", " "))
        inv = city_rec.get("investment") or {}
        if inv.get("tourist_zone"):
            bullets.append("Zone touristique identifiée")
        if inv.get("industrial_zone"):
            bullets.append("Zone industrielle / d'activité")
        transport = city_rec.get("transport") or {}
        if transport.get("international_airport"):
            bullets.append("Aéroport international à proximité")
        elif transport.get("airport"):
            bullets.append("Aéroport à proximité")
        if transport.get("port"):
            bullets.append("Accès portuaire")
    else:
        bullets = [f"Gouvernorat : {brief.governorate}"]
        zone_info = resolve_zone(brief.governorate) or {}
        zone_id = zone_short_id(str(zone_info.get("zone_id") or ""))
        if zone_id:
            bullets.append(f"Zone homogène : {zone_recommendation_label(brief.governorate)} ({zone_id})")

    if brief.project_type == "tourism":
        if attrs.get("oasis"):
            bullets.append("Atout touristique : oasis")
        if attrs.get("desert"):
            bullets.append("Atout touristique : tourisme saharien / désert")
        if attrs.get("international_airport"):
            bullets.append("Accès aérien : aéroport international")
        elif attrs.get("highway"):
            bullets.append("Accès routier : autoroute / route principale")
        if attrs.get("development_region"):
            bullets.append("Zone de développement régional")
        water = attrs.get("water_resources")
        if water is not None:
            try:
                bullets.append(f"Ressources en eau : {float(water):.0f} (indice référentiel)")
            except (TypeError, ValueError):
                pass
    elif brief.project_type in ("photovoltaic", "wind"):
        hours = attrs.get("annual_sunshine_hours")
        if hours is not None:
            try:
                bullets.append(f"Ensoleillement : {float(hours):.0f} h/an")
            except (TypeError, ValueError):
                pass
        rainfall = attrs.get("annual_rainfall_mm")
        if rainfall is not None:
            try:
                bullets.append(f"Pluviométrie : {float(rainfall):.0f} mm/an")
            except (TypeError, ValueError):
                pass
        if attrs.get("electric_grid"):
            bullets.append("Réseau électrique : disponible (données référentiel)")
    else:
        if attrs.get("industrial_zones"):
            bullets.append("Zones industrielles disponibles")
        if attrs.get("highway"):
            bullets.append("Accès autoroutier")
        if attrs.get("development_region"):
            bullets.append("Zone de développement régional")

    if attrs.get("mountain") or attrs.get("mountainous"):
        bullets.append("Relief : montagneux")
    elif attrs.get("desert"):
        bullets.append("Relief : plat / désertique")

    bullets.append(f"Type de projet analysé : {brief.project_label or brief.project_type}")
    if getattr(brief, "city", None):
        bullets.append("Référentiel : knowledge/cities/tunisia_cities.json (+ textes juridiques)")
    else:
        bullets.append("Référentiel : base géographique tunisienne (geographic_features.csv)")
    return bullets


def format_territorial_analysis_section(bullets: List[str]) -> str:
    if not bullets:
        return ""
    lines = ["Analyse territoriale :"] + [f"• {item}" for item in bullets]
    return "\n".join(lines)


def build_ai_recommendation(brief: GeographicBrief, scores: ProjectScores) -> str:
    """Recommandation finale synthétique (géographie + faisabilité)."""
    analyzer = get_project_analyzer(brief.project_type)
    return analyzer.build_recommendation(
        brief, scores.legal_framework, scores.sector_potential, scores.feasibility,
    )


def _replace_markdown_section(text: str, header: str, replacement: str) -> str:
    """Remplace une section « Titre : » jusqu'à la section suivante connue."""
    headers = (
        "Potentiel du projet",
        "Analyse",
        "Avantages juridiques",
        "Points de vigilance",
        "Conclusion",
        "Recommandation IA",
        "Sources juridiques",
        "Analyse territoriale",
    )
    header_re = re.compile(rf"(?im)^{re.escape(header)}\s*:")
    match = header_re.search(text)
    if not match:
        return text

    stop_names = [h for h in headers if h.casefold() != header.casefold()]
    stop_re = re.compile(rf"(?im)^(?:{'|'.join(re.escape(h) for h in stop_names)})\s*:")
    rest = text[match.end() :]
    stop = stop_re.search(rest)
    end = match.end() + (stop.start() if stop else len(rest))

    new_block = replacement.rstrip() + "\n\n"
    return (text[: match.start()] + new_block + text[end:].lstrip("\n")).strip() + "\n"


def _strip_investment_footer(text: str) -> str:
    """Retire les blocs de fin injectés ou générés par le LLM."""
    patterns = [
        r"(?ims)^Sources juridiques\s*:.*?(?=^(?:Analyse territoriale|Recommandation IA|\Z))",
        r"(?ims)^Analyse territoriale\s*:.*?(?=^(?:Sources juridiques|Recommandation IA|\Z))",
        r"(?ims)^Recommandation IA\s*:.*?(?=^(?:Sources juridiques|Analyse territoriale|Conclusion|\Z))",
    ]
    for pat in patterns:
        text = re.sub(pat, "", text).strip()
    from investment_engine.legal_references import _strip_sources_block
    return _strip_sources_block(text).strip()


def finalize_investment_footer(
    body: str,
    report: Dict[str, Any],
    legal_sources: Optional[List[str]] = None,
) -> str:
    """Assemble Conclusion, Recommandation IA, Sources juridiques et Analyse territoriale."""
    text = _strip_investment_footer(body.strip())
    scores = scores_from_report(report)

    conclusion = str(report.get("investment_conclusion") or "").strip()
    recommendation = str(report.get("ai_recommendation") or "").strip()
    territorial = str(report.get("territorial_analysis_block") or "").strip()

    if not territorial:
        bullets = report.get("territorial_analysis")
        if isinstance(bullets, list) and bullets:
            territorial = format_territorial_analysis_section(bullets)

    if conclusion:
        if re.search(r"(?im)^Conclusion\s*:", text):
            text = _replace_markdown_section(text, "Conclusion", conclusion)
        else:
            text = text.rstrip() + f"\n\n{conclusion}"

    if recommendation:
        if re.search(r"(?im)^Recommandation IA\s*:", text):
            text = _replace_markdown_section(text, "Recommandation IA", recommendation)
        else:
            text = text.rstrip() + f"\n\n{recommendation}"

    refs = legal_sources or (report.get("sources") or {}).get("legal_sources") or []
    from investment_engine.legal_references import format_references_line
    legal_block = format_references_line(refs, max_refs=6)
    if legal_block:
        text = text.rstrip() + f"\n\n{legal_block}"

    if territorial:
        text = text.rstrip() + f"\n\n{territorial}"

    return text.strip()


def inject_investment_sections(body: str, report: Dict[str, Any]) -> str:
    """Insère ou remplace scores, analyse et conclusion dans la réponse LLM."""
    scores = scores_from_report(report)
    if not scores:
        return body

    text = body.strip().replace("\r\n", "\n")
    meta = report.get("meta") or {}
    analyzer = get_project_analyzer(meta.get("project_type"))
    scores_block = format_scores_section(scores, weights=analyzer.weights)
    conclusion = str(report.get("investment_conclusion") or "").strip()
    sector_nuance = str(report.get("sector_nuance") or "").strip()

    if re.search(r"(?im)^Potentiel du projet\s*:", text):
        text = _replace_markdown_section(text, "Potentiel du projet", scores_block)
    elif scores_block not in text:
        reply_match = re.search(r"(?im)^###\s*Réponse\s*$", text)
        if reply_match:
            after_reply = text[reply_match.end():]
            next_section = re.search(
                r"(?im)^\s*(Analyse|Avantages juridiques|Points de vigilance|Conclusion|Sources juridiques)\s*:",
                after_reply,
            )
            insert_at = reply_match.end() + (next_section.start() if next_section else len(after_reply))
            text = text[:insert_at] + f"\n\n{scores_block}\n\n" + text[insert_at:]
        else:
            text = f"{scores_block}\n\n{text}"

    if sector_nuance and re.search(r"(?im)^Analyse\s*:", text):
        text = _replace_markdown_section(
            text,
            "Analyse",
            f"Analyse :\n- {sector_nuance}",
        )

    if conclusion:
        if re.search(r"(?im)^Conclusion\s*:", text):
            text = _replace_markdown_section(text, "Conclusion", conclusion)
        else:
            text = text.rstrip() + f"\n\n{conclusion}"

    return text.strip()
