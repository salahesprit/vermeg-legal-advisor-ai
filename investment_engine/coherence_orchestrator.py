"""Orchestration pipeline : investissement géo ou questions fiscales générales."""

from __future__ import annotations

import contextlib
import io
from typing import Any, Dict, List, Optional, Tuple, Union

from investment_engine.query_extraction import extract_investment_query
from investment_engine.geo.zone_resolver import resolve_zone
from investment_engine.geo_aware_retrieval import build_geo_aware_retrieval_context
from investment_engine.geo_brief import GeographicBrief, build_geographic_brief
from investment_engine.compact_report import (
    extract_legal_facts,
    LegalFacts,
    build_exchange_summary,
    has_exploitable_legal_facts,
)
from investment_engine.slm_response_prompt import (
    build_slm_messages,
    format_slm_debug_prompt,
)
from investment_engine.response_preparation import (
    NO_LEGAL_CONTEXT_RESPONSE,
    INSUFFICIENT_FINANCE_DATA_RESPONSE,
    build_cadre_domain_mismatch_response,
    has_legal_articles_for_llm,
)
from investment_engine.response_dispatcher import ResponseDispatcher
from investment_engine.investment_report import build_final_report
from investment_engine.llm_client import call_investment_llm
from investment_engine.llm_context import prepare_articles_for_llm
from investment_engine.models import GeographicCoherenceAnalysis, InvestmentAnswer
from knowledge.explanation import generate_full_explanation


def _with_response_intent(
    analysis: GeographicCoherenceAnalysis,
    response_intent,
) -> GeographicCoherenceAnalysis:
    """Attach the single ResponseIntent minted by ControlPlane."""
    if response_intent is None:
        raise ValueError("A published ResponseIntent is required")
    analysis.response_format = response_intent.response_format
    analysis.unified_intent = response_intent.unified_intent
    analysis.question_type = response_intent.question_type
    analysis.pipeline_mode = response_intent.pipeline_mode
    analysis.renderer = response_intent.renderer
    return analysis


def _fuse_mono_agent_results(
    agent_results: List[Any],
    question: str,
    control_plane,
    profile_answers: Optional[Dict[str, str]] = None,
):
    """Fusion mono (§11.6) : même merge + harmonize que le chemin multi."""
    from investment_engine.agents.harmonize import harmonize_knowledge
    from investment_engine.agents.merge import merge_agent_results

    plan = getattr(control_plane, "retrieval_plan", None)
    # READY turn: clarification already complete — avoid Fusion early-exit on profile.
    answers = dict(profile_answers or {})
    answers.setdefault("__clarification_complete__", "true")
    merged = merge_agent_results(list(agent_results), question)
    return harmonize_knowledge(
        merged,
        question,
        profile_answers=answers,
        speech_act=getattr(plan, "speech_act", None) if plan else None,
    )


def _dispatch_fused_knowledge(
    knowledge: Any,
    response_intent,
    *,
    use_llm: bool = False,
) -> str:
    """Dispatcher depuis ResponseIntent (§3.12) sur le KnowledgeGraph fusionné."""
    selection = ResponseDispatcher().select(knowledge, response_intent)
    structured = selection.render(knowledge)
    if (
        use_llm
        and getattr(knowledge, "has_exploitable_content", False)
    ):
        from investment_engine.agents.render import append_sources_to_answer
        from investment_engine.slm_response_prompt import build_slm_writer_messages

        system_prompt, user_message, _payload = build_slm_writer_messages(
            str(getattr(knowledge, "question", "") or ""),
            knowledge,
            intent={
                "speech_act": getattr(response_intent, "speech_act", "") or "",
                "unified_intent": response_intent.unified_intent,
                "response_format": response_intent.response_format,
            },
        )
        llm_raw, _gen_ms, _model = call_investment_llm(system_prompt, user_message)
        if llm_raw and str(llm_raw).strip():
            from investment_engine.response_preparation import _resolve_used_sources
            from investment_engine.compact_report import LegalFacts as _LF
            _facts = getattr(knowledge, "facts", None) or _LF()
            _articles = list(getattr(knowledge, "articles", None) or [])
            _resolved = _resolve_used_sources(llm_raw.strip(), _facts, _articles)
            from investment_engine.agents.render import append_sources_to_answer
            from investment_engine.agents.fact_quality import normalize_sources
            return append_sources_to_answer(
                llm_raw.strip(),
                normalize_sources(_resolved),
            )
    return structured


from knowledge.legal_reasoner import LegalArticle, LegalContext, _build_reference, _classify_legal_topics, _build_summary_points


@contextlib.contextmanager
def _quiet_pipeline(verbose: bool = False):
    """Désactive DEBUG et capture stdout pendant le pipeline (sauf mode verbose)."""
    if verbose:
        yield
        return
    import Query_assistant as qa

    old_debug = qa.DEBUG
    qa.DEBUG = False
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            yield
    finally:
        qa.DEBUG = old_debug


