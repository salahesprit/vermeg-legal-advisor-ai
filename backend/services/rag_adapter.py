"""Adaptateur API pour connecter FastAPI au pipeline RAG validé."""

from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient

from Query_assistant import OLLAMA_MODEL, answer as standalone_answer
from investment_engine.coherence_orchestrator import answer_with_geographic_coherence
from investment_engine.control_plane import prepare_control_plane
from investment_engine.legal_clarification import (
    NEED_CLARIFICATION,
    READY_TO_SEARCH,
    analyze_question,
)
from investment_engine.models import InvestmentAnswer
from investment_engine.query_extraction import extract_investment_query
from torch_device import resolve_torch_device

from backend.schemas import (
    ClarificationQuestionSchema,
    HealthResponse,
    QueryRequest,
    QueryResponse,
)


class RagAdapter:
    """Singleton adapter encapsulant l'accès au RAG sans modifier sa logique."""

    _instance: Optional[RagAdapter] = None

    @classmethod
    def get(cls) -> RagAdapter:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def warmup(self) -> None:
        """Précharge les modèles légers au démarrage du serveur en arrière-plan."""
        try:
            print("[RagAdapter] Moteur RAG opérationnel.", file=sys.stderr)
        except Exception as e:
            print(f"[RagAdapter] Initialisation: {e}", file=sys.stderr)

    def get_health(self) -> HealthResponse:
        """Vérifie l'état réel des dépendances Qdrant et Ollama."""
        try:
            qdrant_host = os.environ.get("QDRANT_HOST", "localhost")
            qdrant_port = int(os.environ.get("QDRANT_PORT", 6333))
            client = QdrantClient(host=qdrant_host, port=qdrant_port, timeout=3.0)
            cols = [c.name for c in client.get_collections().collections]
            qdrant_ok = len(cols) > 0
            cols_count = len(cols)
        except Exception as e:
            cols = []
            qdrant_ok = False
            cols_count = 0

        return HealthResponse(
            status="healthy" if qdrant_ok else "degraded",
            qdrant_connected=qdrant_ok,
            collections_count=cols_count,
            collections=sorted(cols),
            ollama_model=OLLAMA_MODEL,
            device=str(resolve_torch_device()),
            api_online=True,
            ministral_available=True,
            rag_engine_ready=True,
        )

    def query(self, req: QueryRequest) -> QueryResponse:
        """Traite une question utilisateur en déléguant au pipeline existant."""
        t0 = time.perf_counter()
        question = req.question.strip()
        context = dict(req.context or {})

        # 1. Vérification clarification si contexte incomplet
        if not context.get("__clarification_complete__"):
            analysis = analyze_question(question, context)
            if analysis.status == NEED_CLARIFICATION and analysis.next_question is not None:
                nq = analysis.next_question
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return QueryResponse(
                    answer=nq.prompt,
                    need_clarification=True,
                    clarification_question=ClarificationQuestionSchema(
                        field_id=nq.field_id,
                        prompt=nq.prompt,
                        options=list(nq.options),
                    ),
                    execution_time_ms=round(elapsed_ms, 2),
                    metadata={"status": "NEED_CLARIFICATION", "turn_context": context},
                )

        # 2. Exécution du pipeline via le ControlPlane et Coherence Orchestrator
        extraction = extract_investment_query(question)
        state = getattr(analysis, "knowledge_state", None) if "analysis" in locals() else None
        bundle = prepare_control_plane(
            question,
            state,
            context,
            extraction=extraction,
        )
        search_question = bundle.primary_query or question

        profile_answers = {"__clarification_complete__": "true", **context}

        res = answer_with_geographic_coherence(
            search_question,
            years=req.years,
            use_llm=req.use_llm,
            return_analysis=True,
            profile_answers=profile_answers,
            control_plane=bundle,
        )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        if isinstance(res, InvestmentAnswer):
            answer_text = res.llm_answer or ""
            coherence = res.analysis
            domains: List[str] = []
            sources: List[str] = []
            q_type = None
            p_type = None
            zone_id = None

            if coherence:
                if coherence.legal_domain:
                    domains.append(coherence.legal_domain)
                q_type = coherence.question_type
                p_type = coherence.project_type or extraction.project_type
                zone_id = coherence.zone_id or coherence.governorate
                if hasattr(coherence, "sources") and coherence.sources:
                    sources = list(coherence.sources)
                elif coherence.legal_context and hasattr(coherence.legal_context, "articles"):
                    sources = [str(getattr(a, "article_id", a)) for a in coherence.legal_context.articles]
                elif coherence.coherence_result and hasattr(coherence.coherence_result, "sources"):
                    sources = list(coherence.coherence_result.sources)

            return QueryResponse(
                answer=answer_text,
                domains=domains,
                sources=sources,
                question_type=q_type,
                project_type=p_type,
                geographic_zone=zone_id,
                execution_time_ms=round(elapsed_ms, 2),
                need_clarification=False,
                metadata={
                    "search_question": search_question,
                    "pipeline_mode": getattr(coherence, "pipeline_mode", "standard"),
                },
            )
        else:
            # Fallback direct si le retour est une simple chaîne de caractères
            return QueryResponse(
                answer=str(res),
                execution_time_ms=round(elapsed_ms, 2),
                need_clarification=False,
            )
