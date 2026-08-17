"""Sélection centralisée du renderer de réponse.

Le dispatcher ne prend aucune décision juridique : il choisit un callable à
partir du ResponseIntent et de la disponibilité des données déjà construites.

Contrat §3.12 : le renderer nommé par ResponseIntent est autoritaire. Le repli
n'est permis que si le renderer est absent du registre ou s'il déclare
explicitement son inéligibilité. La sélection ne se fait jamais par domaine.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from investment_engine.agents.procedure_render import (
    has_procedure_steps,
    procedure_steps_renderer,
)
from investment_engine.agents.render import render_knowledge_graph
from investment_engine.response_intent import ResponseIntent

Renderer = Callable[[Any], str]
Eligibility = Callable[[Any, ResponseIntent], bool]

_log = logging.getLogger(__name__)

# Alias de nom vers le renderer concret de la même famille (§5, I33).
_RENDERER_ALIASES: Dict[str, str] = {
    "exchange_steps_renderer": "procedure_steps_renderer",
    # Format-family names → existing implementations (no new renderer logic).
    "finance_yes_no_renderer": "prepare_finance_answer",
    "investment_yes_no_renderer": "investment_structured_report_renderer",
}


def _canonical_renderer(name: str) -> str:
    return _RENDERER_ALIASES.get(name, name)


@dataclass(frozen=True)
class RendererRegistration:
    renderer: Renderer
    eligible: Eligibility


@dataclass(frozen=True)
class RendererSelection:
    """Résultat explicite de sélection, testable sans exécuter le renderer."""

    name: str
    renderer: Renderer
    is_fallback: bool
    requested: str = ""
    fallback_reason: str = ""

    def render(self, knowledge: Any) -> str:
        return self.renderer(knowledge)


def _procedure_is_eligible(knowledge: Any, intent: ResponseIntent) -> bool:
    return (
        intent.unified_intent == "procedure"
        and intent.response_format == "steps"
        and _canonical_renderer(intent.renderer) == "procedure_steps_renderer"
        and has_procedure_steps(knowledge)
    )


# ---------------------------------------------------------------------------
# Renderers exchange — réutilisation stricte des implémentations existantes
# ---------------------------------------------------------------------------

def _knowledge_articles(knowledge: Any) -> List[Dict[str, Any]]:
    return list(getattr(knowledge, "articles", None) or [])


def _exchange_articles_first(knowledge: Any) -> List[Dict[str, Any]]:
    """Code des changes d'abord ; les textes de finances restent en appoint."""
    from investment_engine.llm_context import is_exchange_law_article

    articles = _knowledge_articles(knowledge)
    exchange = [a for a in articles if is_exchange_law_article(a)]
    if not exchange:
        return articles
    others = [a for a in articles if not is_exchange_law_article(a)]
    return exchange + others


def _knowledge_facts(knowledge: Any) -> Any:
    from investment_engine.compact_report import LegalFacts

    return getattr(knowledge, "facts", None) or LegalFacts()


def _with_sources(body: str, knowledge: Any, articles: Optional[List[Any]] = None) -> str:
    """Ajoute les sources PROUVÉES par le body — jamais knowledge.sources en brut."""
    from investment_engine.response_preparation import _resolve_used_sources
    from investment_engine.agents.render import append_sources_to_answer
    from investment_engine.compact_report import LegalFacts as _LF

    facts = _knowledge_facts(knowledge)
    resolved = _resolve_used_sources(body, facts, articles or _knowledge_articles(knowledge))
    if resolved:
        # append_sources_to_answer utilise le format **Sources principales**
        # (groupé par domaine) — cohérent avec le style exchange
        return append_sources_to_answer(body, resolved)
    return body


def _exchange_yes_no_renderer(knowledge: Any) -> str:
    from investment_engine.exchange_format_renderers import build_exchange_yes_no_answer

    articles = _exchange_articles_first(knowledge)
    body = build_exchange_yes_no_answer(
        _knowledge_facts(knowledge),
        str(getattr(knowledge, "question", "") or ""),
        articles,
    )
    return _with_sources(body, knowledge, articles)


def _exchange_definition_renderer(knowledge: Any) -> str:
    from investment_engine.exchange_format_renderers import build_exchange_definition_answer

    articles = _exchange_articles_first(knowledge)
    body = build_exchange_definition_answer(
        _knowledge_facts(knowledge),
        str(getattr(knowledge, "question", "") or ""),
        articles,
    )
    return _with_sources(body, knowledge, articles)


def _has_exchange_evidence(knowledge: Any) -> bool:
    """Le renderer exchange exige des textes de change exploitables."""
    from investment_engine.llm_context import is_exchange_law_article

    if any(is_exchange_law_article(a) for a in _knowledge_articles(knowledge)):
        return True
    for view in getattr(knowledge, "domain_views", None) or []:
        if getattr(view, "domain", None) == "exchange" and getattr(view, "has_content", False):
            return True
    return "exchange" in (getattr(knowledge, "domains", None) or [])


def _exchange_yes_no_is_eligible(knowledge: Any, intent: ResponseIntent) -> bool:
    return (
        intent.renderer == "exchange_yes_no_renderer"
        and intent.response_format == "yes_no"
        and _has_exchange_evidence(knowledge)
    )