def _legal_context_from_articles(
    articles: List[Dict[str, Any]],
    intent: Dict[str, Any],
) -> LegalContext:
    legal_articles: List[LegalArticle] = []
    all_topics: set = set()
    collections: List[str] = []

    for payload in articles:
        text = payload.get("chunk_text") or payload.get("full_article_text") or ""
        topics = _classify_legal_topics(text)
        all_topics.update(topics)
        coll = str(payload.get("_collection") or payload.get("collection") or "")
        if coll and coll not in collections:
            collections.append(coll)
        legal_articles.append(
            LegalArticle(
                reference=_build_reference(payload),
                article_label=str(payload.get("article_label", "")),
                document=str(payload.get("law_title") or payload.get("title") or ""),
                fiscal_year=payload.get("fiscal_year") or payload.get("year"),
                collection=coll,
                text_preview=text[:300],
                topics=topics,
            )
        )

    # Collections réellement interrogées (debug retrieval) + celles des articles retenus
    searched = list(intent.get("_debug", {}).get("collections_queried") or [])
    for coll in collections:
        if coll and coll not in searched:
            searched.append(coll)
    if not searched:
        searched = collections

    return LegalContext(
        articles=legal_articles,
        collections_queried=searched,
        topics_found=sorted(all_topics),
        summary_points=_build_summary_points(legal_articles, all_topics),
    )


def _build_brief_for_extraction(extraction) -> GeographicBrief:
    """Brief géographique selon le niveau : ville (JSON) ou gouvernorat (CSV)."""
    if extraction.geo_level == "city" and (extraction.city_id or extraction.city):
        from investment_engine.city_brief import build_geographic_brief_with_city

        return build_geographic_brief_with_city(
            extraction.project_type or "",
            extraction.governorate or "",
            city_name_or_id=extraction.city_id or extraction.city,
        )
    return build_geographic_brief(extraction.project_type or "", extraction.governorate or "")


def analyze_geographic_coherence(
    question: str,
    *,
    years: Optional[list] = None,
) -> GeographicCoherenceAnalysis:
    extraction = extract_investment_query(question)
    if extraction.mode == "finance_general" and extraction.is_complete:
        return GeographicCoherenceAnalysis(
            is_valid=True,
            question=question,
            project_type=extraction.project_type or "",
            project_label=extraction.project_label,
            sector=extraction.sector,
            activity=extraction.activity,
            error_message="",
        )

    if not extraction.is_complete:
        return GeographicCoherenceAnalysis(
            is_valid=False,
            question=question,
            governorate=extraction.governorate or "",
            project_type=extraction.project_type or "",
            project_label=extraction.project_label,
            sector=extraction.sector,
            activity=extraction.activity,
            error_message=extraction.error_message,
        )

    brief = _build_brief_for_extraction(extraction)
    zone_info = resolve_zone(extraction.governorate) or {}
    from knowledge.legal_reasoner import LegalContext

    legal_context = LegalContext(collections_queried=[])
    explanation = generate_full_explanation(brief.coherence_result, legal_context)

    return GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        governorate=extraction.governorate or "",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        zone_id=zone_info.get("zone_id", "N/A"),
        zone_label=zone_info.get("zone_label", "N/A"),
        coherence_result=brief.coherence_result,
        legal_context=legal_context,
        explanation=explanation,
        legal_articles_count=len(legal_context.articles),
        collections_queried=legal_context.collections_queried,
        geographic_brief=brief,
        alternatives=[
            {"governorate": a.governorate, "score": a.score}
            for a in brief.alternatives
        ],
    )


def format_coherence_block(analysis: GeographicCoherenceAnalysis) -> str:
    if not analysis.is_valid or analysis.coherence_result is None:
        return ""
    brief = analysis.geographic_brief
    if brief is not None:
        from investment_engine.geo_brief import format_geographic_context_block
        return format_geographic_context_block(brief)
    result = analysis.coherence_result
    return (
        f"Projet : {analysis.project_label}\n"
        f"Gouvernorat : {analysis.governorate}\n"
        f"Score : {result.coherence_score:.0f}/100\n"
    )


