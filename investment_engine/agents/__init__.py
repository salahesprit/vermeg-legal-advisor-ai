"""Agents juridiques spécialisés — retrieval + extraction par domaine.

Architecture :
  detect_domains → Router (AGENT_REGISTRY) → agents en parallèle
  → Fusion (MergedResult) → Harmonizer (KnowledgeGraph) → Renderer → (SLM rédacteur)
"""

from investment_engine.agents.base import (
    AgentResult,
    Conflict,
    CoverageReport,
    CrossReference,
    KnowledgeGraph,
    LegalEvent,
    LegalFactEntry,
    MergedResult,
    ProjectContext,
)
from investment_engine.agents.change_agent import run as run_change_agent
from investment_engine.agents.finance_agent import run as run_finance_agent
from investment_engine.agents.harmonize import harmonize_knowledge
from investment_engine.agents.investment_agent import run as run_investment_agent
from investment_engine.agents.merge import merge_agent_results
from investment_engine.agents.render import render_knowledge_graph, render_merged_result
from investment_engine.agents.router import (
    AGENT_REGISTRY,
    register_agent,
    route_and_run,
    run_agents,
    should_use_multi_agent_router,
)

__all__ = [
    "AGENT_REGISTRY",
    "AgentResult",
    "Conflict",
    "CoverageReport",
    "CrossReference",
    "KnowledgeGraph",
    "LegalEvent",
    "LegalFactEntry",
    "MergedResult",
    "ProjectContext",
    "harmonize_knowledge",
    "merge_agent_results",
    "register_agent",
    "render_knowledge_graph",
    "render_merged_result",
    "route_and_run",
    "run_agents",
    "run_change_agent",
    "run_finance_agent",
    "run_investment_agent",
    "should_use_multi_agent_router",
]
