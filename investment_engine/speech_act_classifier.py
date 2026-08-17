"""SpeechActClassifier — sole production writer of speech_act (Architecture §3.3, §5).

Runs ONLY after Clarification READY and BEFORE RetrievalPlanner (§2, §9, I09).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List, Optional, Sequence

if TYPE_CHECKING:
    from investment_engine.legal_clarification import KnowledgeState

SpeechAct = str  # yes_no | obligation | advantages | procedure | comparison | factual | eligibility

# Note: do NOT match "qu'est-ce que" / "qu'est ce que" — that is definition form.
# Negative lookbehind excludes the "est-ce que" substring after "qu'".
_YES_NO_RE = re.compile(
    r"\bpuis[- ]?je\b|"
    r"\bpeut[- ]?(?:on|il|elle)\b|"
    r"\bpeuvent[- ]?(?:ils|elles)\b|"
    r"\bai[- ]?je\s+(?:le\s+)?droit\b|"
    r"(?<!qu['’])\best[- ]?ce\s+(?:que|possible)\b|"
    # After accent-stripping, « autorisée » → « autorisee » (optional 2nd e).
    r"\best[- ]?(?:il|elle)\s+(?:possible|autoris[ée]e?|permis[e]?)\b|"
    r"\bsont[- ]?(?:ils|elles)\s+(?:autoris[ée]e?s|permis[es]?|possibles?)\b|"
    r"\bsuis[- ]?je\s+(?:autorise|eligible|en\s+droit)\b",
    re.I,
)
_DEFINITION_FORM_RE = re.compile(
    r"\bqu['’]est[- ]?ce\s+qu['’]?(?:un|une|des|le|la|les|l)\b|"
    r"\bqu['’]est[- ]?ce\s+que\b|"
    r"\bce\s+qu['’]est\b|"
    r"\bc['’]est\s+quoi\b|"
    r"\bque\s+signifie\b|"
    r"\bque\s+veut\s+dire\b|"
    r"\bd[ée]finition\b|"
    r"\bd[ée]finis(?:sez)?\b|"
    r"\bdonn(?:e|ez)(?:[- ]moi)?\s+(?:la\s+)?d[ée]finition\b|"
    r"\bexpliqu(?:e|er|ez)(?:[- ]moi)?\b|"
    r"\bm['’]expliqu(?:e|er)\b|"
    r"\bpr[ée]cis(?:e|er|ez)?\b",
    re.I,
)
# Form-based duty questions — bare noun "obligation" is NOT enough (definition collision).
_OBLIGATION_RE = re.compile(
    r"\bdois[- ]?je\b|\bfaut[- ]?il\b|\bsuis[- ]?je\s+tenu\b|"
    r"\best[- ]?ce\s+obligatoire\b|"
    r"\bai[- ]?je\s+l['’]?obligation\b|"
    r"\by\s+a[- ]?t[- ]?il\s+(?:une\s+)?obligation\b",
    re.I,
)
_ADVANTAGES_RE = re.compile(
    r"\bquels?\s+(?:sont\s+(?:les|mes|vos)\s+)?(?:avantages?|primes?|aides?|incitations?|"
    r"dispositifs?|benefices?\s+fiscaux)\b|"
    r"\b(?:mes|vos|les)\s+avantages?\b|"
    r"\bavantages?\s+(?:fiscaux|juridiques|tre)\b",
    re.I,
)
_COMPARISON_RE = re.compile(
    r"\bcompar\w*\b|\bdifference\b|\bversus\b|\bvs\.?\b|\bpar\s+rapport\b",
    re.I,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass(frozen=True)
class SpeechActResult:
    """Authoritative speech_act for one answer turn (§4.3)."""

    speech_act: SpeechAct
    speech_act_confidence: float
    secondary_acts: tuple = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "speech_act": self.speech_act,
            "speech_act_confidence": self.speech_act_confidence,
            "secondary_acts": list(self.secondary_acts),
        }


def classify_speech_act(
    original_question: str,
    knowledge_state: Optional["KnowledgeState"] = None,
    *,
    context_answers: Optional[dict] = None,
) -> SpeechActResult:
    """Sole production classifier for speech_act.

    Inputs: original_question + KnowledgeState (never debug_paraphrase / derived search).
    """
    del context_answers  # reserved; must not drive speech_act over original form
    q = original_question or ""
    n = _normalize(q)
    secondary: List[str] = []

    # Comparison form first (typed plan path)
    from investment_engine.comparison_request import detect_comparison_request

    comparison = detect_comparison_request(q)
    if comparison is not None and getattr(comparison, "comparison_mode", False):
        return SpeechActResult(
            speech_act="comparison",
            speech_act_confidence=0.95,
            secondary_acts=tuple(secondary),
        )

    # Dual-subject legal comparison (A vs B) — KnowledgeState or question form
    if knowledge_state is not None and getattr(knowledge_state, "comparison_mode", None):
        return SpeechActResult(
            speech_act="comparison",
            speech_act_confidence=0.95,
            secondary_acts=tuple(secondary),
        )
    from knowledge.comparison_extraction import extract_dual_comparison_subjects

    if extract_dual_comparison_subjects(q) is not None:
        return SpeechActResult(
            speech_act="comparison",
            speech_act_confidence=0.92,
            secondary_acts=tuple(secondary),
        )

    if _COMPARISON_RE.search(n):
        secondary.append("comparison")

    # Procedure form (existing detector — single gate consumer of form)
    from investment_engine.response_intent import is_procedure_form_question

    if is_procedure_form_question(q):
        act = "procedure"
        conf = 0.92
        if _YES_NO_RE.search(n):
            secondary.append("yes_no")
        if _ADVANTAGES_RE.search(n):
            secondary.append("advantages")
        return SpeechActResult(
            speech_act=act,
            speech_act_confidence=conf,
            secondary_acts=tuple(secondary),
        )

    # Definition form before obligation / yes_no — "qu'est-ce qu'une obligation"
    if _DEFINITION_FORM_RE.search(n):
        return SpeechActResult(
            speech_act="factual",
            speech_act_confidence=0.9,
            secondary_acts=tuple(secondary),
        )

    if _OBLIGATION_RE.search(n):
        return SpeechActResult(
            speech_act="obligation",
            speech_act_confidence=0.9,
            secondary_acts=tuple(secondary),
        )

    if _YES_NO_RE.search(n):
        # Eligibility / permission — map to yes_no (presentation) with eligibility hint
        secondary.append("eligibility")
        return SpeechActResult(
            speech_act="yes_no",
            speech_act_confidence=0.9,
            secondary_acts=tuple(secondary),
        )

    if _ADVANTAGES_RE.search(n):
        return SpeechActResult(
            speech_act="advantages",
            speech_act_confidence=0.88,
            secondary_acts=tuple(secondary),
        )

    # State soft hint only when form is ambiguous
    objet = None
    if knowledge_state is not None:
        objet = getattr(knowledge_state, "legal_object", None) or getattr(
            knowledge_state, "objet_demande", None
        )
    if objet in ("fiscal", "avantages") and not secondary:
        return SpeechActResult(
            speech_act="advantages",
            speech_act_confidence=0.55,
            secondary_acts=tuple(secondary),
        )

    return SpeechActResult(
        speech_act="factual",
        speech_act_confidence=0.6,
        secondary_acts=tuple(secondary),
    )


def speech_act_confidence_is_low(
    result: SpeechActResult,
    *,
    threshold: float = 0.7,
) -> bool:
    return float(result.speech_act_confidence) < threshold