def _run_legal_retrieval(
    question: str,
    years: Optional[list],
    retrieval_ctx_dict: Optional[Dict[str, Any]] = None,
    *,
    control_plane,
    guidance_answers: Optional[Dict[str, str]] = None,
    verbose: bool = False,
    domain: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    from investment_engine.agents.retrieval import run_legal_retrieval

    return run_legal_retrieval(
        question,
        years,
        retrieval_plan=control_plane.retrieval_plan,
        response_intent=control_plane.response_intent,
        domain=domain,
        retrieval_ctx_dict=retrieval_ctx_dict,
        guidance_answers=guidance_answers,
        verbose=verbose,
    )


def _run_exchange_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    control_plane,
    guidance_answers: Optional[Dict[str, str]] = None,
    profile_answers: Optional[Dict[str, str]] = None,
) -> InvestmentAnswer:
    """Pipeline droit des changes — sans analyse investissement."""
    from Query_assistant import DEBUG, print_debug_report
    from knowledge.exchange_topics import detect_question_topic
    from knowledge.exchange_question_focus import extract_exchange_question_focus, filter_articles_by_focus
    from investment_engine.agents.base import AgentResult

    with _quiet_pipeline(verbose):
        articles, intent = _run_legal_retrieval(
            question,
            years,
            retrieval_ctx_dict=None,
            control_plane=control_plane,
            guidance_answers=guidance_answers,
            verbose=verbose,
            domain="exchange",
        )
        intent["_use_llm"] = use_llm
        topic = intent.get("exchange_topic") or detect_question_topic(question)
        focus = extract_exchange_question_focus(question, topic=topic)
        intent["exchange_focus"] = focus.to_dict()
        focused_articles = filter_articles_by_focus(articles, focus, question=question)
        from knowledge.multi_query_retrieval import is_tre_general_question
        from knowledge.person_type_extraction import filter_articles_for_person_type
        from investment_engine.exchange_rule_extraction import is_who_can_question

        synthesis_articles = articles if is_tre_general_question(question) else (focused_articles or articles)
        person_type = intent.get("person_type")
        if person_type == "TRE" and topic == "compte_devises":
            synthesis_articles = filter_articles_for_person_type(synthesis_articles, "TRE")
        if is_who_can_question(question) and (
            topic == "compte_devises"
            or (focus and focus.subtopic == "ouverture_compte_devises")
        ):
            synthesis_articles = articles
        exchange_summary = build_exchange_summary(
            synthesis_articles, topic=topic, question=question,
        )

        response_intent = control_plane.response_intent
        prompt = format_slm_debug_prompt(question, extraction, None, synthesis_articles, None)

        from knowledge.exchange_topics import is_comparaison_comptes_devise_convertible
        from knowledge.person_type_extraction import is_resident_tunisia_general_advantages_question

        comparaison_comptes = is_comparaison_comptes_devise_convertible(question)
        resident_tunisia_general = is_resident_tunisia_general_advantages_question(question)
        llm_raw = None
        llm_model = "n/a"
        if intent.get("_rag_cadre_no_match"):
            llm_answer = build_cadre_domain_mismatch_response(intent["_rag_cadre_no_match"])
        elif (
            not has_legal_articles_for_llm(articles)
            and not comparaison_comptes
            and not resident_tunisia_general
        ):
            llm_answer = NO_LEGAL_CONTEXT_RESPONSE
        else:
            legal_facts = extract_legal_facts(
                synthesis_articles, snippet_extraction=False,
            )
            agent_result = AgentResult(
                domain="exchange",
                question=question,
                facts=legal_facts,
                articles=synthesis_articles,
                sources=list(legal_facts.sources or []),
                rich_extraction=exchange_summary.to_dict() if hasattr(exchange_summary, "to_dict") else {},
                intent=intent,
                has_exploitable_content=bool(
                    synthesis_articles or has_exploitable_legal_facts(legal_facts)
                ),
            )
            # Mono §11.6 : Agent → Fusion → KnowledgeGraph → Dispatcher (§3.12)
            knowledge = _fuse_mono_agent_results(
                [agent_result], question, control_plane, profile_answers=profile_answers,
            )
            llm_answer = _dispatch_fused_knowledge(
                knowledge, response_intent, use_llm=use_llm,
            )

        if DEBUG and not verbose:
            print_debug_report(question, intent, articles, prompt, llm_raw, llm_model)

        legal_context = _legal_context_from_articles(articles, intent)

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="exchange",
        exchange_summary=exchange_summary,
        legal_context=legal_context,
        explanation="",
        legal_articles_count=len(legal_context.articles),
        collections_queried=legal_context.collections_queried,
        articles_sent_count=len(articles),
        retrieval_embedding_query=question,
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, response_intent),
    )


def _slm_answer_is_incomplete(answer: str, knowledge) -> bool:
    """True si le SLM a tronqué une phrase ou omis interactions / conclusion."""
    import re

    text = (answer or "").strip()
    if not text:
        return True
    low = text.casefold()

    # Phrase coupée typique : « … s'articulent » sans suite
    if re.search(r"s['’]articulent\s*$", text, re.I | re.M):
        return True
    if re.search(r"s['’]articulent(?!\s+avec\b)", text, re.I) and "code des changes" not in low[
        max(0, low.find("articulent")) : max(0, low.find("articulent")) + 120
    ]:
        return True

    if knowledge.cross_links:
        if "interaction" not in low and "s'articule" not in low and "sarticul" not in low.replace("'", "").replace("’", ""):
            return True

    if knowledge.conclusion and "conclusion" not in low:
        return True

    if knowledge.recommendations:
        if "recommand" not in low and "avant tout" not in low:
            return True

    return False


