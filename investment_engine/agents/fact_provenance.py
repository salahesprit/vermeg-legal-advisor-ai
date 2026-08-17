"""Traçabilité et purge des faits juridiques sans parent chunk / avantage.

Règle : Condition → Avantage → Chunk → Article → Collection.
Sans avantage retenu dans une vue domaine, aucune condition / limite / risque
orphelin ne doit subsister.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from investment_engine.agents.base import DomainKnowledge, LegalFactEntry


def fact_has_article_source(entry: LegalFactEntry) -> bool:
    """True si le fait cite au moins une source article / texte indexé."""
    return bool(entry.sources)


def prune_orphan_domain_view(view: DomainKnowledge) -> DomainKnowledge:
    """Supprime conditions/limites sans avantage parent dans la vue."""
    if view.advantages:
        return view

    view.conditions = []
    view.loss_of_benefits = []
    view.restrictions = []
    view.sanctions = []

    # Obligations change : uniquement si sources explicites
    if view.domain == "exchange":
        view.obligations = [
            o for o in (view.obligations or []) if fact_has_article_source(o)
        ]
    else:
        view.obligations = []

    return view


def prune_orphan_domain_views(views: Sequence[DomainKnowledge]) -> List[DomainKnowledge]:
    return [prune_orphan_domain_view(v) for v in (views or [])]


def trace_domain_view(view: DomainKnowledge) -> Dict[str, Any]:
    """Rapport de traçabilité pour debug (RAG_DEBUG / verbose)."""

    def _entry_trace(e: LegalFactEntry, kind: str) -> Dict[str, Any]:
        return {
            "kind": kind,
            "label": e.label or e.text,
            "fact_type": e.fact_type,
            "sources": list(e.sources or []),
            "conditions": list(e.conditions or []),
            "has_source": fact_has_article_source(e),
        }

    return {
        "domain": view.domain,
        "advantages": [_entry_trace(a, "advantage") for a in (view.advantages or [])],
        "conditions": [_entry_trace(c, "condition") for c in (view.conditions or [])],
        "obligations": [_entry_trace(o, "obligation") for o in (view.obligations or [])],
        "restrictions": [_entry_trace(r, "restriction") for r in (view.restrictions or [])],
        "loss_of_benefits": [_entry_trace(x, "loss") for x in (view.loss_of_benefits or [])],
    }



def _safe_str(text: str) -> str:
    """Remplace les caractères non-encodables par un équivalent ASCII."""
    return text.encode("ascii", errors="replace").decode("ascii").replace("?", "-")


def print_knowledge_trace(kg: Any, *, stage: str = "") -> None:
    """Affiche la traçabilité des vues domaine (mode debug)."""
    print("\n===== KNOWLEDGE TRACE =====")
    if stage:
        print(f"Etape : {stage}")
    for view in getattr(kg, "domain_views", None) or []:
        trace = trace_domain_view(view)
        print(f"\n--- domain={trace['domain']} ---")
        print(f"  avantages : {len(trace['advantages'])}")
        for a in trace["advantages"][:6]:
            print(f"    [ADV] {_safe_str(a['label'])}")
            print(f"         sources={a['sources'][:2]}")
        print(f"  conditions : {len(trace['conditions'])}")
        for c in trace["conditions"][:8]:
            origin = "chunk" if c["has_source"] else "INVENTE (pas de source)"
            print(f"    [COND] {_safe_str(c['label'])} - {origin}")
            if c["sources"]:
                print(f"           sources={c['sources'][:2]}")
        if trace["loss_of_benefits"]:
            print(f"  pertes d'avantages : {len(trace['loss_of_benefits'])}")
            for x in trace["loss_of_benefits"][:4]:
                print(f"    [LOSS] {_safe_str(x['label'])}")
    print("===== FIN KNOWLEDGE TRACE =====\n")