def _exchange_definition_is_eligible(knowledge: Any, intent: ResponseIntent) -> bool:
    return (
        intent.renderer == "exchange_definition_renderer"
        and _has_exchange_evidence(knowledge)
    )


def _prepare_finance_answer_renderer(knowledge: Any) -> str:
    """Renderer Intent « prepare_finance_answer » — réutilise l'implémentation existante."""
    from investment_engine.response_preparation import prepare_finance_answer

    return prepare_finance_answer(
        None,
        _knowledge_facts(knowledge),
        str(getattr(knowledge, "question", "") or ""),
        _knowledge_articles(knowledge),
        extraction=None,
        intent={},
    )


def _prepare_finance_answer_is_eligible(knowledge: Any, intent: ResponseIntent) -> bool:
    if _canonical_renderer(intent.renderer) != "prepare_finance_answer":
        return False
    facts = _knowledge_facts(knowledge)
    return bool(
        getattr(knowledge, "has_exploitable_content", False)
        or _knowledge_articles(knowledge)
        or getattr(facts, "sources", None)
    )


def _investment_structured_report_renderer(knowledge: Any) -> str:
    """Renderer Intent investissement — réutilise prepare_investor_answer.

    Les sources affichées sont uniquement celles prouvées par le body produit
    (fact_provenance ou empreinte textuelle). Jamais knowledge.sources en brut.
    """
    from investment_engine.response_preparation import prepare_investor_answer

    report = getattr(knowledge, "_structured_report", None)
    if not isinstance(report, dict):
        facts = _knowledge_facts(knowledge)
        report = {
            "facts": facts.to_dict() if hasattr(facts, "to_dict") else {},
        }
    # Générer le body sans passer de sources — finalize_investment_footer
    # les ajouterait sans vérification de provenance.
    body_raw = prepare_investor_answer(
        None,
        report,
        str(getattr(knowledge, "question", "") or ""),
        sources=None,  # ← pas de sources brutes
    )
    # Résoudre les sources réellement prouvées par le body.
    from investment_engine.response_preparation import _resolve_used_sources
    from investment_engine.legal_references import append_references
    _facts = _knowledge_facts(knowledge)
    _articles = _knowledge_articles(knowledge)
    resolved = _resolve_used_sources(body_raw, _facts, _articles)
    if resolved:
        return append_references(body_raw, resolved)
    return body_raw


def _investment_structured_report_is_eligible(knowledge: Any, intent: ResponseIntent) -> bool:
    return _canonical_renderer(intent.renderer) in (
        "investment_structured_report_renderer",
        "investment_score_renderer",
    ) and bool(
        getattr(knowledge, "has_exploitable_content", False)
        or _knowledge_articles(knowledge)
    )


class ResponseDispatcher:
    """Registre de renderers : sélection uniquement depuis ResponseIntent (§3.12)."""

    DEFAULT_RENDERER = "knowledge_renderer"

    def __init__(self) -> None:
        self._registry: Dict[str, RendererRegistration] = {
            "procedure_steps_renderer": RendererRegistration(
                renderer=procedure_steps_renderer,
                eligible=_procedure_is_eligible,
            ),
            "exchange_yes_no_renderer": RendererRegistration(
                renderer=_exchange_yes_no_renderer,
                eligible=_exchange_yes_no_is_eligible,
            ),
            "exchange_definition_renderer": RendererRegistration(
                renderer=_exchange_definition_renderer,
                eligible=_exchange_definition_is_eligible,
            ),
            "prepare_finance_answer": RendererRegistration(
                renderer=_prepare_finance_answer_renderer,
                eligible=_prepare_finance_answer_is_eligible,
            ),
            "investment_structured_report_renderer": RendererRegistration(
                renderer=_investment_structured_report_renderer,
                eligible=_investment_structured_report_is_eligible,
            ),
            "investment_score_renderer": RendererRegistration(
                renderer=_investment_structured_report_renderer,
                eligible=_investment_structured_report_is_eligible,
            ),
        }

    def select(self, knowledge: Any, intent: ResponseIntent) -> RendererSelection:
        selection = self._select_from_intent(knowledge, intent)
        # I33 telemetry only — never changes selection
        try:
            from investment_engine.architecture_canaries import observe_dispatcher_canaries

            observe_dispatcher_canaries(
                response_intent=intent,
                selected_renderer=selection.name,
                is_fallback=selection.is_fallback,
            )
        except Exception:
            pass
        return selection

    def _select_from_intent(
        self,
        knowledge: Any,
        intent: ResponseIntent,
    ) -> RendererSelection:
        requested = intent.renderer
        canonical = _canonical_renderer(requested)
        registration = self._registry.get(canonical)

        if registration is not None and registration.eligible(knowledge, intent):
            return RendererSelection(
                name=canonical,
                renderer=registration.renderer,
                is_fallback=False,
                requested=requested,
            )

        reason = (
            "renderer_not_registered"
            if registration is None
            else "renderer_reported_not_eligible"
        )
        _log.info(
            "dispatcher fallback requested=%s reason=%s format=%s",
            requested,
            reason,
            intent.response_format,
        )
        return RendererSelection(
            name=self.DEFAULT_RENDERER,
            renderer=render_knowledge_graph,
            is_fallback=True,
            requested=requested,
            fallback_reason=reason,
        )


__all__ = [
    "RendererRegistration",
    "RendererSelection",
    "ResponseDispatcher",
]