def _run_multi_domain_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    profile_answers: Optional[Dict[str, str]] = None,
    *,
    control_plane=None,
) -> InvestmentAnswer:
    """Orchestrateur multi-agents : Router → Fusion → Harmonizer → Renderer.

    Les agents ne font que retrieval / extraction. Le SLM n'est appelé qu'une fois
    à la fin (étape 5 — rédacteur), jamais par un agent individuel.
    """
    from investment_engine.agents.harmonize import harmonize_knowledge
    from investment_engine.agents.merge import merge_agent_results
    from investment_engine.agents.router import run_agents
    from investment_engine.response_dispatcher import ResponseDispatcher
    from investment_engine.retrieval_strategy import guidance_answers_from_profile

    guidance = guidance_answers_from_profile(profile_answers)
    plan = getattr(control_plane, "retrieval_plan", None) if control_plane else None
    early_intent = getattr(control_plane, "response_intent", None) if control_plane else None
    search_q = (
        plan.derived_search_query
        if plan is not None and getattr(plan, "derived_search_query", None)
        else question
    )
    original_q = (
        plan.original_question
        if plan is not None and getattr(plan, "original_question", None)
        else (getattr(control_plane, "original_question", None) or question)
    )

    with _quiet_pipeline(verbose):
        agent_results = run_agents(
            search_q,
            years=years,
            project_type=extraction.project_type or None,
            # Les agents font retrieval + reranking (GPU). Sur machine à VRAM limitée,
            # paralléliser ces étapes augmente fortement le risque d'OOM.
            max_workers=1,
            guidance_answers=guidance,
            verbose=verbose,
            retrieval_plan=plan,
            response_intent=early_intent,
            domains=list(plan.domains) if plan is not None else None,
        )
        merged = merge_agent_results(agent_results, original_q)
        knowledge = harmonize_knowledge(
            merged,
            original_q,
            profile_answers=profile_answers,
            speech_act=getattr(plan, "speech_act", None) if plan else None,
        )

        if verbose:
            print("\n=== KnowledgeGraph.domain_views (debug) ===")
            for view in knowledge.domain_views:
                print(f"domain={view.domain} title={view.title} has_content={view.has_content}")
                print(f"  advantages={[a.text[:80] for a in view.advantages]}")
                print(f"  conditions={[c.text[:80] for c in view.conditions]}")
                print(f"  restrictions={[r.text[:80] for r in view.restrictions]}")
                print(f"  loss={[x.text[:80] for x in view.loss_of_benefits]}")
            print(f"merged_advantages={[a.text[:80] for a in knowledge.merged_advantages]}")
            print(f"cross_links={len(knowledge.cross_links)}")
            print("=== fin domain_views ===\n")
            from investment_engine.agents.fact_provenance import print_knowledge_trace

            print_knowledge_trace(knowledge, stage="après harmonize_knowledge")

        # Dispatch: early ResponseIntent only — never remint from search (§3.12, I18)
        response_intent = early_intent
        renderer_selection = ResponseDispatcher().select(knowledge, response_intent)
        structured_answer = renderer_selection.render(knowledge)

        # Comparaison juridique : conserver le tableau déterministe (pas de reformulation SLM)
        from investment_engine.agents.comparison_render import should_render_comparison

        force_comparison_table = should_render_comparison(original_q)

        llm_raw = None
        if (
            use_llm
            and knowledge.has_exploitable_content
            and not force_comparison_table
            and renderer_selection.is_fallback
        ):
            # SLM rédacteur — étape 5 writer-only : reçoit uniquement KnowledgeGraph.
            from investment_engine.llm_client import call_investment_llm
            from investment_engine.agents.render import append_sources_to_answer
            from investment_engine.slm_response_prompt import build_slm_writer_messages

            system_prompt, user_message, _payload = build_slm_writer_messages(
                original_q,
                knowledge,
                intent={
                    "_multi_agent": True,
                    "legal_domain": "multi",
                    "knowledge_graph": knowledge.to_dict(),
                    "speech_act": getattr(response_intent, "speech_act", "") or "",
                    "unified_intent": response_intent.unified_intent,
                    "response_format": response_intent.response_format,
                },
            )
            llm_raw, gen_ms, _model = call_investment_llm(system_prompt, user_message)
            if llm_raw and str(llm_raw).strip():
                from investment_engine.agents.fact_quality import normalize_sources
                from investment_engine.agents.render import append_sources_to_answer
                from investment_engine.response_preparation import _resolve_used_sources
                from investment_engine.compact_report import LegalFacts as _LF

                _facts = getattr(knowledge, "facts", None) or _LF()
                _articles = list(getattr(knowledge, "articles", None) or [])
                _resolved = _resolve_used_sources(llm_raw.strip(), _facts, _articles)
                candidate = append_sources_to_answer(
                    llm_raw.strip(),
                    normalize_sources(_resolved),
                )
                llm_answer = candidate
                for view in knowledge.domain_views:
                    if not view.has_content:
                        continue
                    marker = view.title.split(".", 1)[-1].strip().casefold()
                    if marker and marker not in candidate.casefold():
                        llm_answer = structured_answer
                        break
                if llm_answer is candidate and _slm_answer_is_incomplete(candidate, knowledge):
                    llm_answer = structured_answer
            else:
                llm_answer = structured_answer
            intent_debug = {
                "_multi_agent": True,
                "_use_llm": True,
                "_selected_renderer": renderer_selection.name,
            }
            intent_debug.setdefault("_debug", {})["generation_time_ms"] = gen_ms
            intent_debug["_debug"]["multi_agent_slm_once"] = True
        else:
            llm_answer = structured_answer
            intent_debug = {
                "_multi_agent": True,
                "_use_llm": False,
                "_selected_renderer": renderer_selection.name,
            }

        intent: Dict[str, Any] = dict(intent_debug)
        legal_context = _legal_context_from_articles(knowledge.articles, intent)

        rich_extraction = {
            "multi_agent": True,
            "domains": list(knowledge.domains),
            "merged": merged.to_dict(),
            "knowledge_graph": knowledge.to_dict(),
            "agents": [r.to_dict() for r in merged.agent_results],
        }

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=original_q,
        legal_domain="multi",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        legal_context=legal_context,
        explanation=(
            "Router parallèle + Fusion + Harmonizer (KnowledgeGraph) + Renderer"
            + (" + SLM rédacteur" if intent_debug.get("_use_llm") else "")
        ),
        legal_articles_count=len(legal_context.articles),
        collections_queried=knowledge.collections_queried or legal_context.collections_queried,
        investment_summary=knowledge.facts,
        articles_sent_count=len(knowledge.articles),
        retrieval_embedding_query=search_q,
        rich_extraction=rich_extraction,
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, response_intent),
    )


