"""Routeur multi-agents — registre générique + exécution parallèle.

Chaque agent ne fait que : Retrieval → Reranking → Extraction → Structuration.
Aucun agent n'appelle le SLM.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from investment_engine.agents.base import AgentResult
from investment_engine.agents import change_agent, company_agent, finance_agent, investment_agent
from investment_engine.domain_detection import DOMAIN_ORDER, LegalDomain

AgentRunner = Callable[..., AgentResult]

_log = logging.getLogger(__name__)

# Registre extensible — ajouter un domaine = une ligne
AGENT_REGISTRY: Dict[str, AgentRunner] = {
    "finance": finance_agent.run,
    "investment": investment_agent.run,
    "exchange": change_agent.run,
    "company": company_agent.run,
}

# Modes that force mono execution (R9 / I16)
_MULTI_BLOCKING_FORBID_MODES = frozenset({"multi", "multi_agent"})


def register_agent(domain: str, runner: AgentRunner) -> None:
    """Enregistre un agent (ex. customs) sans modifier le routeur."""
    AGENT_REGISTRY[domain] = runner


def _sort_results(results: List[AgentResult]) -> List[AgentResult]:
    order = {d: i for i, d in enumerate(DOMAIN_ORDER)}
    return sorted(results, key=lambda r: order.get(r.domain, 99))


def _forbid_modes(retrieval_plan: Any) -> Tuple[str, ...]:
    return tuple(getattr(retrieval_plan, "forbid_modes", None) or ())


def _log_forbid_skip(mode: str, reason: str) -> None:
    """Telemetry only — does not change Planner policy or domains."""
    _log.info("Router honor forbid_mode=%s reason=%s", mode, reason)


def honor_forbid_modes_for_multi(retrieval_plan: Any) -> bool:
    """Return whether multi-agent execution is allowed under plan.forbid_modes (I16).

    Planner remains SoT for domains and multi_agent; Router never overrides policy
    silently — every forbid_mode is consulted and logged when it blocks a path.
    """
    forbid = _forbid_modes(retrieval_plan)
    allow_multi = bool(getattr(retrieval_plan, "multi_agent", False))

    for mode in forbid:
        if mode in _MULTI_BLOCKING_FORBID_MODES:
            if allow_multi:
                _log_forbid_skip(mode, "skip_multi_execution")
            allow_multi = False
        elif mode == "tre_general_avantages":
            # Forbidden path: TRE general avantages escalation. Planner may still
            # authorize genuine multi for non-TRE-avantages domain needs via
            # multi_agent; Router records the forbid and never invents that path.
            _log_forbid_skip(mode, "skip_tre_general_avantages_path")
        else:
            _log_forbid_skip(mode, "skip_unknown_forbidden_path")

    return allow_multi


def _active_domains_honoring_forbid(
    retrieval_plan: Any,
    detected: Sequence[str],
) -> List[str]:
    """Select agents from plan.domains while honoring forbid_modes (no domain rewrite)."""
    active = [d for d in detected if d in AGENT_REGISTRY]
    if not active:
        active = list(retrieval_plan.domains) if retrieval_plan.domains else ["finance"]
        active = [d for d in active if d in AGENT_REGISTRY] or ["finance"]

    forbid = _forbid_modes(retrieval_plan)
    if not forbid:
        return active

    # Always consult every forbid_mode (logging + multi gate). Collapse active
    # agents only when a mode explicitly forbids multi execution (R9).
    honor_forbid_modes_for_multi(retrieval_plan)
    blocks_multi = any(mode in _MULTI_BLOCKING_FORBID_MODES for mode in forbid)
    if blocks_multi and len(active) > 1:
        primary = getattr(retrieval_plan, "primary_domain", None) or active[0]
        collapsed = [primary] if primary in AGENT_REGISTRY else [active[0]]
        for mode in forbid:
            if mode in _MULTI_BLOCKING_FORBID_MODES:
                _log_forbid_skip(mode, f"collapse_active_agents_to_{collapsed[0]}")
        return collapsed
    return active


def _invoke_agent(
    domain: str,
    question: str,
    *,
    years: Optional[list],
    project_type: Optional[str],
    retrieval_plan: Any,
    response_intent: Any,
    guidance_answers: Optional[Dict[str, str]] = None,
    verbose: bool = False,
) -> AgentResult:
    from knowledge.cumulative_benefits import enrich_cumulative_retrieval_query

    effective_question = (
        retrieval_plan.original_question
        if retrieval_plan is not None
        else enrich_cumulative_retrieval_query(question)
    )
    runner = AGENT_REGISTRY[domain]
    kwargs: Dict[str, Any] = {
        "years": years,
        "retrieval_plan": retrieval_plan,
        "response_intent": response_intent,
        "guidance_answers": guidance_answers,
        "verbose": verbose,
    }
    if domain == "finance":
        kwargs["project_type"] = project_type
    return runner(effective_question, **kwargs)


def run_agents(
    question: str,
    *,
    years: Optional[list] = None,
    domains: Optional[List[LegalDomain]] = None,
    project_type: Optional[str] = None,
    max_workers: Optional[int] = None,
    guidance_answers: Optional[Dict[str, str]] = None,
    verbose: bool = False,
    retrieval_plan: Any = None,
    response_intent: Any = None,
) -> List[AgentResult]:
    """Détecte les domaines et lance les agents du registre (parallèle si > 1).

    When ``retrieval_plan`` is provided, it is the SoT (no divergent rebuild).
    ``domains`` kwarg is ignored — plan.domains is authoritative (I14).
    """
    del domains  # plan.domains is SoT; do not accept a divergent override
    from investment_engine.retrieval_strategy import (
        print_rag_debug,
        rag_debug_enabled,
    )

    if retrieval_plan is None:
        raise ValueError("run_agents requires the published RetrievalPlan")
    if response_intent is None:
        raise ValueError("run_agents requires the published ResponseIntent")

    strategy = retrieval_plan
    search_question = (
        getattr(strategy, "derived_search_query", None)
        or getattr(strategy, "enriched_query", None)
        or question
    )
    detected = list(strategy.domains)
    active = _active_domains_honoring_forbid(retrieval_plan, detected)

    if rag_debug_enabled(verbose):
        print_rag_debug(
            strategy,
            collections=[f"agent:{d}" for d in active],
            stage="router.run_agents",
        )

    if len(active) == 1:
        return [
            _invoke_agent(
                active[0],
                search_question,
                years=years,
                project_type=project_type,
                retrieval_plan=retrieval_plan,
                response_intent=response_intent,
                guidance_answers=guidance_answers,
                verbose=verbose,
            )
        ]

    workers = max_workers or min(len(active), len(AGENT_REGISTRY))
    results: List[AgentResult] = []

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                _invoke_agent,
                domain,
                search_question,
                years=years,
                project_type=project_type,
                retrieval_plan=retrieval_plan,
                response_intent=response_intent,
                guidance_answers=guidance_answers,
                verbose=verbose,
            ): domain
            for domain in active
        }
        for future in as_completed(futures):
            results.append(future.result())

    return _sort_results(results)


# Alias stable pour l'orchestrateur / tests
route_and_run = run_agents


def should_use_multi_agent_router(
    question: str,
    extraction,
    guidance_answers: Optional[Dict[str, str]] = None,
    *,
    retrieval_plan: Any = None,
) -> bool:
    """True si la question multi-domaine doit passer par le routeur parallèle.

    When ``retrieval_plan`` is present: honor plan.multi_agent / forbid_modes only
    (Planner SoT; does not re-read extraction). When absent: compatibility path
    using ``is_specialized_mono_extraction`` + multi-domain detection.
    """
    del guidance_answers  # routing uses published plan when present
    if retrieval_plan is not None:
        return honor_forbid_modes_for_multi(retrieval_plan)

    # Compatibility only when no published plan exists. Production always
    # supplies RetrievalPlan; no plan is constructed here.
    from investment_engine.domain_detection import is_multi_domain_question
    from investment_engine.query_extraction import is_specialized_mono_extraction

    if not is_multi_domain_question(question):
        return False
    if is_specialized_mono_extraction(extraction):
        return False
    return True
