#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI assistant investissement — Legal Reasoning Clarification Engine (Phase 8 v2)."""

from __future__ import annotations

import argparse
import io
import json
import sys
from typing import Dict, Optional

# Force UTF-8 sur stdout/stderr pour éviter UnicodeEncodeError sur Windows (cp1252)
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from investment_engine.coherence_orchestrator import answer_with_geographic_coherence
from investment_engine.domain_report import coherence_analysis_to_dict
from investment_engine.models import InvestmentAnswer
from investment_engine.orchestrator import answer_with_investment_context, report_to_json
from investment_engine.legal_clarification import (
    READY_TO_SEARCH,
    ClarificationQuestion,
    analyze_question,
)


# ---------------------------------------------------------------------------
# Helpers CLI
# ---------------------------------------------------------------------------

def _choose_option(q: ClarificationQuestion, turn: int) -> Optional[str]:
    """Affiche UNE question et lit la réponse de l'utilisateur."""
    if turn == 1:
        print(
            "\nLa réponse dépend d'informations qui ne figurent pas dans votre question.\n"
            "Pour vous orienter vers les textes juridiques les plus adaptés, "
            "pouvez-vous préciser ?\n"
        )
    else:
        print()

    print(q.prompt)
    for idx, opt in enumerate(q.options, 1):
        print(f"  {idx}. {opt}")
    print()

    raw = input("Votre choix (numéro ou texte) : ").strip()
    if not raw:
        return None

    if raw.isdigit():
        idx = int(raw) - 1
        if 0 <= idx < len(q.options):
            return q.options[idx]

    # Correspondance textuelle souple
    raw_lower = raw.lower()
    for opt in q.options:
        if raw_lower in opt.lower() or opt.lower() in raw_lower:
            return opt

    # Retourner tel quel si aucune correspondance (l'utilisateur a tapé en clair)
    return raw


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Assistant investissement — réponse conversationnelle",
    )
    parser.add_argument("question", nargs="?", default=None)
    parser.add_argument("--years", nargs="*", type=int, default=None)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--legacy", action="store_true")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Affiche debug, JSON et statistiques (développement uniquement)",
    )
    args = parser.parse_args()

    question = args.question or input("\nVotre question : ").strip()
    if not question:
        print("Erreur : question vide.", file=sys.stderr)
        sys.exit(1)

    # ------------------------------------------------------------------
    # Mode legacy (sans clarification engine)
    # ------------------------------------------------------------------
    if args.legacy:
        response, analysis = answer_with_investment_context(
            question, years=args.years, use_llm=not args.no_llm, return_analysis=True,
        )
        print(response)
        if args.verbose:
            print()
            print("=" * 60)
            print("RAPPORT LEGACY")
            print("=" * 60)
            print(report_to_json(analysis.report) if analysis.report else analysis.detection_reason)
        return

    # ------------------------------------------------------------------
    # Boucle de raisonnement adaptatif
    # ------------------------------------------------------------------
    context: Dict[str, str] = {}
    answer: Optional[InvestmentAnswer] = None
    max_turns = 10
    # Diagnostic --verbose uniquement (aucun impact fonctionnel)
    if args.verbose:
        from investment_engine.pipeline_trace import install_pipeline_trace_probes
        from investment_engine.procedure_flow_trace import install_procedure_flow_probe

        install_pipeline_trace_probes()
        install_procedure_flow_probe()
    trace_enriched = ""
    trace_search = ""
    trace_profile: Dict[str, str] = {}

    for turn in range(1, max_turns + 1):
        analysis = analyze_question(question, context)

        if args.verbose:
            print(f"\n[DEBUG turn={turn}] status={analysis.status} "
                  f"entities={analysis.identified_entities} "
                  f"missing={analysis.missing_information}", file=sys.stderr)

        if analysis.status == READY_TO_SEARCH:
            # Architecture §2 / I02 / D3:
            # Clarification NEVER builds production search queries.
            # debug_paraphrase (enriched_question) must not bind as search.
            from investment_engine.control_plane import prepare_control_plane
            from investment_engine.query_extraction import extract_investment_query

            # STEP 1+2: extract before ControlPlane, then pass real InvestmentExtraction.
            extraction = extract_investment_query(question)

            bundle = prepare_control_plane(
                question,
                analysis.knowledge_state,
                context,
                extraction=extraction,
            )
            search_question = bundle.primary_query
            trace_enriched = analysis.debug_paraphrase or ""
            trace_search = search_question
            trace_profile = {"__clarification_complete__": "true", **context}
            # Le sentinel __clarification_complete__ désactive le gate legal_profile
            # dans harmonize.py pour éviter une seconde demande de clarification.
            answer = answer_with_geographic_coherence(
                search_question,
                years=args.years,
                use_llm=not args.no_llm,
                return_analysis=True,
                verbose=args.verbose,
                profile_answers={
                    "__clarification_complete__": "true",
                    **context,
                },
                control_plane=bundle,
            )
            print(answer.llm_answer)
            break

        # NEED_CLARIFICATION — poser UNE seule question
        next_q = analysis.next_question
        if next_q is None:
            # Fail-safe : still use control plane (original as primary_query)
            from investment_engine.control_plane import prepare_control_plane
            from investment_engine.query_extraction import extract_investment_query

            # STEP 1+2: extract before ControlPlane, then pass real InvestmentExtraction.
            extraction = extract_investment_query(question)

            bundle = prepare_control_plane(
                question,
                analysis.knowledge_state,
                context,
                extraction=extraction,
            )
            search_question = bundle.primary_query
            trace_enriched = analysis.debug_paraphrase or ""
            trace_search = search_question
            trace_profile = {"__clarification_complete__": "true", **context}
            answer = answer_with_geographic_coherence(
                search_question,
                years=args.years,
                use_llm=not args.no_llm,
                return_analysis=True,
                verbose=args.verbose,
                profile_answers={
                    "__clarification_complete__": "true",
                    **context,
                },
                control_plane=bundle,
            )
            print(answer.llm_answer)
            break

        chosen = _choose_option(next_q, turn)
        if chosen is None:
            print("Choix invalide ou vide. Arrêt.", file=sys.stderr)
            break

        context[next_q.field_id] = chosen

    # ------------------------------------------------------------------
    # Rapport verbose
    # ------------------------------------------------------------------
    if args.verbose:
        from investment_engine.pipeline_trace import print_full_pipeline_trace
        from investment_engine.procedure_flow_trace import print_procedure_flow_trace
        from investment_engine.procedure_trace import trace_procedure_pipeline

        print_full_pipeline_trace(
            question=question,
            answer=answer,
            context=context,
            enriched_question=trace_enriched,
            search_question=trace_search,
        )
        print_procedure_flow_trace()
        trace_procedure_pipeline(
            question,
            context=context,
            enriched_question=trace_enriched,
            search_question=trace_search,
            profile_answers=trace_profile,
            answer=answer,
        )

    if args.verbose and answer is not None and answer.analysis:
        print()
        print("=" * 60)
        print("RAPPORT COHERENCE (JSON — verbose)")
        print("=" * 60)
        print(json.dumps(coherence_analysis_to_dict(answer.analysis), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