def _run_finance_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    control_plane,
    guidance_answers: Optional[Dict[str, str]] = None,
    profile_answers: Optional[Dict[str, str]] = None,
) -> InvestmentAnswer:
    from Query_assistant import DEBUG, print_debug_report
    from investment_engine.agents import run_finance_agent

    with _quiet_pipeline(verbose):
        agent_result = run_finance_agent(
            question,
            years=years,
            project_type=extraction.project_type or None,
            retrieval_plan=control_plane.retrieval_plan,
            response_intent=control_plane.response_intent,
            guidance_answers=guidance_answers,
            verbose=verbose,
        )
        articles = agent_result.articles
        intent = agent_result.intent
        legal_facts = agent_result.facts
        rich_extraction = agent_result.rich_extraction
        intent["_use_llm"] = use_llm

        llm_raw = None
        llm_model = "n/a"
        prompt = ""
        response_intent = control_plane.response_intent

        from investment_engine.finance_comparison_synthesis import is_finance_comparison_question

        if intent.get("_rag_cadre_no_match"):
            llm_answer = build_cadre_domain_mismatch_response(intent["_rag_cadre_no_match"])
        elif is_finance_comparison_question(question, intent):
            knowledge = _fuse_mono_agent_results(
                [agent_result], question, control_plane, profile_answers=profile_answers,
            )
            llm_answer = _dispatch_fused_knowledge(
                knowledge, response_intent, use_llm=False,
            )
        elif not has_legal_articles_for_llm(articles):
            llm_answer = NO_LEGAL_CONTEXT_RESPONSE
        elif not agent_result.has_exploitable_content:
            llm_answer = INSUFFICIENT_FINANCE_DATA_RESPONSE
        else:
            prompt = format_slm_debug_prompt(
                question, extraction, None, articles, legal_facts,
            )
            # Mono §11.6 : Agent → Fusion → KnowledgeGraph → Dispatcher (§3.12)
            knowledge = _fuse_mono_agent_results(
                [agent_result], question, control_plane, profile_answers=profile_answers,
            )
            llm_answer = _dispatch_fused_knowledge(
                knowledge, response_intent, use_llm=use_llm,
            )

        if DEBUG and not verbose:
            print_debug_report(question, intent, articles, prompt, llm_raw, llm_model)

        legal_context = _legal_context_from_articles(articles, intent)

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="finance",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        legal_context=legal_context,
        explanation="",
        legal_articles_count=len(legal_context.articles),
        collections_queried=legal_context.collections_queried,
        investment_summary=legal_facts,
        articles_sent_count=len(articles),
        retrieval_embedding_query=(
            (intent.get("_debug") or {}).get("embedding_query")
            or question
        ),
        rich_extraction=rich_extraction,
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_investment_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    control_plane,
    guidance_answers: Optional[Dict[str, str]] = None,
    profile_answers: Optional[Dict[str, str]] = None,
) -> InvestmentAnswer:
    from Query_assistant import DEBUG, print_debug_report
    from investment_engine.agents.base import AgentResult

    with _quiet_pipeline(verbose):
        brief = _build_brief_for_extraction(extraction)
        zone_info = resolve_zone(extraction.governorate) or {}

        retrieval_ctx = build_geo_aware_retrieval_context(question, extraction, brief)
        articles, intent = _run_legal_retrieval(
            question,
            years,
            retrieval_ctx.to_dict(),
            control_plane=control_plane,
            guidance_answers=guidance_answers,
            verbose=verbose,
            domain="investment",
        )
        intent["_use_llm"] = use_llm

        legal_facts = extract_legal_facts(articles, domain="investment")
        structured_report = build_final_report(extraction, brief, articles, legal_facts)
        prompt = format_slm_debug_prompt(
            question, extraction, brief, articles, legal_facts,
        )

        llm_raw = None
        llm_model = "n/a"
        if intent.get("_rag_cadre_no_match"):
            llm_answer = build_cadre_domain_mismatch_response(intent["_rag_cadre_no_match"])
        elif not has_legal_articles_for_llm(articles):
            llm_answer = NO_LEGAL_CONTEXT_RESPONSE
        else:
            agent_result = AgentResult(
                domain="investment",
                question=question,
                facts=legal_facts,
                articles=articles,
                sources=list(legal_facts.sources or []),
                rich_extraction={"structured_report": structured_report},
                intent=intent,
                has_exploitable_content=True,
            )
            # Mono §11.6 : Agent → Fusion → KnowledgeGraph → Dispatcher (§3.12)
            knowledge = _fuse_mono_agent_results(
                [agent_result], question, control_plane, profile_answers=profile_answers,
            )
            # Presentation-only attach for investment Intent renderers (not a control-plane object)
            knowledge._structured_report = structured_report  # type: ignore[attr-defined]
            llm_answer = _dispatch_fused_knowledge(
                knowledge, control_plane.response_intent, use_llm=use_llm,
            )

        # Enrichment only: append geographic suitability after legal answer.
        # Does not alter ControlPlane, RAG, Dispatcher selection, or legal text.
        from investment_engine.geographic_analysis import (
            append_geographic_analysis_to_answer,
        )

        llm_answer, geo_analysis = append_geographic_analysis_to_answer(
            llm_answer, extraction
        )

        if DEBUG and not verbose:
            print_debug_report(question, intent, articles, prompt, llm_raw, llm_model)

        legal_context = _legal_context_from_articles(articles, intent)
        explanation = generate_full_explanation(brief.coherence_result, legal_context)

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="investment",
        governorate=extraction.governorate or "",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        zone_id=zone_info.get("zone_id", "N/A"),
        zone_label=zone_info.get("zone_label", "N/A"),
        coherence_result=brief.coherence_result,
        legal_context=legal_context,
        explanation=explanation,
        legal_articles_count=len(legal_context.articles),
        collections_queried=legal_context.collections_queried,
        geographic_brief=brief,
        geographic_investment_analysis=(
            geo_analysis.to_dict() if geo_analysis is not None else None
        ),
        investment_summary=legal_facts,
        structured_report=structured_report,
        alternatives=[
            {"governorate": a.governorate, "score": a.score}
            for a in brief.alternatives
        ],
        retrieval_embedding_query=retrieval_ctx.embedding_query,
        articles_sent_count=len(articles),
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_city_recommendation_pipeline(
    question: str,
    extraction,
    verbose: bool,
    control_plane,
) -> InvestmentAnswer:
    """Classement des villes — sans RAG juridique."""
    from investment_engine.city_recommendation import (
        build_city_recommendation_answer,
        rank_cities_for_project,
        ranked_cities_to_alternatives,
    )

    ranked = rank_cities_for_project(extraction.project_type or "", top_n=5)
    llm_answer = build_city_recommendation_answer(question, extraction, ranked)

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="investment",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        explanation="Recommandation de ville (classement territorial)",
        alternatives=ranked_cities_to_alternatives(ranked),
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_location_recommendation_pipeline(
    question: str,
    extraction,
    verbose: bool,
    control_plane,
) -> InvestmentAnswer:
    """Classement des gouvernorats — sans RAG juridique."""
    from investment_engine.location_recommendation import (
        build_location_recommendation_answer,
        rank_governorates_for_project,
        ranked_to_alternatives,
    )

    ranked = rank_governorates_for_project(extraction.project_type or "", top_n=5)
    llm_answer = build_location_recommendation_answer(question, extraction, ranked)

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="investment",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        explanation="Recommandation de gouvernorat (classement géographique)",
        alternatives=ranked_to_alternatives(ranked),
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_governorate_comparison_pipeline(
    question: str,
    extraction,
    verbose: bool,
    control_plane,
) -> InvestmentAnswer:
    """Comparaison tabulaire entre gouvernorats — sans RAG juridique."""
    from investment_engine.governorate_comparison import (
        build_comparison_rows,
        build_governorate_comparison_answer,
        comparison_to_analysis,
    )

    governorates = extraction.comparison_governorates or []
    rows = build_comparison_rows(extraction.project_type or "", governorates)
    llm_answer = build_governorate_comparison_answer(
        question, extraction, governorates=governorates,
    )

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="investment",
        project_type=extraction.project_type or "",
        project_label=extraction.project_label,
        sector=extraction.sector,
        activity=extraction.activity,
        explanation="Comparaison de gouvernorats (analyse géographique)",
        alternatives=comparison_to_analysis(rows),
        comparison_kind=extraction.comparison_kind or "city",
        comparison_governorates=list(governorates),
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_dual_comparison_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    control_plane,
) -> InvestmentAnswer:
    """Comparaison A vs B — double retrieval puis tableau + résumé."""
    from Query_assistant import DEBUG, print_debug_report
    from knowledge.comparison_extraction import (
        DualComparisonSubjects,
        extract_dual_comparison_subjects,
        refine_comparison_labels,
    )
    from investment_engine.dual_comparison_synthesis import (
        build_dual_comparison_answer,
        build_dual_comparison_summaries,
    )
    from investment_engine.response_preparation import append_references

    with _quiet_pipeline(verbose):
        articles, intent = _run_legal_retrieval(
            question,
            years,
            retrieval_ctx_dict=None,
            control_plane=control_plane,
        )
        intent["_use_llm"] = use_llm

        dual_chunks = intent.get("dual_subject_chunks") or {}
        articles_a = list(dual_chunks.get("a") or [])
        articles_b = list(dual_chunks.get("b") or [])

        meta = intent.get("dual_comparison_subjects") or {}
        subjects = extract_dual_comparison_subjects(question, intent=intent)
        if meta and not subjects:
            subjects = DualComparisonSubjects(
                subject_a=meta.get("subject_a", ""),
                subject_b=meta.get("subject_b", ""),
                label_a=meta.get("label_a", "Sujet A"),
                label_b=meta.get("label_b", "Sujet B"),
            )

        if not subjects:
            return _run_finance_pipeline(
                question,
                extraction,
                years,
                use_llm,
                verbose,
                control_plane,
            )

        subjects = refine_comparison_labels(subjects)
        comparison_summaries = build_dual_comparison_summaries(
            subjects, articles_a, articles_b, question,
        )
        body = build_dual_comparison_answer(
            subjects,
            articles_a,
            articles_b,
            question,
            summaries=comparison_summaries,
        )
        # Sources : uniquement celles prouvées par les faits rendus dans body.
        # On crée un LegalFacts minimal portant la provenance des deux côtés.
        from investment_engine.compact_report import LegalFacts as _LF
        from investment_engine.response_preparation import _resolve_used_sources
        _combined_facts = _LF(
            sources=(
                list(comparison_summaries.left.facts.sources or [])
                + list(comparison_summaries.right.facts.sources or [])
            ),
            fact_provenance={
                **dict(comparison_summaries.left.facts.fact_provenance or {}),
                **dict(comparison_summaries.right.facts.fact_provenance or {}),
            },
        )
        _combined_articles = list(articles_a or []) + list(articles_b or [])
        selected_sources = _resolve_used_sources(body, _combined_facts, _combined_articles)
        llm_answer = append_references(body, selected_sources)

        if DEBUG and not verbose:
            print_debug_report(question, intent, articles, "", None, "n/a")

        legal_context = _legal_context_from_articles(articles, intent)
    collections_queried = legal_context.collections_queried
    if not collections_queried:
        collections_queried = list((intent.get("_debug") or {}).get("collections_queried") or [])

    side_a = comparison_summaries.left
    side_b = comparison_summaries.right
    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain=intent.get("legal_domain") or "finance",
        project_type="comparison",
        project_label=f"{side_a.label} vs {side_b.label}",
        legal_context=legal_context,
        explanation="Comparaison dual-subject (double retrieval + double synthèse)",
        legal_articles_count=len(legal_context.articles),
        collections_queried=collections_queried,
        investment_summary=side_a.facts,
        comparison_summaries=comparison_summaries,
        articles_sent_count=len(articles),
        retrieval_embedding_query=question,
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def _run_exchange_status_comparison_pipeline(
    question: str,
    extraction,
    years: Optional[list],
    use_llm: bool,
    verbose: bool,
    control_plane,
) -> InvestmentAnswer:
    """Comparaison résident / non-résident — double retrieval exchange + tableau définitions."""
    from Query_assistant import DEBUG, print_debug_report
    from investment_engine.exchange_synthesis import build_resident_status_comparison_answer
    from knowledge.comparison_extraction import extract_dual_comparison_subjects, refine_comparison_labels

    with _quiet_pipeline(verbose):
        articles, intent = _run_legal_retrieval(
            question,
            years,
            retrieval_ctx_dict=None,
            control_plane=control_plane,
        )
        intent["_use_llm"] = False
        intent["exchange_status_comparison"] = True
        intent["person_type"] = "unknown"
        intent["person_intent"] = "comparison"
        intent["comparison_mode"] = True

        dual_chunks = intent.get("dual_subject_chunks") or {}
        articles_resident = list(dual_chunks.get("a") or [])
        articles_non_resident = list(dual_chunks.get("b") or [])

        subjects = refine_comparison_labels(
            extract_dual_comparison_subjects(question, intent=intent)  # type: ignore[arg-type]
        )
        llm_answer = build_resident_status_comparison_answer(
            question, articles_resident, articles_non_resident,
        )

        if DEBUG and not verbose:
            print_debug_report(question, intent, articles, "", None, "n/a")

        legal_context = _legal_context_from_articles(articles, intent)
        collections_queried = legal_context.collections_queried or list(
            (intent.get("_debug") or {}).get("collections_queried") or []
        )

    analysis = GeographicCoherenceAnalysis(
        is_valid=True,
        question=question,
        legal_domain="exchange",
        project_type="comparison",
        project_label=(
            f"{subjects.label_a} vs {subjects.label_b}"
            if subjects
            else "Personne résidente vs Personne non-résidente"
        ),
        legal_context=legal_context,
        explanation="Comparaison statut résident / non-résident (Code des changes)",
        legal_articles_count=len(legal_context.articles),
        collections_queried=collections_queried,
        articles_sent_count=len(articles),
        retrieval_embedding_query=question,
    )
    return InvestmentAnswer(
        llm_answer=llm_answer,
        analysis=_with_response_intent(analysis, control_plane.response_intent),
    )


