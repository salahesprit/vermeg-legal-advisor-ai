"""Prompts SLM — réponse juriste tunisien (contexte RAG strict)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from investment_engine.compact_report import LegalFacts, extract_legal_facts
from investment_engine.agents.base import KnowledgeGraph
from investment_engine.geo_brief import GeographicBrief
from investment_engine.investment_report import build_final_report
from investment_engine.legal_system_prompt import (
    CLARIFICATION_COMPLETE_INSTRUCTION,
    INVESTMENT_SYSTEM_PROMPT,
    SLM_EXCHANGE_PROMPT,
    SLM_EXCHANGE_RESPONSE_INSTRUCTION,
    SLM_FINANCE_PROMPT,
    SLM_INVESTMENT_PROMPT,
    SLM_INVESTMENT_RESPONSE_INSTRUCTION,
    SLM_USER_RESPONSE_INSTRUCTION,
)
from investment_engine.query_extraction import InvestmentExtraction, QuestionMode
from investment_engine.llm_context import build_legal_documents_context
from investment_engine.simple_user_context import (
    build_simple_investment_context,
    build_simple_legal_context,
)
from investment_engine.section_headers import SLM_SECTION_HEADER

# ---------------------------------------
# ###### reponse slm ##########
# ---------------------------------------

__all__ = [
    "SLM_FINANCE_PROMPT",
    "SLM_EXCHANGE_PROMPT",
    "SLM_INVESTMENT_PROMPT",
    "INVESTMENT_SYSTEM_PROMPT",
    "SLM_WRITER_SYSTEM_PROMPT",
    "build_slm_messages",
    "build_slm_writer_messages",
    "format_slm_section",
    "format_slm_debug_prompt",
    "build_investment_llm_messages",
    "build_investment_consulting_prompt",
    "build_prompt",
]

SLM_WRITER_SYSTEM_PROMPT = """
Tu es un rédacteur juridique tunisien.

Tu reçois un résumé structuré déjà préparé (pas le KnowledgeGraph complet).
Tu ne fais AUCUNE analyse : tu reformules uniquement ce résumé en français clair.
""" + CLARIFICATION_COMPLETE_INSTRUCTION + """
RÈGLES
1) N'invente rien.
2) Conserve toutes les sections I / II / III présentes.
3) Affiche le profil s'il existe, puis « En résumé », les sections, les interactions, les recommandations, puis la conclusion.
4) Ne jamais ajouter de section Sources.
5) Français uniquement (jamais « totally », etc.).
6) Conserve Nature / Bénéficiaires lorsqu'ils sont fournis.
7) Classe les avantages sous : Avantages fiscaux / Avantages douaniers / Avantages financiers.
8) N'écris jamais « Les avantages incluent » — utilise directement le titre de section puis des puces.
9) Les interactions doivent être reprises INTÉGRALEMENT, phrase complète terminée par un point. Ne jamais couper une phrase (ex. ne pas s'arrêter à « s'articulent »).
10) Conserve les blocs « Conditions générales » et « Exceptions » s'ils sont fournis.

