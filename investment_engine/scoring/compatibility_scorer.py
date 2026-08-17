"""Calcul du score de compatibilité par règles explicables (sans IA)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from investment_engine.geo.kb_loader import is_feature_active
from investment_engine.models import CompatibilityReport
from investment_engine.scoring.levels import score_to_level


def _evaluate_criterion(
    feature: str,
    attributes: Dict[str, Any],
) -> bool:
    return is_feature_active(attributes, feature)


def _process_rules(
    rules: List[Dict[str, Any]],
    attributes: Dict[str, Any],
    *,
    rule_kind: str,
) -> tuple[float, float, List[str], List[str], List[str], List[Dict[str, Any]]]:
    """Évalue une liste de règles. Retourne earned, max, matched, missing, negative, breakdown."""
    earned = 0.0
    max_points = 0.0
    matched: List[str] = []
    missing: List[str] = []
    negative: List[str] = []
    breakdown: List[Dict[str, Any]] = []

    for rule in rules:
        feature = rule["feature"]
        weight = float(rule.get("weight", 0))
        message = rule.get("message", "")
        active = _evaluate_criterion(feature, attributes)

        if rule_kind == "avoided":
            max_points += abs(weight)
            if active:
                earned -= abs(weight)
                negative.append(feature)
                breakdown.append({
                    "feature": feature,
                    "kind": rule_kind,
                    "active": True,
                    "points": -abs(weight),
                    "message": message,
                })
            else:
                breakdown.append({
                    "feature": feature,
                    "kind": rule_kind,
                    "active": False,
                    "points": 0,
                    "message": message,
                })
            continue

        max_points += weight
        if active:
            earned += weight
            matched.append(feature)
            breakdown.append({
                "feature": feature,
                "kind": rule_kind,
                "active": True,
                "points": weight,
                "message": message,
            })
        else:
            if rule_kind == "required":
                missing.append(feature)
            breakdown.append({
                "feature": feature,
                "kind": rule_kind,
                "active": False,
                "points": 0,
                "message": message,
            })

    return earned, max_points, matched, missing, negative, breakdown


def score_compatibility(
    project_type: str,
    profile: Dict[str, Any],
    governorate: str,
    attributes: Dict[str, Any],
    zone_info: Optional[Dict[str, Any]],
) -> CompatibilityReport:
    """Calcule le score final et produit un rapport traçable."""
    zone_id = zone_info["zone_id"] if zone_info else "Zone_inconnue"
    zone_label = zone_info["zone_label"] if zone_info else zone_id

    total_earned = 0.0
    total_max = 0.0
    all_matched: List[str] = []
    all_missing: List[str] = []
    all_negative: List[str] = []
    all_breakdown: List[Dict[str, Any]] = []
    explanations: List[str] = []

    for kind in ("required", "preferred", "accepted", "avoided"):
        rules = profile.get(kind, [])
        earned, max_pts, matched, missing, negative, breakdown = _process_rules(
            rules, attributes, rule_kind=kind,
        )
        total_earned += earned
        total_max += max_pts
        all_matched.extend(matched)
        all_missing.extend(missing)
        all_negative.extend(negative)
        all_breakdown.extend(breakdown)

        for item in breakdown:
            if item["points"] != 0 and item.get("message"):
                sign = "+" if item["points"] > 0 else ""
                explanations.append(f"{sign}{item['points']:.0f} pts — {item['message']}")

    # Normalisation 0-100
    if total_max > 0:
        raw_score = (total_earned / total_max) * 100
    else:
        raw_score = 50.0

    # Pénalité forte si critère obligatoire manquant
    if all_missing:
        cap = 35.0
        raw_score = min(raw_score, cap)
        for feat in all_missing:
            explanations.append(
                f"Critère obligatoire non satisfait : {feat} — score plafonné."
            )

    score = max(0, min(100, int(round(raw_score))))
    level = score_to_level(score)

    # Dédupliquer tout en conservant l'ordre
    def _unique(items: List[str]) -> List[str]:
        seen = set()
        out = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    return CompatibilityReport(
        project_type=project_type,
        project_label=profile.get("label", project_type),
        governorate=governorate,
        zone=zone_id,
        zone_label=zone_label,
        score=score,
        compatibility=level,
        matched_features=_unique(all_matched),
        missing_features=_unique(all_missing),
        negative_features=_unique(all_negative),
        explanations=explanations,
        governorate_attributes={
            k: v for k, v in attributes.items()
            if isinstance(v, (bool, int, float, str)) and v not in ("", None)
        },
        score_breakdown=all_breakdown,
    )