def answer_with_geographic_coherence(
    question: str,
    years: Optional[list] = None,
    use_llm: bool = True,
    *,
    return_analysis: bool = False,
    verbose: bool = False,
    profile_answers: Optional[Dict[str, str]] = None,
    control_plane=None,
) -> Union[str, InvestmentAnswer]:
    """Pipeline principal : projet localisé OU question fiscale générale.

    ``control_plane``: ControlPlaneBundle (READY → SpeechAct → Planner → Intent).
    When present, retrieval uses plan.derived_search_query; Dispatcher uses early Intent.
    """
    original_question = (
        getattr(control_plane, "original_question", None) if control_plane else None
    ) or question

    from investment_engine.retrieval_strategy import guidance_answers_from_profile

    guidance = guidance_answers_from_profile(profile_answers)
    if control_plane is None:
        from investment_engine.control_plane import prepare_control_plane

        # Same publish pipeline as CLI: extract before ControlPlane, then pass it.
        extraction = extract_investment_query(original_question)
        control_plane = prepare_control_plane(
            original_question,
            None,
            guidance,
            extraction=extraction,
        )
    else:
        extraction = extract_investment_query(original_question)

    plan = control_plane.retrieval_plan
    early_intent = control_plane.response_intent

    from Query_assistant import detect_intent
    from knowledge.comparison_extraction import extract_dual_comparison_subjects, is_year_comparison
    from knowledge.exchange_topics import is_comparaison_resident_non_resident

    intent_preview = detect_intent(
        original_question,
        response_intent=early_intent,
    )

    if is_comparaison_resident_non_resident(original_question):
        answer = _run_exchange_status_comparison_pipeline(
            original_question, extraction, years, use_llm, verbose, control_plane,
        )
        return answer if return_analysis else answer.llm_answer

    dual_subjects = extract_dual_comparison_subjects(original_question, intent=intent_preview)
    if (
        dual_subjects
        and not is_year_comparison(original_question, intent_preview)
        and not extraction.compare_governorates
    ):
        # Exchange dual A/B is supported by Query_assistant._hybrid_search_dual_subject;
        # do not block on is_exchange_question (resident/non-resident handled above).
        answer = _run_dual_comparison_pipeline(
            original_question, extraction, years, use_llm, verbose, control_plane
        )
        return answer if return_analysis else answer.llm_answer

    if not extraction.is_complete:
        analysis = GeographicCoherenceAnalysis(
            is_valid=False,
            question=original_question,
            governorate=extraction.governorate or "",
            project_type=extraction.project_type or "",
            error_message=extraction.error_message,
        )
        llm_answer = extraction.error_message
        answer = InvestmentAnswer(
            llm_answer=llm_answer,
            analysis=_with_response_intent(analysis, early_intent),
        )
        return answer if return_analysis else llm_answer

    from investment_engine.agents.router import should_use_multi_agent_router

    strategy = plan
    search_for_retrieval = plan.derived_search_query or original_question

    if should_use_multi_agent_router(
        original_question,
        extraction,
        guidance_answers=guidance,
        retrieval_plan=plan,
    ):
        answer = _run_multi_domain_pipeline(
            search_for_retrieval,
            extraction,
            years,
            use_llm,
            verbose,
            profile_answers=profile_answers,
            control_plane=control_plane,
        )
        return answer if return_analysis else answer.llm_answer

    if strategy.primary_domain == "exchange" or extraction.mode == "exchange_general":
        answer = _run_exchange_pipeline(
            original_question,
            extraction,
            years,
            use_llm,
            verbose,
            control_plane,
            guidance_answers=guidance,
            profile_answers=profile_answers,
        )
    elif extraction.mode == "recommend_city" or extraction.recommend_city:
        answer = _run_city_recommendation_pipeline(
            original_question, extraction, verbose, control_plane
        )
    elif extraction.mode == "recommend_location" or extraction.recommend_location:
        answer = _run_location_recommendation_pipeline(
            original_question, extraction, verbose, control_plane
        )
    elif extraction.mode == "compare_governorates" or extraction.compare_governorates:
        answer = _run_governorate_comparison_pipeline(
            original_question, extraction, verbose, control_plane
        )
    elif extraction.mode == "investment_project":
        answer = _run_investment_pipeline(
            original_question,
            extraction,
            years,
            use_llm,
            verbose,
            control_plane,
            guidance_answers=guidance,
            profile_answers=profile_answers,
        )
    elif strategy.primary_domain == "finance" or extraction.mode == "finance_general":
        answer = _run_finance_pipeline(
            original_question,
            extraction,
            years,
            use_llm,
            verbose,
            control_plane,
            guidance_answers=guidance,
            profile_answers=profile_answers,
        )
    elif extraction.mode == "compare_legal":
        if is_year_comparison(original_question, intent_preview):
            answer = _run_finance_pipeline(
                original_question,
                extraction,
                years,
                use_llm,
                verbose,
                control_plane,
                guidance_answers=guidance,
            )
        else:
            answer = _run_dual_comparison_pipeline(
                original_question, extraction, years, use_llm, verbose, control_plane
            )
    else:
        answer = _run_investment_pipeline(
            original_question,
            extraction,
            years,
            use_llm,
            verbose,
            control_plane,
            guidance_answers=guidance,
        )

    return answer if return_analysis else answer.llm_answer
