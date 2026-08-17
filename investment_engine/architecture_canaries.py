"""Production architecture canaries (I33).

Lightweight telemetry only — never changes control-plane decisions,
routing, retrieval, or rendering.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

_log = logging.getLogger(__name__)

# Ring buffer of recent turn metrics (production telemetry, no I/O deps)
_RECENT_METRICS: List["CanaryMetrics"] = []
_MAX_RECENT = 256


@dataclass(frozen=True)
class CanaryMetrics:
    """Immutable canary snapshot for one answer turn or golden ask."""

    speech_act_match: bool
    renderer_family_match: bool
    classifier_speech_act: str = ""
    plan_speech_act: str = ""
    intent_speech_act: str = ""
    expected_renderer_family: str = ""
    selected_renderer: str = ""
    selected_renderer_family: str = ""
    is_fallback_renderer: bool = False
    question: str = ""
    golden_id: str = ""


@dataclass(frozen=True)
class GoldenAsk:
    """Curated ask used before full traffic (I33)."""

    golden_id: str
    question: str
    expected_speech_act: str
    expected_renderer_family: str
    guidance_answers: Dict[str, str] = field(default_factory=dict)


# Minimal golden set — permission object must stay yes_no, not avantages
GOLDEN_ASKS: Sequence[GoldenAsk] = (
    GoldenAsk(
        golden_id="compte_devises_yes_no",
        question=(
            "En tant que Tunisien résidant à l'étranger, "
            "puis-je ouvrir un compte en devises en Tunisie ?"
        ),
        expected_speech_act="yes_no",
        expected_renderer_family="yes_no",
    ),
)


def renderer_family(renderer_name: str) -> str:
    """Map a concrete renderer name to its ResponseIntent family."""
    name = (renderer_name or "").strip()
    if not name:
        return ""
    if name == "knowledge_renderer":
        return "knowledge"
    if "procedure" in name or name.endswith("steps_renderer"):
        return "steps"
    if "yes_no" in name:
        return "yes_no"
    if "comparison" in name or name.startswith("table") or "table_" in name:
        return "table"
    if "score" in name or "recommendation" in name or "investment" in name:
        return "score_analysis"
    if "rubric" in name:
        return "rubrics"
    if "bullet" in name or "condition" in name:
        return "bullets"
    if "paragraph" in name or "definition" in name:
        return "paragraph"
    # Fall back: strip trailing _renderer
    if name.endswith("_renderer"):
        return name[: -len("_renderer")]
    return name


def measure_speech_act_match(
    *,
    classifier_speech_act: str,
    plan_speech_act: str,
    intent_speech_act: str,
) -> bool:
    """True when SpeechActClassifier output equals all propagated copies."""
    c = (classifier_speech_act or "").strip()
    p = (plan_speech_act or "").strip()
    i = (intent_speech_act or "").strip()
    return bool(c) and c == p == i


def measure_renderer_family_match(
    *,
    intent_renderer: str,
    selected_renderer: str,
    is_fallback: bool = False,
) -> bool:
    """True when Dispatcher selection belongs to ResponseIntent renderer family.

    Fallback to knowledge_renderer counts as a family mismatch when the Intent
    requested a specialized family — useful telemetry before full traffic.
    """
    del is_fallback  # recorded separately; family compare is authoritative
    expected = renderer_family(intent_renderer)
    selected = renderer_family(selected_renderer)
    if not expected:
        return False
    return expected == selected


def record_canary_metrics(metrics: CanaryMetrics) -> CanaryMetrics:
    """Append metrics for production telemetry (no behavior change)."""
    _RECENT_METRICS.append(metrics)
    if len(_RECENT_METRICS) > _MAX_RECENT:
        del _RECENT_METRICS[: len(_RECENT_METRICS) - _MAX_RECENT]
    _log.info(
        "architecture_canary speech_act_match=%s renderer_family_match=%s "
        "classifier=%s selected_renderer=%s golden_id=%s",
        metrics.speech_act_match,
        metrics.renderer_family_match,
        metrics.classifier_speech_act,
        metrics.selected_renderer,
        metrics.golden_id or "-",
    )
    return metrics


def recent_canary_metrics() -> List[Dict[str, Any]]:
    """Return recent metrics as plain dicts (ops / tests)."""
    return [asdict(m) for m in _RECENT_METRICS]


def clear_canary_metrics() -> None:
    """Test helper — clears the in-memory ring buffer."""
    _RECENT_METRICS.clear()


def observe_control_plane_canaries(
    bundle: Any,
    *,
    question: str = "",
) -> CanaryMetrics:
    """Record speech_act_match for a published ControlPlaneBundle (I33)."""
    speech = getattr(bundle, "speech", None)
    plan = getattr(bundle, "retrieval_plan", None)
    intent = getattr(bundle, "response_intent", None)
    classifier_act = str(getattr(speech, "speech_act", "") or "")
    plan_act = str(getattr(plan, "speech_act", "") or "")
    intent_act = str(getattr(intent, "speech_act", "") or "")
    intent_renderer = str(getattr(intent, "renderer", "") or "")
    metrics = CanaryMetrics(
        speech_act_match=measure_speech_act_match(
            classifier_speech_act=classifier_act,
            plan_speech_act=plan_act,
            intent_speech_act=intent_act,
        ),
        # Renderer selection happens later at Dispatcher — unknown yet
        renderer_family_match=True,
        classifier_speech_act=classifier_act,
        plan_speech_act=plan_act,
        intent_speech_act=intent_act,
        expected_renderer_family=renderer_family(intent_renderer),
        selected_renderer="",
        selected_renderer_family="",
        question=question or str(getattr(bundle, "original_question", "") or ""),
    )
    return record_canary_metrics(metrics)


def observe_dispatcher_canaries(
    *,
    response_intent: Any,
    selected_renderer: str,
    is_fallback: bool = False,
    classifier_speech_act: str = "",
    plan_speech_act: str = "",
    question: str = "",
) -> CanaryMetrics:
    """Record renderer_family_match after Dispatcher.select (I33)."""
    intent_act = str(getattr(response_intent, "speech_act", "") or "")
    intent_renderer = str(getattr(response_intent, "renderer", "") or "")
    family_match = measure_renderer_family_match(
        intent_renderer=intent_renderer,
        selected_renderer=selected_renderer,
        is_fallback=is_fallback,
    )
    speech_match = True
    if classifier_speech_act or plan_speech_act:
        speech_match = measure_speech_act_match(
            classifier_speech_act=classifier_speech_act or intent_act,
            plan_speech_act=plan_speech_act or intent_act,
            intent_speech_act=intent_act,
        )
    metrics = CanaryMetrics(
        speech_act_match=speech_match,
        renderer_family_match=family_match,
        classifier_speech_act=classifier_speech_act or intent_act,
        plan_speech_act=plan_speech_act or intent_act,
        intent_speech_act=intent_act,
        expected_renderer_family=renderer_family(intent_renderer),
        selected_renderer=selected_renderer,
        selected_renderer_family=renderer_family(selected_renderer),
        is_fallback_renderer=bool(is_fallback),
        question=question,
    )
    return record_canary_metrics(metrics)


def evaluate_golden_asks(
    asks: Optional[Sequence[GoldenAsk]] = None,
) -> List[CanaryMetrics]:
    """Run curated golden asks and measure canary metrics (pre-traffic).

    Does not answer the user; builds ControlPlane only and compares Intent
    renderer family / speech_act against golden expectations.
    """
    from investment_engine.control_plane import prepare_control_plane
    from investment_engine.legal_clarification import analyze_question

    results: List[CanaryMetrics] = []
    for ask in asks or GOLDEN_ASKS:
        analysis = analyze_question(ask.question, dict(ask.guidance_answers))
        bundle = prepare_control_plane(
            ask.question,
            analysis.knowledge_state,
            dict(ask.guidance_answers),
        )
        classifier_act = bundle.speech.speech_act
        plan_act = bundle.retrieval_plan.speech_act
        intent_act = bundle.response_intent.speech_act
        intent_renderer = bundle.response_intent.renderer
        expected_family = ask.expected_renderer_family
        actual_family = renderer_family(intent_renderer)
        metrics = CanaryMetrics(
            speech_act_match=(
                measure_speech_act_match(
                    classifier_speech_act=classifier_act,
                    plan_speech_act=plan_act,
                    intent_speech_act=intent_act,
                )
                and classifier_act == ask.expected_speech_act
            ),
            renderer_family_match=actual_family == expected_family,
            classifier_speech_act=classifier_act,
            plan_speech_act=plan_act,
            intent_speech_act=intent_act,
            expected_renderer_family=expected_family,
            selected_renderer=intent_renderer,
            selected_renderer_family=actual_family,
            question=ask.question,
            golden_id=ask.golden_id,
        )
        results.append(record_canary_metrics(metrics))
    return results


__all__ = [
    "CanaryMetrics",
    "GOLDEN_ASKS",
    "GoldenAsk",
    "clear_canary_metrics",
    "evaluate_golden_asks",
    "measure_renderer_family_match",
    "measure_speech_act_match",
    "observe_control_plane_canaries",
    "observe_dispatcher_canaries",
    "recent_canary_metrics",
    "renderer_family",
]
