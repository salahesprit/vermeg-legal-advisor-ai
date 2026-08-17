"""Control plane bundle — READY → SpeechAct → Planner → Intent (§2 sequence).

Orchestration entry after LegalClarificationEngine returns READY_TO_SEARCH.
Does not redesign ownership: each stage writes only its own contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, TYPE_CHECKING

from investment_engine.retrieval_planner import RetrievalPlan, build_retrieval_plan_from_speech_result
from investment_engine.speech_act_classifier import SpeechActResult, classify_speech_act

if TYPE_CHECKING:
    from investment_engine.legal_clarification import KnowledgeState
    from investment_engine.query_extraction import InvestmentExtraction
    from investment_engine.response_intent import ResponseIntent


@dataclass(frozen=True)
class ControlPlaneBundle:
    """Frozen bundle for one answer turn (immutable snapshots)."""

    original_question: str
    knowledge_state: Any
    context_answers: Dict[str, str]
    speech: SpeechActResult
    retrieval_plan: RetrievalPlan
    response_intent: "ResponseIntent"

    @property
    def derived_search_query(self) -> str:
        return self.retrieval_plan.derived_search_query

    @property
    def primary_query(self) -> str:
        return self.retrieval_plan.primary_query


def prepare_control_plane(
    original_question: str,
    knowledge_state: Optional["KnowledgeState"],
    context_answers: Optional[Dict[str, str]] = None,
    *,
    extraction: Optional["InvestmentExtraction"] = None,
    intent_dict: Optional[Dict[str, Any]] = None,
) -> ControlPlaneBundle:
    """Run SpeechActClassifier → RetrievalPlanner → ResponseIntentEngine.

    Clarification must already be READY. Never consumes debug_paraphrase.
    """
    from investment_engine.response_intent import mint_response_intent

    ctx = dict(context_answers or {})
    # Strip orchestration sentinels from guidance fed to planner
    guidance = {
        k: v
        for k, v in ctx.items()
        if v and not str(k).startswith("__") and v not in ("__pending__", "placeholder", "true", "false")
    }

    if knowledge_state is not None:
        knowledge_state.freeze()

    speech = classify_speech_act(original_question, knowledge_state, context_answers=guidance)

    plan_type = "standard"
    primary_override = None
    comparison_subjects = None
    if speech.speech_act == "comparison":
        from investment_engine.comparison_request import (
            build_comparison_enriched_query,
            detect_comparison_request,
        )
        from knowledge.comparison_extraction import extract_dual_comparison_subjects

        comparison = detect_comparison_request(original_question)
        if comparison is not None and comparison.comparison_mode:
            plan_type = "comparison"
            primary_override = build_comparison_enriched_query(original_question, comparison)
            comparison_subjects = [str(y) for y in (getattr(comparison, "years", None) or [])]
        else:
            # Dual-subject comparison (concepts / regimes) — reuse plan_type=comparison
            entity_a = getattr(knowledge_state, "comparison_entity_a", None) if knowledge_state else None
            entity_b = getattr(knowledge_state, "comparison_entity_b", None) if knowledge_state else None
            if entity_a and entity_b:
                plan_type = "comparison"
                comparison_subjects = [str(entity_a), str(entity_b)]
            else:
                dual = extract_dual_comparison_subjects(original_question)
                if dual is not None:
                    plan_type = "comparison"
                    comparison_subjects = [dual.subject_a, dual.subject_b]

    # P2: focus-aware retrieval query scoping (multi-topic resolved via legal_topic_focus)
    if knowledge_state is not None and primary_override is None:
        focus_raw = ctx.get("legal_topic_focus") or ctx.get("focus_topic")
        if focus_raw:
            from investment_engine.focus_query_builder import build_focus_scoped_query

            primary_override = build_focus_scoped_query(
                original_question=original_question,
                knowledge_state=knowledge_state,
                context=ctx,
            )

    plan = build_retrieval_plan_from_speech_result(
        original_question,
        speech,
        knowledge_state=knowledge_state,
        guidance_answers=guidance,
        plan_type=plan_type,
        primary_query_override=primary_override,
        comparison_subjects=comparison_subjects,
        extraction=extraction,
    )

    response_intent = mint_response_intent(
        original_question,
        knowledge_state=knowledge_state,
        speech=speech,
        extraction=extraction,
        intent=intent_dict,
    )

    bundle = ControlPlaneBundle(
        original_question=original_question,
        knowledge_state=knowledge_state,
        context_answers=ctx,
        speech=speech,
        retrieval_plan=plan,
        response_intent=response_intent,
    )
    # I33 telemetry only — does not alter the published bundle
    try:
        from investment_engine.architecture_canaries import observe_control_plane_canaries

        observe_control_plane_canaries(bundle, question=original_question)
    except Exception:
        pass
    return bundle
