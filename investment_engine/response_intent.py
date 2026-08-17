"""Intention de réponse unifiée — fusion mode pipeline, type de question et profil personne.

Le format de réponse est fixé en amont (table, rubriques, étapes, etc.) ;
le SLM reste hors chemin critique ou slot-filler optionnel.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional, Tuple

from investment_engine.query_extraction import InvestmentExtraction, QuestionMode

ResponseFormat = Literal[
    "table",
    "steps",
    "bullets",
    "rubrics",
    "score_analysis",
    "paragraph",
    "yes_no",
]

UnifiedIntent = Literal[
    "comparison",
    "advantages",
    "conditions",
    "restrictions",
    "definition",
    "procedure",
    "article_lookup",
    "recommendation",
    "investment_viability",
    "factual",
]

_ELIGIBILITY_RE = re.compile(
    r"\bpuis[- ]?je\b|"
    r"\bpeut[- ]?(?:on|il|elle)\b|"
    r"\bpeuvent[- ]?(?:ils|elles)\b|"
    r"\bai[- ]?je\s+(?:le\s+)?droit\b|"
    r"(?<!qu['’])\best[- ]?ce\s+(?:que|possible)\b|"
    r"\best[- ]?(?:il|elle)\s+(?:possible|autoris[ée]e?|permis[e]?)\b|"
    r"\bsont[- ]?(?:ils|elles)\s+(?:autoris[ée]e?s|permis[es]?|possibles?)\b",
    re.I,
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


@dataclass(frozen=True)
class ResponseIntent:
    """Intention unique avant synthèse / SLM. Immutable after mint (§3.5, §9)."""

    unified_intent: UnifiedIntent
    response_format: ResponseFormat
    question_type: str
    pipeline_mode: str
    person_type: str
    person_intent: str
    renderer: str
    speech_act: str = ""
    speech_act_confidence: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "unified_intent": self.unified_intent,
            "response_format": self.response_format,
            "question_type": self.question_type,
            "pipeline_mode": self.pipeline_mode,
            "person_type": self.person_type,
            "person_intent": self.person_intent,
            "renderer": self.renderer,
            "speech_act": self.speech_act,
            "speech_act_confidence": self.speech_act_confidence,
        }


# Renderer neutre par format — ne doit jamais forcer une famille métier.
RENDERER_BY_FORMAT: Dict[ResponseFormat, str] = {
    "table": "table_comparison_renderer",
    "rubrics": "paragraph_renderer",
    "steps": "procedure_steps_renderer",
    "bullets": "conditions_bullets_renderer",
    "score_analysis": "paragraph_renderer",
    "paragraph": "paragraph_renderer",
    "yes_no": "paragraph_renderer",
}

RENDERER_OVERRIDES: Dict[tuple, str] = {
    ("table", "compare_governorates"): "governorate_comparison_renderer",
    ("table", "compare_legal"): "dual_comparison_renderer",
    ("table", "exchange_general"): "exchange_dual_comparison_renderer",
    ("yes_no", "exchange_general"): "exchange_yes_no_renderer",
    ("steps", "exchange_general"): "exchange_steps_renderer",
    ("paragraph", "exchange_general"): "exchange_definition_renderer",
    # Focused exchange asks may still surface as rubrics/bullets from residual
    # multi-topic wording — keep them in the exchange renderer family.
    ("rubrics", "exchange_general"): "exchange_definition_renderer",
    ("bullets", "exchange_general"): "exchange_definition_renderer",
    ("score_analysis", "recommend_city"): "city_recommendation_renderer",
    ("score_analysis", "recommend_location"): "location_recommendation_renderer",
    ("score_analysis", "investment_project"): "investment_structured_report_renderer",
    # Name must contain yes_no for format-family telemetry / campagne checks.
    ("yes_no", "investment_project"): "investment_yes_no_renderer",
    ("rubrics", "investment_project"): "investment_structured_report_renderer",
    ("rubrics", "finance_general"): "prepare_finance_answer",
    ("bullets", "finance_general"): "prepare_finance_answer",
    ("paragraph", "finance_general"): "prepare_finance_answer",
    ("yes_no", "finance_general"): "finance_yes_no_renderer",
}

PIPELINE_DEFAULT_RENDERERS: Dict[str, Dict[ResponseFormat, str]] = {
    "finance_general": {
        "table": "table_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "prepare_finance_answer",
        "rubrics": "prepare_finance_answer",
        "score_analysis": "paragraph_renderer",
        "paragraph": "prepare_finance_answer",
        "yes_no": "finance_yes_no_renderer",
    },
    "exchange_general": {
        "table": "exchange_dual_comparison_renderer",
        "steps": "exchange_steps_renderer",
        "bullets": "exchange_definition_renderer",
        "rubrics": "exchange_definition_renderer",
        "score_analysis": "paragraph_renderer",
        "paragraph": "exchange_definition_renderer",
        "yes_no": "exchange_yes_no_renderer",
    },
    "investment_project": {
        "table": "table_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "conditions_bullets_renderer",
        "rubrics": "investment_structured_report_renderer",
        "score_analysis": "investment_structured_report_renderer",
        "paragraph": "paragraph_renderer",
        "yes_no": "investment_yes_no_renderer",
    },
    "recommend_city": {
        "table": "table_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "conditions_bullets_renderer",
        "rubrics": "paragraph_renderer",
        "score_analysis": "city_recommendation_renderer",
        "paragraph": "paragraph_renderer",
        "yes_no": "paragraph_renderer",
    },
    "recommend_location": {
        "table": "table_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "conditions_bullets_renderer",
        "rubrics": "paragraph_renderer",
        "score_analysis": "location_recommendation_renderer",
        "paragraph": "paragraph_renderer",
        "yes_no": "paragraph_renderer",
    },
    "compare_governorates": {
        "table": "governorate_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "conditions_bullets_renderer",
        "rubrics": "paragraph_renderer",
        "score_analysis": "paragraph_renderer",
        "paragraph": "paragraph_renderer",
        "yes_no": "paragraph_renderer",
    },
    "compare_legal": {
        "table": "dual_comparison_renderer",
        "steps": "procedure_steps_renderer",
        "bullets": "conditions_bullets_renderer",
        "rubrics": "paragraph_renderer",
        "score_analysis": "paragraph_renderer",
        "paragraph": "paragraph_renderer",
        "yes_no": "paragraph_renderer",
    },
}

# Parallel to RetrievalPlanner._OBJET_TO_CADRE — maps clarification SoT → pipeline_mode.
_OBJET_TO_PIPELINE_MODE: Dict[str, str] = {
    "compte_devises": "exchange_general",
    "change": "exchange_general",
    "importation": "exchange_general",
    "business_fiscal": "finance_general",
    "fiscal": "finance_general",
    "revenu": "finance_general",
    "tva": "finance_general",
    "exoneration": "finance_general",
    "investissement": "finance_general",
    "prime": "finance_general",
    "douane": "finance_general",
    "avantages": "finance_general",
}

_EXCHANGE_PIPELINE_OBJETS = frozenset({"compte_devises", "change", "importation"})


def _legal_object_from_state(knowledge_state: Any) -> Optional[str]:
    if knowledge_state is None:
        return None
    return (
        getattr(knowledge_state, "legal_object", None)
        or getattr(knowledge_state, "objet_demande", None)
    )


def _pipeline_mode_from_legal_object(legal_object: Optional[str]) -> Optional[str]:
    if not legal_object:
        return None
    return _OBJET_TO_PIPELINE_MODE.get(str(legal_object))


def _resolve_pipeline_mode(
    extraction: Optional[InvestmentExtraction],
    knowledge_state: Any,
    intent: Dict[str, Any],
) -> Tuple[str, bool]:
    """Return (pipeline_mode, used_legal_object_override).

    Specialized mono extractions keep extraction.mode. Otherwise an explicit
    KnowledgeState.legal_object (clarification SoT) outranks extraction.mode.
    """
    from investment_engine.query_extraction import is_specialized_mono_extraction

    if is_specialized_mono_extraction(extraction):
        mode = (
            extraction.mode
            if extraction is not None
            else intent.get("pipeline_mode", "finance_general")
        )
        return str(mode), False

    mapped = _pipeline_mode_from_legal_object(_legal_object_from_state(knowledge_state))
    if mapped:
        return mapped, True

    if extraction is not None:
        return str(extraction.mode), False
    return str(intent.get("pipeline_mode", "finance_general")), False

FORMAT_SLM_HINT: Dict[ResponseFormat, str] = {
    "table": (
        "Format imposé : tableau Markdown (| Critère | … |). "
        "Une ligne par point documenté dans les textes."
    ),
    "steps": (
        "Format imposé : étapes numérotées (1., 2., 3.). "
        "Une étape = une action ou condition explicite dans les textes."
    ),
    "bullets": (
        "Format imposé : liste à puces concise. "
        "Pas de paragraphe long."
    ),
    "rubrics": (
        "Format imposé : rubriques avec titres en gras "
        "(ex. **Avantages fiscaux**, **Primes et aides**) et listes à puces."
    ),
    "score_analysis": (
        "Format imposé : synthèse structurée avec score / décision / risques "
        "si le contexte le permet."
    ),
    "paragraph": (
        "Format imposé : 1 à 3 paragraphes courts, sans inventer de faits."
    ),
    "yes_no": (
        "Format imposé : réponse courte (Oui / Non / Incertain), puis explication, "
        "conditions et procédure si les textes le permettent."
    ),
}


_PROCEDURE_RE = re.compile(
    r"(?:"
    # Forme procédurale explicite
    r"\bprocedure\b|\bdemarches?\b|\bformalites?\b|\betapes?\b|\bpipeline\b|\bworkflow\b|"
    r"\bmarche\s+a\s+suivre\b|"
    r"\bordre\s+chronologique\b|\bdans\s+quel\s+ordre\b|"
    # « Comment … » procédural = comment + verbe d'action (pas « comment la loi … »)
    r"\bcomment\s+(?:faire|obtenir|benefic\w*|creer|importer|ouvrir|declarer|"
    r"transfer\w*|demander|proceder|investir|effectuer|deposer|exporterer|"
    r"acceder|soumettre|remplir|constituer|enregistrer|realiser|mettre|rapatrier)\b|"
    # « Expliquer comment X peut/pour + action » (how-to paraphrasé, pas définition)
    r"\b(?:expliqu(?:e|er|ez)(?:[- ]moi)?|m['’]expliqu(?:e|er))\s+comment\s+"
    r".{0,80}\b(?:peut|peuvent|pour)\s+"
    r"(?:faire|obtenir|benefic\w*|creer|ouvrir|transfer\w*|investir|effectuer|"
    r"deposer|rapatrier|proceder|demander)\b|"
    # « Comment un/une … peut + action »
    r"\bcomment\s+(?:un|une|le|la|l['’])(?:[\w'-]+\s+){0,8}"
    r"(?:peut|peuvent)\s+"
    r"(?:faire|obtenir|benefic\w*|creer|ouvrir|transfer\w*|investir|effectuer|"
    r"deposer|rapatrier|proceder|demander)\b|"
    # Formulations « quelles démarches / étapes »
    r"\bquelles?\s+(?:sont\s+les\s+)?(?:demarches|etapes|formalites|procedures)\b|"
    r"\bpresente(?:r)?\s+(?:la\s+)?(?:procedure|reponse|demarches|etapes).{0,40}pipeline\b|"
    r"\bsous\s+forme\s+d['']?un\s+pipeline\b|"
    r"\bou\s+dois[- ]je\b|"
    # Action administrative / régulation de transfert / rapatriement / règles de change
    r"\b(?:transfer\w*|rapatri\w*)\s+(?:des?|les?|ses?|de)?\s*(?:benefices?|fonds?|recettes?|capitaux|devises?)\b|"
    r"\bquelles?\s+(?:regles|conditions|obligations)\s+.*?\b(?:transfer\w*|rapatri\w*|change)\b|"
    r"\b(?:souhaite|veut|cherche)\s+(?:les\s+|des?\s+)?(?:transferer|rapatrier)\b"
    r")",
    re.I,
)

_ENUMERATE_INCENTIVES_RE = re.compile(
    r"\b(?:"
    r"quels?\s+types?|quelles?\s+categories?|"
    r"quels?\s+(?:avantages?|dispositifs?|incitations?|primes?|aides?)"
    r")\b",
    re.I,
)


def _is_eligibility_question(question: str) -> bool:
    return bool(_ELIGIBILITY_RE.search(_normalize(question)))


def is_procedure_form_question(question: str) -> bool:
    """True si la FORME de la question est procédurale (prioritaire sur le sujet).

    « Comment » seul ne suffit pas : il faut un verbe d'action
    (ouvrir, effectuer, bénéficier, …). Les formulations analytiques du type
    « Comment la loi … traite-t-elle … » ne matchent pas.
    """
    return bool(_PROCEDURE_RE.search(_normalize(question or "")))


def _detect_procedure_intent(question: str) -> bool:
    return is_procedure_form_question(question)


def _resolve_unified_intent(
    question: str,
    question_type: str,
    pipeline_mode: str,
    person_intent: str,
    intent: Dict[str, Any],
) -> UnifiedIntent:
    # --- Forme d'abord (comparaison / procédure) avant le sujet ---
    if pipeline_mode in ("compare_governorates", "compare_legal"):
        return "comparison"
    if intent.get("exchange_status_comparison") or intent.get("dual_comparison_subjects"):
        return "comparison"
    if person_intent == "comparison" or question_type == "comparison" or intent.get("is_comparison"):
        return "comparison"

    if (
        is_procedure_form_question(question)
        or person_intent == "procedure"
        or question_type == "procedure"
    ):
        return "procedure"

    from knowledge.cumulative_benefits import is_cumulative_benefits_question

    if is_cumulative_benefits_question(question) or intent.get("is_cumulative_benefits"):
        return "advantages"
    if pipeline_mode in ("recommend_city", "recommend_location"):
        return "recommendation"
    if pipeline_mode == "investment_project":
        return "investment_viability"
    from knowledge.incentive_loss_retrieval import is_incentive_loss_question

    if is_incentive_loss_question(question):
        return "restrictions"
    if (
        _ENUMERATE_INCENTIVES_RE.search(_normalize(question))
        or person_intent == "advantages"
        or question_type == "advantages"
    ):
        return "advantages"
    if question_type == "conditions" or person_intent == "conditions":
        return "conditions"
    if question_type == "definition":
        return "definition"
    if question_type == "article_lookup":
        return "article_lookup"
    return "factual"


def _resolve_response_format(
    unified: UnifiedIntent,
    pipeline_mode: str,
    question: str = "",
) -> ResponseFormat:
    if unified == "comparison":
        return "table"
    if unified == "procedure":
        return "steps"
    if unified == "definition":
        return "paragraph"
    if _is_eligibility_question(question) and unified not in (
        "comparison",
        "procedure",
        "definition",
        "advantages",
    ):
        if not _ENUMERATE_INCENTIVES_RE.search(_normalize(question)):
            if not re.search(r"quels?\s+avantages?", _normalize(question)):
                return "yes_no"
    if pipeline_mode in ("compare_governorates", "compare_legal"):
        return "table"
    if pipeline_mode in ("recommend_city", "recommend_location", "investment_project"):
        return "score_analysis"
    mapping: Dict[UnifiedIntent, ResponseFormat] = {
        "comparison": "table",
        "advantages": "rubrics",
        "procedure": "steps",
        "conditions": "bullets",
        "restrictions": "bullets",
        "definition": "paragraph",
        "article_lookup": "paragraph",
        "recommendation": "score_analysis",
        "investment_viability": "score_analysis",
        "factual": "paragraph",
    }
    return mapping.get(unified, "paragraph")


def _resolve_renderer(
    response_format: ResponseFormat,
    pipeline_mode: str,
    intent: Optional[Dict[str, Any]] = None,
) -> str:
    if response_format == "table" and pipeline_mode == "exchange_general":
        if (intent or {}).get("exchange_status_comparison"):
            return "exchange_status_comparison_renderer"
        return "exchange_dual_comparison_renderer"
    key = (response_format, pipeline_mode)
    if key in RENDERER_OVERRIDES:
        return RENDERER_OVERRIDES[key]
    pipeline_defaults = PIPELINE_DEFAULT_RENDERERS.get(pipeline_mode)
    if pipeline_defaults and response_format in pipeline_defaults:
        return pipeline_defaults[response_format]
    return RENDERER_BY_FORMAT.get(response_format, "paragraph_renderer")


def resolve_response_intent(
    question: str,
    extraction: Optional[InvestmentExtraction] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> ResponseIntent:
    """Legacy entry — prefers mint_response_intent when speech_act is known.

    Production path: ``mint_response_intent`` (ResponseIntentEngine) after
    SpeechActClassifier. This function must NOT be used by Dispatcher to remint
    from derived_search_query (§3.12, I18).
    """
    return mint_response_intent(question, extraction=extraction, intent=intent)


def mint_response_intent(
    original_question: str,
    *,
    knowledge_state: Any = None,
    speech: Any = None,
    extraction: Optional[InvestmentExtraction] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> ResponseIntent:
    """ResponseIntentEngine — sole production mint (§3.5).

    Inputs: original_question + KnowledgeState + speech_act.
    Must not use debug_paraphrase or derived_search_query as authority.

    When KnowledgeState.legal_object is set (clarification SoT), it outranks
    extraction.mode for pipeline_mode — except specialized mono extractions.
    """
    from rag_context import detect_question_type
    from knowledge.person_type_extraction import extract_person_context

    intent = dict(intent or {})
    question = original_question or ""
    legal_object = _legal_object_from_state(knowledge_state)

    speech_act = ""
    speech_conf = 1.0
    if speech is not None:
        speech_act = str(getattr(speech, "speech_act", "") or "")
        speech_conf = float(
            getattr(speech, "speech_act_confidence", None)
            or 1.0
        )

    person_ctx = extract_person_context(question)
    question_type = intent.get("question_type") or detect_question_type(question, intent)
    pipeline_mode, used_legal_object = _resolve_pipeline_mode(
        extraction, knowledge_state, intent,
    )
    person_intent = str(intent.get("person_intent") or person_ctx.intent or "unknown")
    person_type = str(intent.get("person_type") or person_ctx.person_type or "unknown")

    # Align presentation with authoritative speech_act when provided
    if speech_act == "procedure":
        person_intent = "procedure"
        question_type = "procedure"
    elif speech_act == "comparison":
        person_intent = "comparison"
        question_type = "comparison"
    elif speech_act == "advantages":
        person_intent = "advantages"
        question_type = "advantages"
    elif speech_act in ("yes_no", "obligation", "eligibility"):
        # Keep form detectors; eligibility → yes_no format path
        pass
    elif is_procedure_form_question(question):
        person_intent = "procedure"

    unified = _resolve_unified_intent(
        question, question_type, pipeline_mode, person_intent, intent,
    )
    if speech_act == "procedure":
        unified = "procedure"
        question_type = "procedure"
    elif speech_act == "comparison":
        unified = "comparison"
    elif speech_act == "advantages" and unified not in ("procedure", "comparison", "definition"):
        unified = "advantages"
    elif speech_act in ("yes_no", "eligibility") and unified not in (
        "procedure",
        "comparison",
        "definition",
        "article_lookup",
    ):
        # Interrogative possibility form beats subject keyword "avantages"
        if unified in ("advantages", "investment_viability"):
            unified = "factual"
        if question_type in ("advantages",):
            question_type = "yes_no"
        if unified == "factual" and speech_act == "obligation":
            unified = "conditions"

    # Explicit legal_object focus (e.g. compte_devises) must not reopen a fiscal
    # "avantages" presentation from residual multi-topic wording in the original ask.
    focus_exchange = (
        used_legal_object
        and pipeline_mode == "exchange_general"
        and (legal_object in _EXCHANGE_PIPELINE_OBJETS)
    )
    if focus_exchange and speech_act in ("yes_no", "eligibility", "obligation"):
        if unified == "advantages":
            unified = "conditions" if speech_act == "obligation" else "factual"
        if question_type == "advantages":
            question_type = speech_act if speech_act != "eligibility" else "yes_no"

    if unified == "procedure":
        question_type = "procedure"
    response_format = _resolve_response_format(unified, pipeline_mode, question)
    # Definition (and article lookup) must keep paragraph presentation.
    # speech_act yes_no must NOT overwrite — "qu'est-ce que …" can false-trigger
    # eligibility/yes_no regexes via the "est-ce que" substring.
    if unified in ("definition", "article_lookup") or question_type == "definition":
        response_format = "paragraph"
        if unified != "definition" and question_type == "definition":
            unified = "definition"
    elif speech_act in ("yes_no", "eligibility") and response_format not in ("table", "steps"):
        # Interrogative possibility form wins; keep list-style "quels avantages" as rubrics
        if not _ENUMERATE_INCENTIVES_RE.search(_normalize(question)) and not re.search(
            r"\bquels?\s+(?:sont\s+(?:les\s+)?)?avantages?\b",
            _normalize(question),
        ):
            response_format = "yes_no"
    renderer = _resolve_renderer(response_format, pipeline_mode, intent)

    return ResponseIntent(
        unified_intent=unified,
        response_format=response_format,
        question_type=question_type,
        pipeline_mode=pipeline_mode,
        person_type=person_type,
        person_intent=person_intent,
        renderer=renderer,
        speech_act=speech_act,
        speech_act_confidence=speech_conf,
    )


def apply_response_intent(intent: Dict[str, Any], response_intent: ResponseIntent) -> Dict[str, Any]:
    """Enrichit le dict intent retrieval avec l'intention de réponse unifiée."""
    intent = dict(intent)
    intent.update(response_intent.to_dict())
    intent["response_format"] = response_intent.response_format
    intent["unified_intent"] = response_intent.unified_intent
    intent["renderer"] = response_intent.renderer
    intent["pipeline_mode"] = response_intent.pipeline_mode
    return intent


def slm_format_instruction(response_format: ResponseFormat) -> str:
    """Consigne format pour slot-filler SLM optionnel."""
    return FORMAT_SLM_HINT.get(response_format, FORMAT_SLM_HINT["paragraph"])
