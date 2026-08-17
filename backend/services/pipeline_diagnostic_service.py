"""Service de diagnostic et d'inspection détaillée du pipeline RAG juridique (Mode py investissement_assistant.py --verbose)."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import sys
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("pipeline_diagnostic")


class PipelineDiagnosticService:
    """Service exécutant le pipeline avec capture complète des traces verbose, probes et métriques."""

    @classmethod
    def run_verbose_pipeline(
        cls,
        question: str,
        years: Optional[List[int]] = None,
        use_llm: bool = True,
        context: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Exécute le pipeline en mode --verbose et capture toutes les sorties console et rapports de cohérence."""
        t0 = time.perf_counter()
        question = question.strip()
        user_context = dict(context or {})

        stdout_capture = io.StringIO()
        stderr_capture = io.StringIO()

        # Import des modules de l'assistant investissement
        from investment_engine.coherence_orchestrator import answer_with_geographic_coherence
        from investment_engine.control_plane import prepare_control_plane
        from investment_engine.domain_report import coherence_analysis_to_dict
        from investment_engine.legal_clarification import READY_TO_SEARCH, analyze_question
        from investment_engine.models import InvestmentAnswer
        from investment_engine.pipeline_trace import (
            get_session,
            install_pipeline_trace_probes,
            print_full_pipeline_trace,
            reset_session,
        )
        from investment_engine.procedure_flow_trace import (
            install_procedure_flow_probe,
            print_procedure_flow_trace,
        )
        from investment_engine.procedure_trace import trace_procedure_pipeline
        from investment_engine.query_extraction import extract_investment_query

        # Réinitialisation et installation des sondes de diagnostic
        reset_session()
        install_pipeline_trace_probes()
        install_procedure_flow_probe()

        answer: Optional[InvestmentAnswer] = None
        analysis_data: Dict[str, Any] = {}
        trace_enriched = ""
        trace_search = ""
        trace_profile: Dict[str, str] = {}
        extracted_info: Dict[str, Any] = {}
        control_plane_info: Dict[str, Any] = {}

        # Capture de toutes les sorties console émises par le mode verbose
        with contextlib.redirect_stdout(stdout_capture), contextlib.redirect_stderr(stderr_capture):
            print("=" * 70)
            print(f"[VERBOSE PIPELINE RUN] Question: {question}")
            print(f"[CONFIG] Years: {years} | LLM Enabled: {use_llm}")
            print("=" * 70)

            # Étape 1 : Analyse de la question
            clarif_analysis = analyze_question(question, user_context)
            print(
                f"[DEBUG turn=1] status={clarif_analysis.status} "
                f"entities={clarif_analysis.identified_entities} "
                f"missing={clarif_analysis.missing_information}"
            )

            # Étape 2 : Extraction et Control Plane
            extraction = extract_investment_query(question)
            extracted_info = {
                "activity": getattr(extraction, "activity", None),
                "region": getattr(extraction, "region", None),
                "project_type": getattr(extraction, "project_type", None),
                "entities": getattr(extraction, "entities", []),
                "is_investment": getattr(extraction, "is_investment", False),
            }

            bundle = prepare_control_plane(
                question,
                clarif_analysis.knowledge_state,
                user_context,
                extraction=extraction,
            )

            search_question = bundle.primary_query or question
            trace_enriched = clarif_analysis.debug_paraphrase or ""
            trace_search = search_question
            trace_profile = {"__clarification_complete__": "true", **user_context}

            control_plane_info = {
                "primary_query": bundle.primary_query,
                "temporal_filter": getattr(bundle, "temporal_filter", None),
                "knowledge_state": str(clarif_analysis.knowledge_state) if clarif_analysis.knowledge_state else None,
            }

            # Étape 3 : Exécution orchestrée avec cohérence géographique et légale
            raw_answer = answer_with_geographic_coherence(
                search_question,
                years=years,
                use_llm=use_llm,
                return_analysis=True,
                verbose=True,
                profile_answers=trace_profile,
                control_plane=bundle,
            )

            if isinstance(raw_answer, InvestmentAnswer):
                answer = raw_answer
            elif hasattr(raw_answer, "llm_answer"):
                answer = raw_answer

            # Étape 4 : Impression de la trace complète du pipeline
            print("\n" + "=" * 70)
            print("RAPPORT TRACE DU PIPELINE COMPLET")
            print("=" * 70)
            try:
                print_full_pipeline_trace(
                    question=question,
                    answer=answer,
                    context=user_context,
                    enriched_question=trace_enriched,
                    search_question=trace_search,
                )
            except Exception as e:
                print(f"[Trace warning] {e}")

            try:
                print_procedure_flow_trace()
            except Exception as e:
                print(f"[Procedure flow warning] {e}")

            try:
                trace_procedure_pipeline(
                    question,
                    context=user_context,
                    enriched_question=trace_enriched,
                    search_question=trace_search,
                    profile_answers=trace_profile,
                    answer=answer,
                )
            except Exception as e:
                print(f"[Procedure trace warning] {e}")

            # Étape 5 : Rapport de cohérence JSON
            if answer is not None and getattr(answer, "analysis", None):
                try:
                    analysis_data = coherence_analysis_to_dict(answer.analysis)
                    print("\n" + "=" * 70)
                    print("RAPPORT DE COHERENCE (JSON)")
                    print("=" * 70)
                    print(json.dumps(analysis_data, ensure_ascii=False, indent=2))
                except Exception as e:
                    print(f"[Analysis serialization warning] {e}")

        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        # Concaténation des sorties console pour le rendu terminal
        full_terminal_output = stdout_capture.getvalue()
        stderr_output = stderr_capture.getvalue()
        if stderr_output:
            full_terminal_output += "\n--- STDERR / DEBUG ---\n" + stderr_output

        # Récupération des facts & sources depuis la session trace
        trace_session = get_session()
        chunks_retrieved = getattr(trace_session, "chunks", [])
        facts_extracted = getattr(trace_session, "facts", [])
        sources_list = getattr(trace_session, "sources", [])

        llm_text = ""
        if answer:
            llm_text = answer.llm_answer or ""
        elif isinstance(raw_answer, str):
            llm_text = raw_answer

        return {
            "question": question,
            "answer": llm_text,
            "raw_terminal_trace": full_terminal_output,
            "analysis_json": analysis_data,
            "extracted_info": extracted_info,
            "control_plane_info": control_plane_info,
            "chunks_count": len(chunks_retrieved),
            "chunks": chunks_retrieved[:15],
            "facts_count": len(facts_extracted),
            "facts": facts_extracted[:15],
            "sources": sources_list,
            "execution_time_ms": round(elapsed_ms, 2),
            "success": True,
        }
