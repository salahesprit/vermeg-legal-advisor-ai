"""Trace de diagnostic — suivi de l'intention PROCEDURE dans le pipeline.

Module strictement OBSERVATOIRE :
  - aucune écriture dans l'état du moteur
  - aucune modification de routage, de retrieval ou de rendu
  - uniquement des impressions déclenchées par --verbose

Sert à démontrer à quelle étape précise l'information « question procédurale »
est perdue, sans corriger quoi que ce soit.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_SEP = "=" * 78
_SUB = "-" * 78


# ---------------------------------------------------------------------------
# Helpers d'introspection (lecture seule)
# ---------------------------------------------------------------------------

def _safe(fn, *args, **kwargs):
    """Exécute une sonde sans jamais casser le pipeline observé."""
    try:
        return fn(*args, **kwargs), None
    except Exception as exc:  # pragma: no cover - diagnostic uniquement
        return None, f"{type(exc).__name__}: {exc}"


def _matched_fragments(pattern: "re.Pattern", text: str) -> List[str]:
    try:
        return [m.group(0) for m in pattern.finditer(text or "")]
    except Exception:  # pragma: no cover
        return []


def _fmt(value: Any) -> str:
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


# ---------------------------------------------------------------------------
# 1. Question originale
# ---------------------------------------------------------------------------

def _trace_question(out, question: str) -> None:
    out(_SEP)
    out("1. QUESTION ORIGINALE")
    out(_SEP)
    out(question.strip())


# ---------------------------------------------------------------------------
# 2. KnowledgeState
# ---------------------------------------------------------------------------

def _trace_knowledge_state(out, question: str, context: Dict[str, str]) -> Optional[Any]:
    from investment_engine.legal_clarification import (
        _build_state,
        _prefill_explicit_guidance_answers,
    )

    out("")
    out(_SEP)
    out("2. KNOWLEDGE STATE (après clarification)")
    out(_SEP)

    base_state, err = _safe(_build_state, question, dict(context or {}))
    if err or base_state is None:
        out(f"[erreur sonde] {err}")
        return None

    prefilled, err2 = _safe(
        _prefill_explicit_guidance_answers, question, dict(context or {}), base_state
    )
    if err2 or prefilled is None:
        prefilled = dict(context or {})

    state, err3 = _safe(_build_state, question, prefilled)
    if err3 or state is None:
        state = base_state

    out("Contexte de clarification fourni :")
    if context:
        for key, value in context.items():
            out(f"  - {key} = {value}")
    else:
        out("  (aucun)")

    out("")
    out("Contexte après pré-remplissage explicite :")
    added = {k: v for k, v in (prefilled or {}).items() if k not in (context or {})}
    if added:
        for key, value in added.items():
            out(f"  + {key} = {value}   (déduit de la question)")
    else:
        out("  (aucun champ ajouté)")

    out("")
    out("Champs KnowledgeState :")
    fields = [
        "statut_residence",
        "profil_utilisateur",
        "objet_demande",
        "secteur",
        "localisation",
        "type_investissement",
        "type_exoneration",
        "type_societe",
        "type_bien",
        "projet_investissement",
        "creation_entreprise",
        "entreprise_exportatrice",
        "import_activity",
        "investisseur",
        "has_legal_ref",
        "has_specific_entity",
    ]
    for name in fields:
        value = getattr(state, name, None)
        marker = "  " if value in (None, False) else "* "
        out(f"  {marker}{name:28s} = {_fmt(value)}")

    out("")
    out("NOTE : KnowledgeState ne possède AUCUN champ décrivant la FORME de la")
    out("       question (procédure / comparaison / avantages). L'intention")
    out("       procédurale n'est donc jamais stockée à cette étape.")
    return state


# ---------------------------------------------------------------------------
# 3. Classification
# ---------------------------------------------------------------------------

def _trace_classification(
    out, question: str, search_question: str
) -> Tuple[Optional[Any], Optional[Any]]:
    from Query_assistant import detect_intent
    from investment_engine.query_extraction import extract_investment_query
    from investment_engine.response_intent import resolve_response_intent
    from knowledge.person_type_extraction import extract_person_context
    from rag_context import detect_question_type

    out("")
    out(_SEP)
    out("3. CLASSIFICATION")
    out(_SEP)

    for label, text in (
        ("question ORIGINALE", question),
        ("question ENVOYÉE au moteur", search_question),
    ):
        out("")
        out(f"[{label}]")
        out(f"  texte : {text[:150]}")

        qtype, e1 = _safe(detect_question_type, text, {})
        out(f"  question_type      = {_fmt(qtype)}"
            + (f"   [erreur: {e1}]" if e1 else ""))
        out("      → rag_context.detect_question_type : la FORME procédurale est")
        out("        testée avant le sujet « avantages » (correctif déjà en place).")

        person, e2 = _safe(extract_person_context, text)
        if person is not None:
            out(f"  person_type        = {_fmt(getattr(person, 'person_type', None))}")
            out(f"  person_intent      = {_fmt(getattr(person, 'intent', None))}")
            out("      → person_type_extraction : procédure prioritaire sur avantages.")
        elif e2:
            out(f"  person_intent      = [erreur: {e2}]")

        extraction, _ = _safe(extract_investment_query, text)
        intent_dict, _ = _safe(detect_intent, text)
        ri, e3 = _safe(resolve_response_intent, text, extraction, intent_dict or {})
        if ri is None:
            out(f"  response_intent    = [erreur: {e3}]")
            continue

        out(f"  unified_intent     = {_fmt(ri.unified_intent)}")
        out("      → response_intent._resolve_unified_intent : comparaison puis")
        out("        procédure sont évaluées AVANT avantages.")
        out(f"  response_format    = {_fmt(ri.response_format)}")
        out("      → _resolve_response_format : procedure ⇒ 'steps'.")
        out(f"  pipeline_mode      = {_fmt(ri.pipeline_mode)}")
        out("      → query_extraction.extract_investment_query (mode géo/projet),")
        out("        indépendant de la forme de la question.")
        out(f"  renderer           = {_fmt(ri.renderer)}")
        out("      → RENDERER_BY_FORMAT['steps'] : simple CHAÎNE de caractères.")

    extraction, _ = _safe(extract_investment_query, search_question)
    intent_dict, _ = _safe(detect_intent, search_question)
    ri, _ = _safe(resolve_response_intent, search_question, extraction, intent_dict or {})
    return ri, extraction


# ---------------------------------------------------------------------------
# 4. Détection de procédure
# ---------------------------------------------------------------------------

def _trace_procedure_detection(out, question: str, search_question: str) -> Dict[str, bool]:
    from investment_engine.agents import procedure_flow as pf
    from investment_engine import response_intent as ri_mod

    out("")
    out(_SEP)
    out("4. PROCEDURE DETECTION")
    out(_SEP)

    results: Dict[str, bool] = {}

    for label, text in (
        ("question ORIGINALE", question),
        ("question ENVOYÉE au moteur", search_question),
    ):
        out("")
        out(f"[{label}]")

        norm_form, _ = _safe(ri_mod._normalize, text)
        norm_flow, _ = _safe(pf._normalize, text)

        form_ok, _ = _safe(ri_mod.is_procedure_form_question, text)
        flow_ok, _ = _safe(pf.is_procedure_question, text)

        form_hits = _matched_fragments(ri_mod._PROCEDURE_RE, norm_form or "")
        flow_hits = _matched_fragments(pf._PROCEDURE_QUESTION_RE, norm_flow or "")

        out(f"  is_procedure_form_question = {_fmt(form_ok)}"
            "   (routing / intent — response_intent.py)")
        out(f"      regex        : response_intent._PROCEDURE_RE")
        out(f"      mots trouvés : {form_hits or '(aucun)'}")
        out(f"      raison       : "
            + ("motif procédural présent" if form_ok else "aucun motif procédural"))

        out(f"  is_procedure_question      = {_fmt(flow_ok)}"
            "   (post-RAG — procedure_flow.py)")
        out(f"      regex        : procedure_flow._PROCEDURE_QUESTION_RE")
        out(f"      mots trouvés : {flow_hits or '(aucun)'}")
        out(f"      raison       : "
            + ("motif procédural présent" if flow_ok else "aucun motif procédural"))

        if label.startswith("question ENVOYÉE"):
            results["form"] = bool(form_ok)
            results["flow"] = bool(flow_ok)

    return results


# ---------------------------------------------------------------------------
# 5. Requête enrichie
# ---------------------------------------------------------------------------

def _trace_enrichment(
    out, question: str, enriched: str, search_question: str, context: Dict[str, str]
) -> None:
    from investment_engine.response_intent import is_procedure_form_question

    out("")
    out(_SEP)
    out("5. REQUÊTE ENRICHIE")
    out(_SEP)
    out("")
    out("[A] Question originale")
    out(f"    {question.strip()[:300]}")
    out("")
    out("[B] enriched_question (LegalClarificationEngine._build_enriched)")
    out(f"    {(enriched or '(vide)').strip()[:300]}")
    out("")
    out("[C] Question réellement envoyée au moteur (investment_assistant)")
    out(f"    {search_question.strip()[:300]}")

    rewritten = (enriched or "").strip() != question.strip()
    out("")
    out(f"  Réécriture par la clarification : {'OUI' if rewritten else 'NON'}")
    if rewritten:
        out("      lieu : investment_engine/legal_clarification.py")
        out("             LegalClarificationEngine._build_enriched")
    out(f"  Forme procédurale conservée en [B] : "
        f"{_fmt(is_procedure_form_question(enriched or ''))}")
    out(f"  Forme procédurale conservée en [C] : "
        f"{_fmt(is_procedure_form_question(search_question))}")


# ---------------------------------------------------------------------------
# 6. Collections
# ---------------------------------------------------------------------------

def _trace_collections(
    out, search_question: str, extraction: Any, profile_answers: Dict[str, str]
) -> Dict[str, Any]:
    from investment_engine.agents.router import should_use_multi_agent_router
    from investment_engine.retrieval_strategy import (
        build_retrieval_strategy,
        guidance_answers_from_profile,
    )

    out("")
    out(_SEP)
    out("6. COLLECTIONS / ROUTAGE")
    out(_SEP)

    guidance, _ = _safe(guidance_answers_from_profile, profile_answers)
    strategy, err = _safe(build_retrieval_strategy, search_question, guidance or {})
    info: Dict[str, Any] = {}

    if strategy is None:
        out(f"[erreur sonde] {err}")
        return info

    out(f"  cadre_key      = {strategy.cadre_key}")
    out("      → retrieval_strategy.resolve_cadre_key, déduit UNIQUEMENT des")
    out("        réponses de guidage (cadre juridique), jamais de la forme.")
    out(f"  primary_domain = {strategy.primary_domain}")
    out(f"  domains        = {list(strategy.domains)}")
    out("")
    out("  Raison par domaine (table _CADRE_TO_DOMAINS) :")
    for dom in strategy.domains:
        out(f"    - {dom:12s} : mappé depuis cadre_key='{strategy.cadre_key}'")
    out("")
    out("  Intentions injectées dans la requête de recherche :")
    for phrase in strategy.intentions:
        out(f"    • {phrase}")
    if not strategy.intentions:
        out("    (aucune)")
    out("")
    out("  NOTE : aucune intention procédurale n'est injectée — les phrases")
    out("         proviennent du cadre juridique, orienté « avantages ».")

    multi, _ = _safe(
        should_use_multi_agent_router, search_question, extraction, guidance_answers=guidance
    )
    out("")
    out(f"  should_use_multi_agent_router = {_fmt(multi)}")
    if multi:
        out("      → coherence_orchestrator.answer_with_geographic_coherence")
        out("        appelle _run_multi_domain_pipeline (branche multi-agents).")
    else:
        out("      → branche mono-domaine (finance / exchange / géo).")

    info["cadre_key"] = strategy.cadre_key
    info["domains"] = list(strategy.domains)
    info["multi_agent"] = bool(multi)
    info["enriched_query"] = strategy.enriched_query
    return info


# ---------------------------------------------------------------------------
# 7. Retrieval (post-hoc, depuis l'analyse renvoyée)
# ---------------------------------------------------------------------------

def _trace_retrieval(out, answer: Any) -> None:
    out("")
    out(_SEP)
    out("7. RETRIEVAL (résultat final)")
    out(_SEP)

    analysis = getattr(answer, "analysis", None)
    if analysis is None:
        out("  (aucune analyse disponible)")
        return

    collections = list(getattr(analysis, "collections_queried", None) or [])
    out(f"  collections interrogées ({len(collections)}) :")
    for coll in collections:
        out(f"    • {coll}")
    if not collections:
        out("    (aucune)")

    ctx = getattr(analysis, "legal_context", None)
    articles = list(getattr(ctx, "articles", None) or []) if ctx else []
    out("")
    out(f"  articles retenus ({len(articles)}) :")
    for art in articles[:15]:
        ref = getattr(art, "reference", "") or ""
        score = getattr(art, "score", None)
        topics = getattr(art, "topics", None) or []
        out(f"    - {ref}")
        out(f"        score  : {_fmt(score)}")
        out(f"        topics : {topics}")
    if not articles:
        out("    (aucun)")

    out("")
    out(f"  explanation pipeline : {_fmt(getattr(analysis, 'explanation', None))}")
    out(f"  question_type final  : {_fmt(getattr(analysis, 'question_type', None))}")
    out(f"  unified_intent final : {_fmt(getattr(analysis, 'unified_intent', None))}")
    out(f"  response_format final: {_fmt(getattr(analysis, 'response_format', None))}")
    out(f"  renderer final       : {_fmt(getattr(analysis, 'renderer', None))}")


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------

_STAGES = [
    "avant la clarification",
    "pendant la clarification",
    "pendant la classification",
    "pendant l'enrichissement",
    "pendant le routing",
    "pendant le choix des collections",
    "pendant le retrieval",
    "pendant le reranking",
    "pendant la préparation de réponse",
    "pendant la Presentation Layer",
    "pendant le renderer",
]

# Titres de section produits par le rendu « avantages » (rubriques)
_RUBRIC_TITLE_RE = re.compile(r"^\s*\*\*Avantages\b", re.M)
# Titres de section produits par un rendu procédural (étapes ordonnées)
_STEP_TITLE_RE = re.compile(
    r"^\s*(?:\*\*)?(?:Étape|Etape)\s*\d+|^\s*(?:\*\*)?\d+\s*[\).]\s*\*\*", re.M
)


def _answer_shape(answer_text: str) -> str:
    """Détermine la forme réellement rendue : 'steps', 'rubrics' ou 'autre'."""
    if _STEP_TITLE_RE.search(answer_text or ""):
        return "steps"
    if _RUBRIC_TITLE_RE.search(answer_text or ""):
        return "rubrics (avantages)"
    return "autre"


def _trace_procedure_flow_consumption(out, answer: Any) -> Dict[str, Any]:
    """Vérifie si ProcedureFlow a été construit puis consommé par le rendu."""
    import importlib
    import inspect

    out("")
    out(_SEP)
    out("8. PROCEDURE FLOW — construction vs consommation")
    out(_SEP)

    info: Dict[str, Any] = {}

    analysis = getattr(answer, "analysis", None)
    report = getattr(analysis, "structured_report", None) if analysis else None
    flow = None
    if isinstance(report, dict):
        flow = report.get("procedure_flow")
    elif report is not None:
        flow = getattr(report, "procedure_flow", None)
    if flow is None and analysis is not None:
        rich = getattr(analysis, "rich_extraction", None) or {}
        graph = rich.get("knowledge_graph", {}) if isinstance(rich, dict) else {}
        reasoning = graph.get("legal_reasoning", {}) if isinstance(graph, dict) else {}
        if isinstance(reasoning, dict):
            flow = reasoning.get("procedure_flow")

    out(f"  procedure_flow présent dans le KnowledgeGraph : {_fmt(flow is not None)}")
    info["flow_present"] = flow is not None

    # Qui LIT procedure_flow dans le code de rendu ?
    readers: List[str] = []
    for mod_name in (
        "investment_engine.agents.render",
        "investment_engine.agents.procedure_render",
        "investment_engine.response_dispatcher",
        "investment_engine.presentation.composer",
        "investment_engine.presentation.markdown_renderer",
        "investment_engine.presentation.format_selector",
    ):
        try:
            mod = importlib.import_module(mod_name)
            src = inspect.getsource(mod)
        except Exception:
            continue
        if "procedure_flow" in src:
            readers.append(mod_name)

    out("")
    out("  Modules de rendu qui LISENT procedure_flow :")
    if readers:
        for name in readers:
            out(f"    • {name}")
    else:
        out("    (aucun)")
    info["renderers_reading_flow"] = readers

    # Le nom de renderer est-il un callable dispatché quelque part ?
    dispatchers: List[str] = []
    for mod_name in (
        "investment_engine.coherence_orchestrator",
        "investment_engine.agents.render",
        "investment_engine.agents.procedure_render",
        "investment_engine.response_dispatcher",
        "investment_engine.presentation.composer",
    ):
        try:
            mod = importlib.import_module(mod_name)
            src = inspect.getsource(mod)
        except Exception:
            continue
        if "procedure_steps_renderer" in src:
            dispatchers.append(mod_name)

    out("")
    out("  Modules qui utilisent le nom 'procedure_steps_renderer' :")
    if dispatchers:
        for name in dispatchers:
            out(f"    • {name}")
    else:
        out("    (aucun) — le nom du renderer n'est jamais dispatché en appel")
    info["renderer_dispatchers"] = dispatchers
    return info


def _trace_verdict(
    out,
    question: str,
    enriched: str,
    search_question: str,
    response_intent: Any,
    answer: Any,
) -> None:
    from investment_engine.response_intent import is_procedure_form_question

    out("")
    out(_SEP)
    out("VERDICT — première étape où l'information « procédure » est perdue")
    out(_SEP)

    detected_before = bool(is_procedure_form_question(question))
    survives_clarification = bool(is_procedure_form_question(search_question))
    unified = getattr(response_intent, "unified_intent", None)
    survives_classification = unified == "procedure"

    analysis = getattr(answer, "analysis", None)
    final_intent = getattr(analysis, "unified_intent", None) if analysis else None
    final_renderer = getattr(analysis, "renderer", None) if analysis else None
    explanation = str(getattr(analysis, "explanation", "") or "") if analysis else ""

    survives_final_metadata = final_intent == "procedure"
    answer_text = str(getattr(answer, "llm_answer", "") or "")
    shape = _answer_shape(answer_text)
    answer_is_steps = shape == "steps"

    collections = list(getattr(analysis, "collections_queried", None) or []) if analysis else []
    retrieval_multi_domain = any(
        c.startswith(("investment_", "exchange_")) for c in collections
    )

    lost_stage: Optional[str] = None
    if not detected_before:
        lost_stage = "avant la clarification"
    elif not survives_clarification:
        lost_stage = "pendant la clarification"
    elif not survives_classification:
        lost_stage = "pendant la classification"
    elif not survives_final_metadata:
        lost_stage = "pendant le routing"
    elif not retrieval_multi_domain:
        lost_stage = "pendant le choix des collections"
    elif not answer_is_steps:
        lost_stage = "pendant la préparation de réponse"

    for stage in _STAGES:
        mark = "X" if stage == lost_stage else " "
        out(f"  [{mark}] {stage}")

    out("")
    out("Observations :")
    out(f"  - procédure détectée sur la question originale     : {_fmt(detected_before)}")
    out(f"  - procédure conservée dans la question envoyée     : {_fmt(survives_clarification)}")
    out(f"  - unified_intent au moment de la classification    : {_fmt(unified)}")
    out(f"  - unified_intent dans l'analyse finale             : {_fmt(final_intent)}")
    out(f"  - renderer annoncé dans l'analyse finale           : {_fmt(final_renderer)}")
    out(f"  - collections multi-domaines interrogées           : {_fmt(retrieval_multi_domain)}")
    out(f"  - forme réelle de la réponse rendue                : {shape}")
    out(f"  - pipeline emprunté                                : {explanation or '(inconnu)'}")

    if lost_stage == "pendant la préparation de réponse":
        out("")
        out("Explication :")
        out("  Tous les signaux procéduraux survivent jusqu'à l'analyse finale")
        out("  (unified_intent=procedure, response_format=steps,")
        out("   renderer=procedure_steps_renderer), mais la chaîne de caractères")
        out("  'procedure_steps_renderer' n'est jamais convertie en appel : la")
        out("  réponse visible est fabriquée par le rendu KnowledgeGraph, qui ne")
        out("  consulte ni unified_intent ni response_format.")


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def trace_procedure_pipeline(
    question: str,
    *,
    context: Optional[Dict[str, str]] = None,
    enriched_question: str = "",
    search_question: str = "",
    profile_answers: Optional[Dict[str, str]] = None,
    answer: Any = None,
    emit=None,
) -> None:
    """Imprime la trace complète du suivi de l'intention PROCEDURE.

    Purement diagnostique : n'altère aucun état du moteur.
    """
    lines: List[str] = []
    out = emit if emit is not None else lines.append

    context = dict(context or {})
    search_question = search_question or enriched_question or question

    out("")
    out(_SEP)
    out("TRACE PROCEDURE — diagnostic (aucune modification du moteur)")
    out(_SEP)

    _trace_question(out, question)
    _trace_knowledge_state(out, question, context)
    response_intent, extraction = _trace_classification(out, question, search_question)
    _trace_procedure_detection(out, question, search_question)
    _trace_enrichment(out, question, enriched_question, search_question, context)
    _trace_collections(out, search_question, extraction, dict(profile_answers or {}))
    if answer is not None:
        _trace_retrieval(out, answer)
        _trace_procedure_flow_consumption(out, answer)
        _trace_verdict(out, question, enriched_question, search_question, response_intent, answer)
    out(_SEP)

    if emit is None:
        full_text = "\n".join(lines)
        try:
            print(full_text)
        except UnicodeEncodeError:
            import sys
            enc = getattr(sys.stdout, "encoding", "utf-8") or "utf-8"
            print(full_text.encode(enc, errors="replace").decode(enc, errors="replace"))


__all__ = ["trace_procedure_pipeline"]
