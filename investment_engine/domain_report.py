"""Sortie JSON verbose — une section par domaine."""

from __future__ import annotations

from typing import Any, Dict

from investment_engine.models import GeographicCoherenceAnalysis


def coherence_analysis_to_dict(analysis: GeographicCoherenceAnalysis) -> Dict[str, Any]:
    """JSON final : uniquement les sections du domaine concerné."""
    domain = getattr(analysis, "legal_domain", "") or ""
    legal = analysis.legal_context
    brief = analysis.geographic_brief
    result = analysis.coherence_result

    base: Dict[str, Any] = {
        "is_valid": analysis.is_valid,
        "legal_domain": domain,
        "question": analysis.question,
        "legal_articles_count": analysis.legal_articles_count,
        "articles_sent_count": analysis.articles_sent_count,
        "collections_queried": list(analysis.collections_queried or []),
        "retrieval_embedding_query": analysis.retrieval_embedding_query,
        "error_message": analysis.error_message,
    }

    from knowledge.person_type_extraction import extract_person_context

    person_ctx = extract_person_context(analysis.question or "")
    base["person_type"] = person_ctx.person_type
    base["person_intent"] = person_ctx.intent
    base["response_format"] = getattr(analysis, "response_format", "") or ""
    base["unified_intent"] = getattr(analysis, "unified_intent", "") or ""
    base["question_type"] = getattr(analysis, "question_type", "") or ""
    base["pipeline_mode"] = getattr(analysis, "pipeline_mode", "") or ""
    base["renderer"] = getattr(analysis, "renderer", "") or ""

    if legal:
        base["legal_topics"] = list(legal.topics_found or [])
        base["legal_summary"] = list(legal.summary_points or [])
        base["retrieved_chunks"] = [
            {
                "reference": getattr(a, "reference", ""),
                "topics": list(getattr(a, "topics", None) or []),
                "preview": getattr(a, "text_preview", "") or "",
            }
            for a in (legal.articles or [])[:8]
        ]

    if domain == "exchange":
        summary = analysis.exchange_summary
        base["exchange_summary"] = (
            summary.to_dict() if summary and hasattr(summary, "to_dict") else {}
        )
        return base

    if domain == "investment":
        summary = analysis.investment_summary
        if getattr(analysis, "comparison_kind", ""):
            base["comparison_kind"] = analysis.comparison_kind
        if getattr(analysis, "comparison_governorates", None):
            base["comparison_governorates"] = list(analysis.comparison_governorates)
        base.update({
            "governorate": analysis.governorate,
            "project_type": analysis.project_type,
            "project_label": analysis.project_label,
            "sector": analysis.sector,
            "activity": analysis.activity,
            "zone_id": analysis.zone_id,
            "zone_label": analysis.zone_label,
            "coherence_score": result.coherence_score if result else None,
            "required_matched": result.required_matched if result else [],
            "required_missing": result.required_missing if result else [],
            "preferred_matched": result.preferred_matched if result else [],
            "preferred_missing": result.preferred_missing if result else [],
            "excluded_present": result.excluded_present if result else [],
            "forces": list(brief.forces) if brief else [],
            "weaknesses": list(brief.weaknesses) if brief else [],
            "constraints": list(brief.constraints) if brief else [],
            "opportunities": list(brief.opportunities) if brief else [],
            "alternatives": list(analysis.alternatives or []),
            "explanation": analysis.explanation,
            "investment_summary": (
                summary.to_dict() if summary and hasattr(summary, "to_dict") else {}
            ),
        })
        if analysis.structured_report:
            base["structured_report"] = analysis.structured_report
        return base

    # finance
    comparison = getattr(analysis, "comparison_summaries", None)
    if comparison is not None and hasattr(comparison, "to_dict"):
        base.update({
            "comparison_mode": True,
            "project_type": analysis.project_type or "comparison",
            "project_label": analysis.project_label,
            "comparison_project_types": [
                comparison.left.project_type,
                comparison.right.project_type,
            ],
            "comparison": comparison.to_dict(),
        })
        return base

    summary = analysis.investment_summary
    rich = getattr(analysis, "rich_extraction", None)
    base.update({
        "project_type": analysis.project_type,
        "project_label": analysis.project_label,
        "finance_summary": (
            summary.to_dict() if summary and hasattr(summary, "to_dict") else {}
        ),
        "rich_extraction": rich if isinstance(rich, dict) else {},
    })
    return base