FORMAT
- Markdown
- Commencer par `### Réponse`
"""


def _compact_fact(entry: Dict[str, Any]) -> Dict[str, Any]:
    label = (entry.get("label") or entry.get("text") or "").strip()
    if " : " in label:
        label = label.split(" : ", 1)[0].strip()
    desc = (entry.get("description") or "").strip()
    if not desc and " : " in (entry.get("text") or ""):
        desc = entry["text"].split(" : ", 1)[1].strip()
    out: Dict[str, Any] = {"label": label}
    if entry.get("nature"):
        out["nature"] = str(entry["nature"])[:80]
    if entry.get("beneficiaries"):
        out["beneficiaries"] = [str(b)[:80] for b in entry["beneficiaries"][:2]]
    if desc and desc.casefold() != label.casefold():
        out["description"] = desc[:180]
    sources = entry.get("sources") or []
    if sources:
        out["sources"] = sources[:2]
    conditions = entry.get("conditions") or []
    if conditions:
        out["conditions"] = [str(c)[:120] for c in conditions[:2]]
    exceptions = entry.get("exceptions") or []
    if exceptions:
        out["exceptions"] = [str(e)[:120] for e in exceptions[:2]]
    return out


def _compact_facts(items: List[Any], limit: int = 5) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in (items or [])[:limit]:
        if isinstance(item, dict):
            out.append(_compact_fact(item))
    return out


def build_slm_writer_messages(
    question: str,
    knowledge_graph: KnowledgeGraph,
    *,
    intent: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, Dict[str, Any]]:
    """Payload SLM allégé : résumé + sections compactes (évite dépassement contexte)."""
    import json

    kg = knowledge_graph.to_dict()

    sections: Dict[str, Any] = {}
    for view in kg.get("domain_views") or []:
        title = view.get("title") or view.get("domain") or "Domaine"
        block: Dict[str, Any] = {}
        for key in ("advantages", "obligations", "conditions", "restrictions", "loss_of_benefits"):
            compact = _compact_facts(view.get(key) or [], limit=4)
            if compact:
                block[key] = compact
        if not block:
            block["note"] = "Aucun fait distinct au-delà des avantages communs."
        sections[str(title)] = block

    payload = {
        "question": question,
        "person_profile": kg.get("person_profile") or [],
        "executive_summary": (kg.get("executive_summary") or [])[:8],
        "merged_advantages": _compact_facts(kg.get("merged_advantages") or [], limit=4),
        "sections": sections,
        "interactions": [
            x.get("description")
            for x in (kg.get("cross_links") or [])[:2]
            if x.get("description")
        ],
        "recommendations": (kg.get("recommendations") or kg.get("next_steps") or [])[:6],
        "conclusion": (kg.get("conclusion") or [])[:6],
    }

    system_prompt = SLM_WRITER_SYSTEM_PROMPT.strip()
    user_message = (
        "Reformule le résumé suivant en réponse juridique claire.\n"
        "IMPORTANT : recopie les interactions en phrases COMPLÈTES, sans troncature.\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n"
    )
    return system_prompt, user_message, payload


def _prompt_for_mode(mode: QuestionMode) -> str:
    if mode == "investment_project":
        return SLM_INVESTMENT_PROMPT
    if mode == "exchange_general":
        return SLM_EXCHANGE_PROMPT
    return SLM_FINANCE_PROMPT


def build_slm_messages(
    question: str,
    extraction: InvestmentExtraction,
    brief: Optional[GeographicBrief],
    articles: List[Dict[str, Any]],
    facts: Optional[LegalFacts] = None,
    structured: Optional[Dict[str, Any]] = None,
    *,
    exchange_focus: Optional[Any] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, Dict[str, Any]]:
    """Retourne (system_prompt, user_message, payload interne)."""
    mode = extraction.mode
    if mode == "compare_legal":
        mode = "finance_general"

    if mode == "exchange_general":
        facts = facts or extract_legal_facts(articles, domain="exchange")
    elif mode == "finance_general":
        facts = facts or extract_legal_facts(articles, domain="finance")
    elif mode == "investment_project":
        facts = facts or extract_legal_facts(articles, domain="investment")
    else:
        facts = facts or extract_legal_facts(articles)
    system = _prompt_for_mode(mode)  # type: ignore[arg-type]

    if mode == "finance_general":
        context = build_simple_legal_context(facts)
        payload: Dict[str, Any] = {"mode": "finance_general", "facts": facts.to_dict()}
    elif mode == "exchange_general":
        # Textes bruts par article — évite la fusion cross-sujets des faits agrégés
        context = build_legal_documents_context(articles)
        payload = {"mode": "exchange_general", "facts": facts.to_dict()}
    else:
        assert brief is not None
        structured = structured or build_final_report(extraction, brief, articles, facts)
        context = build_simple_investment_context(brief, facts, extraction)
        payload = structured

    response_instruction = (
        SLM_INVESTMENT_RESPONSE_INSTRUCTION
        if mode == "investment_project"
        else SLM_EXCHANGE_RESPONSE_INSTRUCTION
        if mode == "exchange_general"
        else SLM_USER_RESPONSE_INSTRUCTION
    )
    if mode == "investment_project":
        context_label = "Contexte structuré (géographie + extraits juridiques — seule source autorisée)"
    else:
        context_label = "Extraits juridiques récupérés (seule source autorisée — ne rien ajouter)"

    focus_block = ""
    if mode == "exchange_general" and exchange_focus is not None:
        from knowledge.exchange_question_focus import format_exchange_focus_block

        focus_block = f"{format_exchange_focus_block(exchange_focus, question=question)}\n"

    format_block = ""
    response_format = (intent or {}).get("response_format")
    if response_format:
        from investment_engine.response_intent import slm_format_instruction

        format_block = f"{slm_format_instruction(response_format)}\n\n"

    user_message = (
        f"Question :\n{question}\n\n"
        f"{focus_block}"
        f"{context_label} :\n"
        f"{context}\n\n"
        f"{format_block}"
        f"{response_instruction}"
    )
    payload["response_format"] = response_format
    if intent:
        payload["unified_intent"] = intent.get("unified_intent")
        payload["renderer"] = intent.get("renderer")
    return system, user_message, payload


def format_slm_section(
    system_prompt: str,
    user_message: str,
    raw_slm_output: Optional[str] = None,
) -> str:
    lines = [
        SLM_SECTION_HEADER,
        "",
        f"[SYSTEM]\n{system_prompt}",
        "",
        f"[USER]\n{user_message}",
        "",
    ]
    if raw_slm_output and raw_slm_output.strip():
        lines.append(f"[SORTIE SLM BRUTE]\n{raw_slm_output.strip()}")
    else:
        lines.append("[SORTIE SLM BRUTE]\n(aucune — SLM indisponible ou --no-llm)")
    return "\n".join(lines)


def format_slm_debug_prompt(
    question: str,
    extraction: InvestmentExtraction,
    brief: Optional[GeographicBrief],
    articles: List[Dict[str, Any]],
    facts: Optional[LegalFacts] = None,
) -> str:
    system, user, _ = build_slm_messages(
        question, extraction, brief, articles, facts,
    )
    return format_slm_section(system, user)


build_investment_llm_messages = build_slm_messages
build_investment_consulting_prompt = format_slm_debug_prompt
build_prompt = format_slm_debug_prompt

# Compatibilité anciens imports
SLM_SYSTEM_PROMPT = SLM_INVESTMENT_PROMPT


def structured_report_json(report: Dict[str, Any]) -> str:
    """Sérialise un rapport structuré (compatibilité report_renderer)."""
    import json
    return json.dumps(report, ensure_ascii=False, indent=2)
