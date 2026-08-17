"""Moteur d'analyse d'investissement structuré (niveau cabinet de conseil).

Construit un rapport JSON riche à partir des données déjà disponibles
(géographie, articles fusionnés, faits juridiques) — sans modifier retrieval/reranker.

Usage :
    report = build_final_report(extraction, brief, articles, legal_facts)
    text = format_report_for_llm(report)  # debug / compatibilité (JSON préféré pour le LLM)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Optional, Tuple

from investment_engine.compact_report import LegalFacts, extract_legal_facts
from investment_engine.geo_brief import GeographicBrief, LOW_GEO_SCORE_THRESHOLD
from investment_engine.query_extraction import InvestmentExtraction
from investment_engine.geo_brief import GeographicBrief, LOW_GEO_SCORE_THRESHOLD

ImpactLevel = Literal[
    "très favorable",
    "favorable",
    "neutre",
    "défavorable",
    "très défavorable",
    "non évaluable",
]

RiskLevel = Literal["faible", "moyen", "élevé"]
DecisionType = Literal[
    "Investir",
    "Investir sous conditions",
    "Ne pas investir",
]

MAX_LLM_REPORT_CHARS = 4000


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

def _impact_from_score(score: float) -> ImpactLevel:
    if score >= 9:
        return "très favorable"
    if score >= 7:
        return "favorable"
    if score >= 5:
        return "neutre"
    if score >= 3:
        return "défavorable"
    return "très défavorable"


def _criterion(
    name: str,
    score: Optional[float],
    explanation: str,
    *,
    data_available: bool = True,
) -> Dict[str, Any]:
    if not data_available or score is None:
        return {
            "name": name,
            "score": None,
            "score_max": 10,
            "impact": "non évaluable",
            "explanation": explanation,
        }
    s = round(max(0.0, min(10.0, score)), 1)
    return {
        "name": name,
        "score": s,
        "score_max": 10,
        "impact": _impact_from_score(s),
        "explanation": explanation,
    }


def _risk_level_to_score(level: str) -> int:
    normalized = level.replace("ée", "é").replace("ne", "n")  # élevée → élevé
    mapping = {"faible": 3, "moyen": 6, "élevé": 9}
    return mapping.get(normalized, mapping.get(level, 6))


def _combine_risk_score(probability: RiskLevel, impact: RiskLevel) -> int:
    return min(10, round((_risk_level_to_score(probability) + _risk_level_to_score(impact)) / 2))


# ---------------------------------------------------------------------------
# 1. Analyse géographique
# ---------------------------------------------------------------------------

def _score_sunshine(hours: Optional[float]) -> Tuple[Optional[float], str]:
    if hours is None:
        return None, "Donnée d'ensoleillement absente du référentiel géographique."
    if hours >= 3200:
        return 10.0, f"Ensoleillement élevé ({hours:.0f} h/an) — très favorable au solaire."
    if hours >= 3000:
        return 9.0, f"Bon ensoleillement ({hours:.0f} h/an)."
    if hours >= 2800:
        return 7.0, f"Ensoleillement correct ({hours:.0f} h/an)."
    if hours >= 2600:
        return 5.0, f"Ensoleillement modéré ({hours:.0f} h/an)."
    return 3.0, f"Ensoleillement limité ({hours:.0f} h/an) pour une centrale PV."


def _score_rainfall(rain: Optional[float]) -> Tuple[Optional[float], str]:
    """Score nuages / humidité (faible pluviométrie = favorable PV)."""
    if rain is None:
        return None, "Pluviométrie non renseignée."
    if rain <= 150:
        return 9.0, f"Climat sec ({rain:.0f} mm/an) — faible couverture nuageuse estimée."
    if rain <= 300:
        return 7.0, f"Pluviométrie modérée ({rain:.0f} mm/an)."
    if rain <= 500:
        return 5.0, f"Pluviométrie moyenne ({rain:.0f} mm/an)."
    return 3.0, f"Pluviométrie élevée ({rain:.0f} mm/an) — nuages et humidité défavorables."


def _score_flood_risk(rain: Optional[float], attrs: Dict[str, Any]) -> Tuple[Optional[float], str]:
    if rain is None:
        return None, "Risque d'inondation non quantifiable sans pluviométrie."
    if attrs.get("desert") or rain < 200:
        return 9.0, "Risque d'inondation faible (climat sec / désertique)."
    if rain > 650:
        return 3.0, f"Pluviométrie élevée ({rain:.0f} mm) — risque hydrique à étudier."
    if rain > 450:
        return 5.0, f"Pluviométrie significative ({rain:.0f} mm) — vigilance sur le site."
    return 7.0, "Risque d'inondation modéré sur la base des données climatiques."


def build_geographic_analysis(
    brief: GeographicBrief,
    extraction: InvestmentExtraction,
) -> Dict[str, Any]:
    """Analyse géographique multi-critères (score / explication / impact par critère)."""
    attrs = brief.attributes or {}
    sunshine = attrs.get("annual_sunshine_hours")
    rainfall = attrs.get("annual_rainfall_mm")
    altitude = attrs.get("average_altitude_m")
    water = attrs.get("water_resources")
    industrial = attrs.get("industrial_zones")

    try:
        sunshine_f = float(sunshine) if sunshine is not None else None
    except (TypeError, ValueError):
        sunshine_f = None
    try:
        rainfall_f = float(rainfall) if rainfall is not None else None
    except (TypeError, ValueError):
        rainfall_f = None

    criteria: List[Dict[str, Any]] = []

    s, exp = _score_sunshine(sunshine_f)
    criteria.append(_criterion("Irradiation solaire / ensoleillement", s, exp, data_available=s is not None))

    if rainfall_f is not None:
        temp_score = 9.0 if rainfall_f < 200 else (7.0 if rainfall_f < 400 else 5.0)
        criteria.append(_criterion(
            "Température / aridité",
            temp_score,
            "Proxy climatique via pluviométrie (données de température non disponibles).",
        ))
    else:
        criteria.append(_criterion("Température", None, "Température moyenne non disponible dans le référentiel.", data_available=False))

    s, exp = _score_rainfall(rainfall_f)
    criteria.append(_criterion("Nuages / humidité", s, exp, data_available=s is not None))

    if attrs.get("mountain") or attrs.get("mountainous"):
        relief_score, relief_exp = 3.0, "Relief montagneux — contraintes d'implantation et fondations."
    elif altitude is not None and float(altitude) > 400:
        relief_score, relief_exp = 4.0, f"Altitude moyenne élevée ({altitude} m)."
    elif attrs.get("desert"):
        relief_score, relief_exp = 9.0, "Relief plat / désertique — favorable aux grandes installations."
    else:
        relief_score, relief_exp = 6.0, "Relief globalement compatible (données altimétriques limitées)."

    criteria.append(_criterion("Relief", relief_score, relief_exp))

    pente_score = 3.0 if (attrs.get("mountain") or attrs.get("mountainous")) else (
        8.0 if attrs.get("desert") else 6.0
    )
    criteria.append(_criterion(
        "Pente / constructibilité",
        pente_score,
        "Estimée via relief montagneux vs zones désertiques plates.",
    ))

    s, exp = _score_flood_risk(rainfall_f, attrs)
    criteria.append(_criterion("Risque d'inondation", s, exp, data_available=s is not None))

    grid_score = 8.0 if attrs.get("electric_grid") else 4.0
    criteria.append(_criterion(
        "Proximité lignes HT / réseau (proxy)",
        grid_score,
        "Données STEG non disponibles — proxy : accès réseau électrique / zones industrielles.",
    ))

    steg_score = 7.0 if (attrs.get("electric_grid") and industrial and int(industrial or 0) >= 15) else (
        5.0 if attrs.get("electric_grid") else 3.0
    )
    criteria.append(_criterion(
        "Proximité postes STEG (proxy)",
        steg_score,
        "Proxy industriel + réseau — une étude STEG reste nécessaire.",
    ))

    road_score = 9.0 if attrs.get("highway") else (6.0 if attrs.get("railway") else 4.0)
    criteria.append(_criterion(
        "Accès routier",
        road_score,
        "Autoroute disponible." if attrs.get("highway") else "Accès routier limité aux données disponibles.",
    ))

    land_score = 8.0 if attrs.get("large_available_land") or attrs.get("desert") else 5.0
    criteria.append(_criterion(
        "Disponibilité foncière (proxy)",
        land_score,
        "Grands espaces disponibles (désert / faible contrainte foncière)."
        if land_score >= 7 else "Disponibilité foncière à confirmer sur le terrain.",
    ))

    if attrs.get("forest"):
        prot_score, prot_exp = 2.0, "Zone forestière — contraintes environnementales et zonages protégés."
    else:
        prot_score, prot_exp = 7.0, "Pas de couverture forestière majeure identifiée."
    criteria.append(_criterion("Zones protégées / environnement", prot_score, prot_exp))

    if water is not None:
        w = int(water)
        water_score = 8.0 if w >= 30 else (5.0 if w >= 15 else 3.0)
        water_exp = f"Indice ressources hydriques : {w}/100 (référentiel interne)."
    else:
        water_score, water_exp = None, "Disponibilité eau non quantifiée."
    criteria.append(_criterion("Disponibilité eau", water_score, water_exp, data_available=water_score is not None))

    nat_risks = brief.natural_risks or brief.constraints
    if nat_risks:
        nat_score = max(1.0, 10.0 - len(nat_risks) * 2.5)
        nat_exp = "Risques identifiés : " + ", ".join(nat_risks[:4]) + "."
    else:
        nat_score, nat_exp = 8.0, "Aucun risque naturel majeur identifié dans le référentiel."
    criteria.append(_criterion("Risques naturels", nat_score, nat_exp))

    scored = [c["score"] for c in criteria if c["score"] is not None]
    computed_global = round(sum(scored) / len(scored) * 10, 1) if scored else brief.score

    place = (getattr(brief, "city", None) or "").strip() or brief.governorate
    return {
        "governorate": brief.governorate,
        "city": getattr(brief, "city", None) or "",
        "project_type": extraction.project_type,
        "project_label": extraction.project_label,
        "criteria": criteria,
        "global_score": computed_global,
        "profile_score": round(brief.score, 1),
        "forces": list(brief.forces),
        "weaknesses": list(brief.weaknesses),
        "constraints": list(brief.constraints),
        "infrastructures": list(brief.infrastructures),
        "summary": (
            f"Analyse multi-critères pour {place} : "
            f"score composite {computed_global:.0f}/100 "
            f"(profil métier {brief.score:.0f}/100)."
        ),
    }


# ---------------------------------------------------------------------------
# 2. Analyse juridique
# ---------------------------------------------------------------------------

def build_legal_analysis(facts: LegalFacts) -> Dict[str, Any]:
    """Analyse juridique structurée — uniquement faits extraits des textes."""
    documents: List[str] = []
    for proc in facts.procedures:
        if "déclaration" in proc.lower() or "declaration" in proc.lower():
            documents.append("Déclaration d'investissement")
        if "agrément" in proc.lower() or "agrement" in proc.lower():
            documents.append("Agrément / autorisation")
        if "ITI" in proc or "Instance Tunisienne" in proc:
            documents.append("Dossier ITI")

    regulatory_risks: List[str] = []
    for lim in facts.limits:
        if any(k in lim.lower() for k in ("abrog", "annulation", "plafond", "limit")):
            regulatory_risks.append(lim)

    return {
        "advantages": list(dict.fromkeys(facts.advantages + facts.financial_aids[:3])),
        "obligations": list(dict.fromkeys(facts.conditions)),
        "restrictions": list(dict.fromkeys(facts.limits)),
        "procedures": list(dict.fromkeys(facts.procedures)),
        "required_documents": list(dict.fromkeys(documents)),
        "regulatory_risks": regulatory_risks,
        "missing_information": list(facts.missing_information),
        "renewable_energy_provisions": list(facts.renewable_energy),
        "tax_provisions": list(facts.tax_benefits),
        "sources": list(facts.sources),
        "coverage": (
            "suffisante" if len(facts.all_legal_bullets()) >= 5
            else "partielle" if facts.all_legal_bullets()
            else "insuffisante"
        ),
    }


# ---------------------------------------------------------------------------
# 3. Analyse financière
# ---------------------------------------------------------------------------

def build_financial_analysis(facts: LegalFacts, brief: GeographicBrief) -> Dict[str, Any]:
    """Dispositifs financiers / fiscaux détectés dans les textes."""
    primes: List[str] = []
    for item in facts.financial_aids + facts.advantages:
        if "prime" in item.lower():
            primes.append(item)

    ceilings: List[str] = [x for x in facts.limits if "plafond" in x.lower() or "million" in x.lower()]
    cumulations: List[str] = [x for x in facts.limits if "cumul" in x.lower() or "tiers" in x.lower()]

    regional: List[str] = [
        x for x in facts.advantages + facts.financial_aids
        if "régional" in x.lower() or "regional" in x.lower() or "développement" in x.lower()
    ]

    renewable: List[str] = list(facts.renewable_energy)
    environment: List[str] = [
        x for x in facts.advantages + facts.renewable_energy
        if any(k in x.lower() for k in ("environnement", "énergie", "renouvelable", "solaire"))
    ]
    incentives: List[str] = list(dict.fromkeys(
        facts.advantages + facts.financial_aids + facts.tax_benefits
    ))[:10]

    eligibility: List[str] = list(dict.fromkeys(facts.conditions))
    if brief.attributes.get("development_region"):
        eligibility.append("Zone de développement régional identifiée (critère géographique)")

    return {
        "possible_primes": list(dict.fromkeys(primes)),
        "conditions": list(dict.fromkeys(facts.conditions)),
        "ceilings": ceilings,
        "cumulations": cumulations,
        "eligibility": eligibility,
        "regional_development": list(dict.fromkeys(regional)),
        "renewable_energy": renewable,
        "environment": list(dict.fromkeys(environment)),
        "incentives": incentives,
        "tax_benefits": list(facts.tax_benefits),
        "missing_financial_data": [
            m for m in facts.missing_information
            if any(k in m.lower() for k in ("montant", "taux", "prime", "éligib"))
        ],
    }


# ---------------------------------------------------------------------------
# 4. Analyse de risque
# ---------------------------------------------------------------------------

def build_risk_analysis(
    geographic: Dict[str, Any],
    legal: Dict[str, Any],
    financial: Dict[str, Any],
    brief: GeographicBrief,
) -> Dict[str, Any]:
    """Moteur de scoring des risques (géo, juridique, financier, technique)."""
    risks: List[Dict[str, Any]] = []

    def add_risk(
        rtype: str,
        name: str,
        probability: RiskLevel,
        impact: RiskLevel,
        explanation: str,
    ) -> None:
        risks.append({
            "type": rtype,
            "name": name,
            "probability": probability,
            "impact": impact,
            "score": _combine_risk_score(probability, impact),
            "explanation": explanation,
        })

    global_geo = geographic.get("global_score", brief.score)
    if global_geo < 40:
        add_risk(
            "géographique", "cohérence territoriale faible",
            "élevée", "élevé",
            f"Score géographique {global_geo:.0f}/100 — site peu adapté au profil projet.",
        )

    for c in geographic.get("criteria", []):
        if c.get("score") is not None and c["score"] <= 4:
            add_risk(
                "géographique", c["name"].lower(),
                "élevée" if c["score"] <= 3 else "moyen",
                "élevé" if c["score"] <= 3 else "moyen",
                c.get("explanation", ""),
            )

    for restriction in legal.get("restrictions", [])[:3]:
        add_risk(
            "juridique", restriction[:60],
            "moyen", "moyen",
            "Restriction identifiée dans les textes récupérés.",
        )

    for reg_risk in legal.get("regulatory_risks", [])[:2]:
        add_risk("juridique", reg_risk[:60], "moyen", "élevé", "Disposition restrictive ou abrogée.")

    if not financial.get("possible_primes") and not financial.get("incentives"):
        add_risk(
            "financier", "aides non identifiées",
            "moyen", "élevé",
            "Aucune prime ou incitation clairement extraite des documents.",
        )

    if financial.get("missing_financial_data"):
        add_risk(
            "financier", "données financières incomplètes",
            "élevée", "moyen",
            "; ".join(financial["missing_financial_data"][:2]),
        )

    grid_crit = next((c for c in geographic.get("criteria", []) if "STEG" in c.get("name", "")), None)
    if grid_crit and (grid_crit.get("score") or 10) <= 5:
        add_risk(
            "technique", "raccordement réseau électrique",
            "moyen", "élevé",
            "Accès réseau incertain — étude STEG requise.",
        )

    if not attrs_has_electric(brief):
        add_risk(
            "technique", "accès réseau électrique",
            "moyen", "élevé",
            "Réseau électrique non confirmé dans les données géographiques.",
        )

    risks.sort(key=lambda r: r["score"], reverse=True)

    if not risks:
        overall = "faible"
    elif risks[0]["score"] >= 8:
        overall = "élevé"
    elif risks[0]["score"] >= 5:
        overall = "moyen"
    else:
        overall = "faible"

    return {
        "risks": risks[:12],
        "overall_level": overall,
        "count_by_type": {
            t: sum(1 for r in risks if r["type"] == t)
            for t in ("géographique", "juridique", "financier", "technique")
        },
    }


def attrs_has_electric(brief: GeographicBrief) -> bool:
    return bool((brief.attributes or {}).get("electric_grid"))


# ---------------------------------------------------------------------------
# 5. Recommandations
# ---------------------------------------------------------------------------

def build_recommendations(
    geographic: Dict[str, Any],
    legal: Dict[str, Any],
    financial: Dict[str, Any],
    risk: Dict[str, Any],
    brief: GeographicBrief,
) -> List[Dict[str, Any]]:
    """Recommandations priorisées (règles explicables)."""
    recs: List[Dict[str, Any]] = []
    priority = 1

    def add(action: str, rationale: str, category: str) -> None:
        nonlocal priority
        recs.append({
            "priority": priority,
            "action": action,
            "rationale": rationale,
            "category": category,
        })
        priority += 1

    global_geo = geographic.get("global_score", brief.score)
    if global_geo < LOW_GEO_SCORE_THRESHOLD and brief.alternatives:
        best = brief.alternatives[0]
        add(
            f"Envisager {best.governorate} (score {best.score:.0f}/100) plutôt que {brief.governorate}",
            f"Score géographique faible ({global_geo:.0f}/100) pour le gouvernorat demandé.",
            "géographique",
        )

    if any("STEG" in m or "raccord" in m for m in legal.get("missing_information", [])):
        add(
            "Réaliser une étude de raccordement auprès de la STEG",
            "Conditions réseau absentes des documents récupérés.",
            "technique",
        )

    if not legal.get("procedures") or "ITI" not in " ".join(legal.get("procedures", [])):
        add(
            "Vérifier la procédure auprès de l'Instance Tunisienne de l'Investissement (ITI)",
            "Procédure ITI non clairement identifiée dans les extraits.",
            "juridique",
        )

    if financial.get("possible_primes") or financial.get("incentives"):
        add(
            "Vérifier l'éligibilité aux primes et incitations identifiées",
            "Dispositifs détectés : " + ", ".join(financial.get("possible_primes", [])[:3] or financial.get("incentives", [])[:2]),
            "financier",
        )
    elif not financial.get("incentives"):
        add(
            "Compléter l'analyse juridique (documents insuffisants sur les aides)",
            "Peu ou pas d'incitations extraites des textes récupérés.",
            "financier",
        )

    if legal.get("missing_information"):
        add(
            "Obtenir les pièces manquantes : " + "; ".join(legal["missing_information"][:3]),
            "Lacunes documentaires identifiées automatiquement.",
            "juridique",
        )

    if risk.get("overall_level") == "élevé":
        add(
            "Mener un audit de faisabilité approfondi avant engagement",
            f"Niveau de risque global : {risk.get('overall_level')}.",
            "stratégique",
        )

    return recs[:8]


# ---------------------------------------------------------------------------
# 6. Alternatives
# ---------------------------------------------------------------------------

def build_alternatives(
    brief: GeographicBrief,
    extraction: InvestmentExtraction,
    *,
    top_n: int = 5,
) -> Dict[str, Any]:
    """Compare le gouvernorat demandé aux meilleures alternatives."""
    from investment_engine.geo.zone_resolver import resolve_zone, zone_recommendation_label
    from knowledge.geographic_reasoner import compare_all_governorates

    ranked = compare_all_governorates(extraction.project_type or "", top_n=top_n + 2)
    alternatives: List[Dict[str, Any]] = []

    for result in ranked:
        if result.governorate.casefold() == brief.governorate.casefold():
            continue
        attrs = result.governorate_attributes or {}
        zone_info = resolve_zone(result.governorate) or {}
        advantages = list(result.preferred_matched) + list(result.required_matched)
        disadvantages = list(result.excluded_present) + list(result.required_missing)
        why = (
            f"Score {result.coherence_score:.0f}/100 — "
            + (f"atouts : {', '.join(advantages[:2])}" if advantages else "profil favorable")
        )
        alternatives.append({
            "governorate": result.governorate,
            "zone_id": zone_info.get("zone_id", ""),
            "zone_label": zone_recommendation_label(result.governorate),
            "score": round(result.coherence_score, 1),
            "advantages": advantages[:4],
            "disadvantages": disadvantages[:4],
            "why_better": why,
            "development_region": bool(attrs.get("development_region")),
        })
        if len(alternatives) >= top_n:
            break

    current_zone = resolve_zone(brief.governorate) or {}
    current = {
        "governorate": brief.governorate,
        "zone_id": current_zone.get("zone_id", ""),
        "zone_label": zone_recommendation_label(brief.governorate),
        "score": round(brief.score, 1),
        "advantages": list(brief.forces)[:4],
        "disadvantages": list(brief.weaknesses) + list(brief.constraints)[:3],
        "why_better": "Site analysé — gouvernorat demandé par le porteur de projet.",
    }

    best_alt = alternatives[0] if alternatives else None
    if best_alt and brief.score < LOW_GEO_SCORE_THRESHOLD and best_alt["score"] > brief.score + 20:
        recommendation = (
            f"Privilégier {best_alt['zone_label']} "
            f"(score {best_alt['score']}/100)."
        )
    elif brief.score >= LOW_GEO_SCORE_THRESHOLD:
        recommendation = "Le changement de zone n'est pas prioritaire."
    elif best_alt:
        recommendation = f"Envisager {best_alt['zone_label']} si relocation possible."
    else:
        recommendation = "Aucune alternative calculée."

    return {
        "current": current,
        "alternatives": alternatives,
        "recommended": best_alt["zone_label"] if best_alt and brief.score < LOW_GEO_SCORE_THRESHOLD else current["zone_label"],
        "recommended_governorate": best_alt["governorate"] if best_alt and brief.score < LOW_GEO_SCORE_THRESHOLD else brief.governorate,
        "recommendation": recommendation,
    }


# ---------------------------------------------------------------------------
# 7. Résumé exécutif & décision
# ---------------------------------------------------------------------------

def build_executive_summary(
    geographic: Dict[str, Any],
    legal: Dict[str, Any],
    financial: Dict[str, Any],
    risk: Dict[str, Any],
    brief: GeographicBrief,
    extraction: InvestmentExtraction,
) -> Dict[str, Any]:
    """Synthèse décisionnelle pour le rapport."""
    geo_score = geographic.get("global_score", brief.score)
    has_legal = legal.get("coverage") != "insuffisante"
    missing_count = len(legal.get("missing_information", []))

    if geo_score >= 70 and has_legal:
        decision_label = "✅ Projet recommandé"
        decision = "Investir"
    elif geo_score >= 40 or (has_legal and geo_score >= 30):
        decision_label = "⚠ Projet envisageable sous conditions"
        decision = "Investir sous conditions"
    else:
        decision_label = "❌ Projet déconseillé"
        decision = "Ne pas investir"

    confidence = max(0.3, min(0.95, 0.9 - missing_count * 0.08 - (0.2 if geo_score < 40 else 0)))

    place = (getattr(brief, "city", None) or "").strip() or brief.governorate
    key_points = [
        f"{extraction.project_label} à {place} — score géographique {geo_score:.0f}/100.",
        f"Couverture juridique : {legal.get('coverage', 'n/a')}.",
        f"Risque global : {risk.get('overall_level', 'n/a')}.",
    ]
    if financial.get("possible_primes"):
        key_points.append(f"Primes identifiées : {', '.join(financial['possible_primes'][:3])}.")
    if brief.constraints:
        key_points.append(f"Contraintes : {', '.join(brief.constraints[:3])}.")

    return {
        "decision_label": decision_label,
        "decision": decision,
        "viability_score": round(geo_score, 1),
        "risk_level": risk.get("overall_level", "moyen"),
        "confidence": round(confidence, 2),
        "key_points": key_points,
        "summary_text": " ".join(key_points[:3]),
    }


def build_decision(executive: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "viability": executive.get("viability_score"),
        "risk": executive.get("risk_level"),
        "final_decision": executive.get("decision"),
        "decision_label": executive.get("decision_label"),
    }


# ---------------------------------------------------------------------------
# 8. Rapport final
# ---------------------------------------------------------------------------

def build_final_report(
    extraction: InvestmentExtraction,
    brief: GeographicBrief,
    articles: List[Dict[str, Any]],
    facts: Optional[LegalFacts] = None,
) -> Dict[str, Any]:
    """Assemble le rapport structuré complet par fusion des analyses."""
    facts = facts or extract_legal_facts(articles)

    geographic = build_geographic_analysis(brief, extraction)
    legal = build_legal_analysis(facts)
    financial = build_financial_analysis(facts, brief)
    risk = build_risk_analysis(geographic, legal, financial, brief)
    recommendations = build_recommendations(geographic, legal, financial, risk, brief)
    alternatives = build_alternatives(brief, extraction)
    executive = build_executive_summary(geographic, legal, financial, risk, brief, extraction)
    decision = build_decision(executive)

    from investment_engine.investment_scoring import (
        build_ai_recommendation,
        build_investment_conclusion,
        build_sector_nuance_sentence,
        build_territorial_analysis_bullets,
        compute_project_scores,
        format_territorial_analysis_section,
        humanize_legal_advantages,
    )
    project_scores = compute_project_scores(brief, facts)
    territorial_bullets = build_territorial_analysis_bullets(brief)
    sector_nuance = build_sector_nuance_sentence(brief)

    sources = {
        "legal_sources": facts.sources,
        "geographic_reference": brief.attributes.get("reference", ""),
        "articles_analyzed": len(articles),
    }

    return {
        "executive_summary": executive,
        "geographic_analysis": geographic,
        "legal_analysis": legal,
        "financial_analysis": financial,
        "risk_analysis": risk,
        "recommendations": recommendations,
        "alternatives": alternatives,
        "decision": decision,
        "confidence": executive.get("confidence"),
        "project_scores": project_scores.to_dict(),
        "investment_conclusion": build_investment_conclusion(brief, project_scores),
        "sector_nuance": sector_nuance,
        "ai_recommendation": build_ai_recommendation(brief, project_scores),
        "territorial_analysis": territorial_bullets,
        "territorial_analysis_block": format_territorial_analysis_section(territorial_bullets),
        "humanized_advantages": humanize_legal_advantages(facts),
        "sources": sources,
        "meta": {
            "project_type": extraction.project_type,
            "project_label": extraction.project_label,
            "governorate": extraction.governorate,
            "city": getattr(brief, "city", None) or extraction.city or "",
            "geo_level": extraction.geo_level,
            "sector": extraction.sector,
        },
    }


def format_report_for_llm(report: Dict[str, Any]) -> str:
    """Sérialise le rapport structuré en texte compact pour le LLM (< ~1000 tokens)."""
    lines: List[str] = []

    exe = report.get("executive_summary", {})
    lines.extend([
        "=== SYNTHESE EXECUTIVE ===",
        f"Decision : {exe.get('decision_label', 'n/a')}",
        f"Viabilite : {exe.get('viability_score', 'n/a')}/100 | Risque : {exe.get('risk_level', 'n/a')} | Confiance : {exe.get('confidence', 'n/a')}",
    ])
    for pt in exe.get("key_points", [])[:4]:
        lines.append(f"- {pt}")

    geo = report.get("geographic_analysis", {})
    lines.extend(["", "=== ANALYSE GEOGRAPHIQUE ===", f"Score global : {geo.get('global_score', 'n/a')}/100"])
    for c in geo.get("criteria", [])[:10]:
        sc = c.get("score")
        sc_txt = f"{sc}/10" if sc is not None else "n/a"
        lines.append(f"- {c.get('name')}: {sc_txt} | {c.get('impact')} | {c.get('explanation', '')[:80]}")

    legal = report.get("legal_analysis", {})
    lines.extend(["", "=== ANALYSE JURIDIQUE ===", f"Couverture : {legal.get('coverage', 'n/a')}"])
    for key, label in [
        ("advantages", "Avantages"), ("obligations", "Obligations"),
        ("restrictions", "Restrictions"), ("procedures", "Procedures"),
        ("required_documents", "Documents"), ("regulatory_risks", "Risques reglementaires"),
    ]:
        items = legal.get(key, [])
        if items:
            lines.append(f"{label}: " + "; ".join(items[:4]))

    if legal.get("missing_information"):
        lines.append("Manques: " + "; ".join(legal["missing_information"][:4]))

    fin = report.get("financial_analysis", {})
    lines.extend(["", "=== ANALYSE FINANCIERE ==="])
    for key, label in [
        ("possible_primes", "Primes"), ("conditions", "Conditions"),
        ("ceilings", "Plafonds"), ("cumulations", "Cumuls"),
        ("eligibility", "Eligibilite"), ("regional_development", "Dev. regional"),
        ("renewable_energy", "EnR"), ("incentives", "Incitations"),
    ]:
        items = fin.get(key, [])
        if items:
            lines.append(f"{label}: " + "; ".join(items[:3]))

    risk = report.get("risk_analysis", {})
    lines.extend(["", f"=== RISQUES (niveau global : {risk.get('overall_level', 'n/a')}) ==="])
    for r in risk.get("risks", [])[:6]:
        lines.append(
            f"- [{r.get('type')}] {r.get('name')} | prob={r.get('probability')} impact={r.get('impact')} score={r.get('score')}"
        )

    lines.extend(["", "=== RECOMMANDATIONS ==="])
    for rec in report.get("recommendations", [])[:6]:
        lines.append(f"P{rec.get('priority')}: {rec.get('action')} — {rec.get('rationale', '')[:60]}")

    alt = report.get("alternatives", {})
    lines.extend(["", "=== ALTERNATIVES ===", alt.get("recommendation", "")])
    cur = alt.get("current", {})
    lines.append(f"Actuel: {cur.get('governorate')} ({cur.get('score')}/100)")
    for a in alt.get("alternatives", [])[:5]:
        lines.append(
            f"- {a.get('governorate')} | {a.get('score')}/100 | +{', '.join(a.get('advantages', [])[:2])} | -{', '.join(a.get('disadvantages', [])[:2])}"
        )

    dec = report.get("decision", {})
    lines.extend([
        "",
        "=== DECISION ===",
        f"Viabilite: {dec.get('viability')}/100 | Risque: {dec.get('risk')} | {dec.get('final_decision')}",
    ])

    text = "\n".join(lines)
    if len(text) > MAX_LLM_REPORT_CHARS:
        text = text[: MAX_LLM_REPORT_CHARS - 30] + "\n… (rapport tronque)"
    return text
