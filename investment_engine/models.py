"""Modèles de données pour le moteur de compatibilité investissement."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class CompatibilityReport:
    """Rapport structuré de compatibilité projet / zone géographique."""

    project_type: str
    project_label: str
    governorate: str
    zone: str
    zone_label: str
    score: int
    compatibility: str
    matched_features: List[str] = field(default_factory=list)
    missing_features: List[str] = field(default_factory=list)
    negative_features: List[str] = field(default_factory=list)
    explanations: List[str] = field(default_factory=list)
    governorate_attributes: Dict[str, Any] = field(default_factory=dict)
    score_breakdown: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_type": self.project_type,
            "project_label": self.project_label,
            "governorate": self.governorate,
            "zone": self.zone,
            "zone_label": self.zone_label,
            "score": self.score,
            "compatibility": self.compatibility,
            "matched_features": list(self.matched_features),
            "missing_features": list(self.missing_features),
            "negative_features": list(self.negative_features),
            "explanations": list(self.explanations),
            "governorate_attributes": dict(self.governorate_attributes),
            "score_breakdown": list(self.score_breakdown),
        }


@dataclass
class InvestmentAnalysis:
    """Résultat complet de l'analyse pré-RAG."""

    is_investment: bool
    question: str
    report: Optional[CompatibilityReport] = None
    detection_reason: str = ""


@dataclass
class GeographicCoherenceAnalysis:
    """Résultat de l'analyse de cohérence géographique + pipeline investissement."""

    is_valid: bool
    question: str
    governorate: str = ""
    project_type: str = ""
    project_label: str = ""
    sector: str = ""
    activity: str = ""
    zone_id: str = ""
    zone_label: str = ""
    coherence_result: Any = None
    legal_context: Any = None
    explanation: str = ""
    legal_articles_count: int = 0
    collections_queried: List[str] = field(default_factory=list)
    error_message: str = ""
    geographic_brief: Any = None
    geographic_investment_analysis: Any = None
    investment_summary: Any = None
    alternatives: List[Dict[str, Any]] = field(default_factory=list)
    retrieval_embedding_query: str = ""
    articles_sent_count: int = 0
    structured_report: Any = None
    legal_domain: str = ""
    exchange_summary: Any = None
    comparison_summaries: Any = None
    comparison_kind: str = ""
    comparison_governorates: List[str] = field(default_factory=list)
    rich_extraction: Any = None
    response_format: str = ""
    unified_intent: str = ""
    question_type: str = ""
    pipeline_mode: str = ""
    renderer: str = ""


@dataclass
class InvestmentAnswer:
    """Réponse utilisateur — seul llm_answer est affiché par défaut."""

    llm_answer: str
    analysis: Optional[GeographicCoherenceAnalysis] = None
