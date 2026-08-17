"""Trace de diagnostic — cycle de vie complet du ProcedureFlow.

Module strictement OBSERVATOIRE :
  - aucune ligne de `procedure_flow.py`, `response_dispatcher.py` ou de
    l'orchestrateur n'est modifiée
  - les sondes sont installées à l'exécution (enveloppes transparentes) et
    ne font que ENREGISTRER, jamais décider
  - la valeur retournée par le code observé est rendue telle quelle
  - toute erreur de sonde est avalée : le pipeline observé ne peut pas casser

Répond à sept questions :
  1. build_procedure_flow() est-il appelé ?
  2. combien de LegalFacts reçoit-il ?
  3. produit-il un ProcedureFlow ?
  4. combien d'étapes contient-il ?
  5. le ResponseDispatcher reçoit-il un ProcedureFlow ?
  6. quel renderer est demandé ?
  7. quel renderer est effectivement exécuté ?

Et, au niveau du builder, pour CHAQUE LegalFact reçu :
  - ses métadonnées (collection, article, corpus, score, procedure_step…)
  - la décision réellement prise (Step / Condition / Ignored) et sa raison
  - les fusions d'étapes, le flow final, puis l'entrée exacte du renderer
"""

from __future__ import annotations

import functools
import os
from typing import Any, Dict, List, Optional

_SEP = "=" * 78
_SUB = "-" * 78
_THIN = "." * 78

_PROBE_MARK = "_procedure_flow_probe"

# Journal d'événements (ordre chronologique d'exécution)
_BUILD_CALLS: List[Dict[str, Any]] = []
_DISPATCH_CALLS: List[Dict[str, Any]] = []
_RENDER_CALLS: List[Dict[str, Any]] = []

# Journal niveau builder
_FACTS: List[Dict[str, Any]] = []          # un enregistrement par LegalFact observé
_ORPHAN_EVENTS: List[Dict[str, Any]] = []  # décisions hors contexte LegalFact
_ORDER_EVENTS: List[Dict[str, Any]] = []   # ordonnancement final des étapes
_FACT_STACK: List[Dict[str, Any]] = []     # LegalFact en cours d'observation
_CHANNEL: List[str] = []                   # collecteur en cours (origine)
_AGENT_RESULTS: List[Dict[str, Any]] = []  # amont : sortie brute de chaque agent
_HARMONIZE_VIEWS: List[Dict[str, Any]] = []  # AgentResult → LegalFactEntry, par domaine
_VIEW_STACK: List[Dict[str, Any]] = []       # vue de domaine en cours de construction

_INSTALLED = False


# ---------------------------------------------------------------------------
# Helpers de lecture (jamais d'écriture dans l'état observé)
# ---------------------------------------------------------------------------

def trace_enabled(verbose: bool = False) -> bool:
    env = (os.environ.get("PROCEDURE_FLOW_TRACE") or "").strip().lower()
    return verbose or env in ("1", "true", "yes", "on")


def _fmt(value: Any) -> str:
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "OUI" if value else "NON"
    return str(value)


def _count(seq: Any) -> int:
    try:
        return len(list(seq or []))
    except Exception:  # pragma: no cover - diagnostic uniquement
        return -1


def _callable_name(fn: Any) -> str:
    name = getattr(fn, "__name__", None) or type(fn).__name__
    module = getattr(fn, "__module__", None) or "?"
    return f"{name}  [{module}]"


def _domain_view_facts(views: Any) -> int:
    """Nombre de faits juridiques portés par les vues de domaine."""
    total = 0
    for view in list(views or []):
        for attr in ("advantages", "conditions", "obligations", "restrictions"):
            total += _count(getattr(view, attr, None))
    return total


# ---------------------------------------------------------------------------
# Sonde 1 — build_procedure_flow
# ---------------------------------------------------------------------------

def _record_build_call(question: str, kwargs: Dict[str, Any]) -> Dict[str, Any]:
    from investment_engine.agents.procedure_flow import is_procedure_question

    source_facts = _count(kwargs.get("source_facts"))
    regulatory = _count(kwargs.get("regulatory_obligations"))
    ancillary = _count(kwargs.get("ancillary_obligations"))
    views = list(kwargs.get("domain_views") or [])

    entry: Dict[str, Any] = {
        "question": (question or "").strip(),
        "gate_is_procedure_question": None,
        "source_facts": source_facts,
        "regulatory_obligations": regulatory,
        "ancillary_obligations": ancillary,
        "domain_views": len(views),
        "domain_view_facts": _domain_view_facts(views),
        "reasoning_provided": kwargs.get("reasoning") is not None,
        "report_provided": kwargs.get("report") is not None,
        "force": bool(kwargs.get("force")),
        "flow_returned": None,
        "steps": None,
        "conditions": None,
        "sequential": None,
        "incomplete": None,
        "confidence": None,
        "error": None,
    }
    entry["legal_facts_total"] = sum(
        n for n in (source_facts, regulatory, ancillary) if n and n > 0
    )
    try:
        entry["gate_is_procedure_question"] = bool(is_procedure_question(question or ""))
    except Exception as exc:  # pragma: no cover
        entry["error"] = f"{type(exc).__name__}: {exc}"
    try:
        entry["inputs"] = _input_inventory(kwargs, views)
    except Exception:  # pragma: no cover
        entry["inputs"] = []
    _BUILD_CALLS.append(entry)
    return entry


def _input_inventory(kwargs: Dict[str, Any], views: List[Any]) -> List[Dict[str, Any]]:
    """Inventaire exhaustif des LegalFacts remis au builder, par canal d'entrée."""
    inventory: List[Dict[str, Any]] = []
    channels = (
        ("source_facts", kwargs.get("source_facts")),
        ("regulatory_obligations", kwargs.get("regulatory_obligations")),
        ("ancillary_obligations", kwargs.get("ancillary_obligations")),
    )
    for channel, facts in channels:
        for entry in list(facts or []):
            if entry is not None:
                inventory.append(_fact_snapshot(entry, channel))
    for view in views:
        domain = str(getattr(view, "domain", "") or "?")
        for attr in ("obligations", "conditions", "advantages", "restrictions"):
            for entry in list(getattr(view, attr, None) or []):
                if entry is not None:
                    inventory.append(
                        _fact_snapshot(entry, f"domain_view[{domain}].{attr}")
                    )
    for record in inventory:
        record["procedural"] = _is_marked_procedural(record)
    return inventory


def _is_marked_procedural(record: Dict[str, Any]) -> str:
    """Le fait porte-t-il un marqueur procédural exploitable par le builder ?"""
    from investment_engine.agents import procedure_flow as pf

    fact_type = (record.get("fact_type") or "").lower()
    blob = f"{record.get('label', '')} {record.get('description', '')}"
    if fact_type in ("procedure", "obligation"):
        return f"Oui (fact_type='{fact_type}')"
    try:
        if pf._is_procedure_like(blob, fact_type="procedure"):
            return "Oui (marqueur de formalité dans le libellé)"
    except Exception:  # pragma: no cover
        pass
    return f"Non (fact_type='{fact_type or 'vide'}', aucun marqueur de formalité)"


def _flow_dump(flow: Any) -> Dict[str, Any]:
    """Photographie lisible d'un ProcedureFlow (lecture seule)."""
    if flow is None:
        return {}
    steps = []
    for step in list(getattr(flow, "steps", None) or []):
        steps.append(
            {
                "order": getattr(step, "order", None),
                "title": str(getattr(step, "title", "") or ""),
                "description": str(getattr(step, "description", "") or ""),
                "authority": str(getattr(step, "authority", "") or ""),
                "legal_basis": [str(s) for s in (getattr(step, "legal_basis", None) or [])],
                "conditions": [str(c) for c in (getattr(step, "conditions", None) or [])],
                "mandatory": getattr(step, "mandatory", None),
                "notes": str(getattr(step, "notes", "") or ""),
            }
        )
    conditions = [
        {
            "text": str(getattr(c, "text", "") or ""),
            "legal_basis": [str(s) for s in (getattr(c, "legal_basis", None) or [])],
        }
        for c in list(getattr(flow, "conditions", None) or [])
    ]
    return {
        "id": getattr(flow, "id", None),
        "title": str(getattr(flow, "title", "") or ""),
        "summary": str(getattr(flow, "summary", "") or ""),
        "confidence": getattr(flow, "confidence", None),
        "sequential": getattr(flow, "sequential", None),
        "incomplete": getattr(flow, "incomplete", None),
        "legal_basis": [str(s) for s in (getattr(flow, "legal_basis", None) or [])],
        "steps": steps,
        "conditions": conditions,
    }


def _record_build_result(entry: Dict[str, Any], flow: Any) -> None:
    entry["flow_returned"] = flow is not None
    if flow is None:
        return
    entry["steps"] = _count(getattr(flow, "steps", None))
    entry["conditions"] = _count(getattr(flow, "conditions", None))
    entry["sequential"] = bool(getattr(flow, "sequential", False))
    entry["incomplete"] = bool(getattr(flow, "incomplete", False))
    entry["confidence"] = getattr(flow, "confidence", None)
    entry["dump"] = _flow_dump(flow)


def _wrap_build_procedure_flow() -> None:
    from investment_engine.agents import procedure_flow as pf

    original = pf.build_procedure_flow
    if getattr(original, _PROBE_MARK, False):
        return

    @functools.wraps(original)
    def _probe(question, **kwargs):
        entry: Optional[Dict[str, Any]] = None
        try:
            entry = _record_build_call(question, kwargs)
        except Exception:  # pragma: no cover
            entry = None
        flow = original(question, **kwargs)
        if entry is not None:
            try:
                _record_build_result(entry, flow)
            except Exception:  # pragma: no cover
                pass
        return flow

    setattr(_probe, _PROBE_MARK, True)
    pf.build_procedure_flow = _probe


# ---------------------------------------------------------------------------
# Sonde 2 — ResponseDispatcher.select + exécution du renderer
# ---------------------------------------------------------------------------

def _record_dispatch(knowledge: Any, intent: Any, selection: Any) -> None:
    from investment_engine.agents.procedure_render import (
        get_procedure_flow,
        has_procedure_steps,
    )

    flow = None
    try:
        flow = get_procedure_flow(knowledge)
    except Exception:  # pragma: no cover
        pass

    entry: Dict[str, Any] = {
        "flow_received": flow is not None,
        "flow_steps": _count(getattr(flow, "steps", None)) if flow is not None else None,
        "flow_conditions": (
            _count(getattr(flow, "conditions", None)) if flow is not None else None
        ),
        "flow_location": _flow_location(knowledge),
        "unified_intent": getattr(intent, "unified_intent", None),
        "response_format": getattr(intent, "response_format", None),
        "renderer_requested": getattr(intent, "renderer", None),
        "eligible": None,
        "renderer_selected": getattr(selection, "name", None),
        "is_fallback": getattr(selection, "is_fallback", None),
        "renderer_callable": _callable_name(getattr(selection, "renderer", None)),
        "dump": _flow_dump(flow),
    }
    try:
        entry["eligible"] = bool(has_procedure_steps(knowledge))
    except Exception:  # pragma: no cover
        pass
    _DISPATCH_CALLS.append(entry)


def _flow_location(knowledge: Any) -> str:
    """Indique OÙ le ProcedureFlow a été trouvé (ou pourquoi il est absent)."""
    if getattr(knowledge, "procedure_flow", None) is not None:
        return "knowledge.procedure_flow"
    reasoning = getattr(knowledge, "legal_reasoning", None)
    if reasoning is None:
        return "(aucun legal_reasoning sur le KnowledgeGraph)"
    if getattr(reasoning, "procedure_flow", None) is not None:
        return "knowledge.legal_reasoning.procedure_flow"
    report = getattr(reasoning, "legal_report", None)
    if report is not None and getattr(report, "procedure_flow", None) is not None:
        return "knowledge.legal_reasoning.legal_report.procedure_flow"
    return "introuvable (procedure_flow = None partout)"


def _wrap_dispatcher() -> None:
    from investment_engine import response_dispatcher as rd

    original_select = rd.ResponseDispatcher.select
    if not getattr(original_select, _PROBE_MARK, False):

        @functools.wraps(original_select)
        def _select_probe(self, knowledge, intent):
            selection = original_select(self, knowledge, intent)
            try:
                _record_dispatch(knowledge, intent, selection)
            except Exception:  # pragma: no cover
                pass
            return selection

        setattr(_select_probe, _PROBE_MARK, True)
        rd.ResponseDispatcher.select = _select_probe

    original_render = rd.RendererSelection.render
    if not getattr(original_render, _PROBE_MARK, False):

        @functools.wraps(original_render)
        def _render_probe(self, knowledge):
            entry = {
                "name": getattr(self, "name", None),
                "callable": _callable_name(getattr(self, "renderer", None)),
                "is_fallback": getattr(self, "is_fallback", None),
                "status": "en cours",
                "chars": None,
            }
            _RENDER_CALLS.append(entry)
            try:
                out = original_render(self, knowledge)
            except Exception as exc:
                entry["status"] = f"exception {type(exc).__name__}: {exc}"
                raise
            entry["status"] = "exécuté"
            try:
                entry["chars"] = len(out or "")
            except Exception:  # pragma: no cover
                pass
            return out

        setattr(_render_probe, _PROBE_MARK, True)
        rd.RendererSelection.render = _render_probe


# ---------------------------------------------------------------------------
# Sonde 3 — intérieur du builder : LegalFact → décision
# ---------------------------------------------------------------------------

# Champs de payload attendus côté indexation (company_code notamment).
_FACT_META_FIELDS = (
    "procedure_step",
    "administrative_action",
    "authority",
    "required_document",
    "deadline",
    "condition",
    "company_type",
)

# Conteneurs imbriqués éventuels où le payload d'origine pourrait survivre.
_NESTED_CONTAINERS = ("metadata", "payload", "meta", "extra", "raw", "source_payload")

_ABSENT = "(absent du LegalFact)"


def _lookup_meta(entry: Any, name: str) -> Any:
    """Cherche un champ sur l'objet puis dans ses conteneurs imbriqués."""
    value = getattr(entry, name, None)
    if value not in (None, "", [], {}):
        return value
    for container in _NESTED_CONTAINERS:
        blob = getattr(entry, container, None)
        if isinstance(blob, dict):
            value = blob.get(name)
            if value not in (None, "", [], {}):
                return value
    return None


def _meta_or_absent(entry: Any, name: str) -> str:
    value = _lookup_meta(entry, name)
    if value in (None, "", [], {}):
        return _ABSENT
    if isinstance(value, (list, tuple)):
        return " ; ".join(str(v) for v in value)
    return str(value)


def _corpus_of(sources: List[str]) -> str:
    if not sources:
        return _ABSENT
    try:
        from investment_engine.legal_references import classify_citation_domain

        domains = []
        for src in sources:
            dom = classify_citation_domain(src)
            if dom and dom not in domains:
                domains.append(dom)
        return " ; ".join(domains) if domains else _ABSENT
    except Exception:  # pragma: no cover
        return _ABSENT


def _fact_snapshot(entry: Any, channel: str) -> Dict[str, Any]:
    sources = [str(s) for s in (getattr(entry, "sources", None) or [])]
    text = str(getattr(entry, "text", None) or "")
    label = str(getattr(entry, "label", None) or "")
    return {
        "channel": channel,
        "origin": _CHANNEL[-1] if _CHANNEL else "build_procedure_flow",
        "label": label,
        "text": text,
        "description": str(getattr(entry, "description", None) or ""),
        "fact_type": str(getattr(entry, "fact_type", None) or ""),
        "category": str(getattr(entry, "category", None) or ""),
        "domains": [str(d) for d in (getattr(entry, "domains", None) or [])],
        "sources": sources,
        "corpus": _corpus_of(sources),
        "collection": _meta_or_absent(entry, "collection"),
        "article": _meta_or_absent(entry, "article"),
        "summary": _meta_or_absent(entry, "summary"),
        "score": getattr(entry, "score", None),
        "legal_relevance_score": getattr(entry, "legal_relevance_score", None),
        "relevance": getattr(entry, "relevance", None),
        "conditions_in": [str(c) for c in (getattr(entry, "conditions", None) or [])],
        "meta": {name: _meta_or_absent(entry, name) for name in _FACT_META_FIELDS},
        "events": [],
        "ignored_reason": "",
    }


def _ignored_reason(entry: Any, channel: str) -> str:
    """Ré-évalue en lecture seule les gardes de `_collect_from_facts`."""
    from investment_engine.agents import procedure_flow as pf

    if channel != "_collect_from_facts":
        return (
            "aucune sous-condition / vérification administrative exploitable "
            "sur ce fait (canal atomes)"
        )
    fact_type = (getattr(entry, "fact_type", None) or "").lower()
    label = (getattr(entry, "label", None) or getattr(entry, "text", None) or "").strip()
    desc = (getattr(entry, "description", None) or "").strip()
    if fact_type in ("advantage", "condition", "loss_of_benefits"):
        return f"fact_type='{fact_type}' écarté par le filtre de type de _collect_from_facts"
    if not label:
        return "libellé vide (ni label ni text)"
    try:
        if fact_type in ("", "other") and not pf._is_procedure_like(
            label + " " + desc, fact_type="procedure"
        ):
            return (
                f"fact_type='{fact_type or 'vide'}' et aucun marqueur de formalité "
                "(_PROCEDURE_FACT_RE) dans le libellé"
            )
        if fact_type == "restriction" and not pf._is_procedure_like(
            label, fact_type="procedure"
        ):
            return "fact_type='restriction' sans marqueur de formalité"
    except Exception:  # pragma: no cover
        return "cause non déterminée (sonde en erreur)"
    return "aucune étape ni condition émise par le collecteur"


def _record_event(event: Dict[str, Any]) -> None:
    if _FACT_STACK:
        _FACT_STACK[-1]["events"].append(event)
    else:
        event["channel"] = _CHANNEL[-1] if _CHANNEL else "(hors LegalFact)"
        _ORPHAN_EVENTS.append(event)


_ARTICLE_PROC_FIELDS = (
    "procedure_step",
    "administrative_action",
    "procedure_type",
    "authority",
    "required_document",
    "deadline",
    "condition",
    "company_type",
    "legal_basis",
)


def _article_snapshot(article: Dict[str, Any]) -> Dict[str, Any]:
    """Payload d'un article retrouvé, tel que l'agent le reçoit de Qdrant."""
    snap: Dict[str, Any] = {
        "collection": str(article.get("collection") or article.get("source_collection") or ""),
        "article": str(article.get("article") or article.get("article_key") or ""),
        "law_name": str(article.get("law_name") or article.get("law") or ""),
        "score": article.get("score", article.get("rerank_score")),
        "summary": str(article.get("summary") or "")[:160],
    }
    for name in _ARTICLE_PROC_FIELDS:
        value = article.get(name)
        if isinstance(value, (list, tuple)):
            value = " ; ".join(str(v) for v in value)
        snap[name] = str(value).strip() if value not in (None, "", [], {}) else ""
    return snap


def _wrap_agents() -> None:
    """Observe la sortie brute des agents (amont des LegalFacts)."""
    from investment_engine.agents import router as router_mod

    original = router_mod.run_agents
    if getattr(original, _PROBE_MARK, False):
        return

    @functools.wraps(original)
    def _probe(*args, **kwargs):
        results = original(*args, **kwargs)
        try:
            for result in list(results or []):
                facts = getattr(result, "facts", None)
                articles = list(getattr(result, "articles", None) or [])
                _AGENT_RESULTS.append(
                    {
                        "domain": str(getattr(result, "domain", "?")),
                        "articles": [_article_snapshot(a) for a in articles if isinstance(a, dict)],
                        "articles_count": len(articles),
                        "procedures": [str(p) for p in (getattr(facts, "procedures", None) or [])],
                        "obligations": [str(o) for o in (getattr(facts, "obligations", None) or [])],
                        "conditions": [str(c) for c in (getattr(facts, "conditions", None) or [])],
                        "advantages": [str(a) for a in (getattr(facts, "advantages", None) or [])],
                        "has_exploitable_content": getattr(
                            result, "has_exploitable_content", None
                        ),
                        "collections": [
                            str(c) for c in (getattr(result, "collections_queried", None) or [])
                        ],
                    }
                )
        except Exception:  # pragma: no cover
            pass
        return results

    setattr(_probe, _PROBE_MARK, True)
    router_mod.run_agents = _probe


# ---------------------------------------------------------------------------
# Sonde 4 — Harmonizer : AgentResult.facts → LegalFactEntry
# ---------------------------------------------------------------------------

_ROUTE_BUCKETS = (
    "conditions",
    "obligations",
    "restrictions",
    "loss_of_benefits",
    "sanctions",
    "beneficiaries",
)


def _raw_bullets(agent: Any, keys: Any) -> List[str]:
    """Recopie en lecture seule des listes lues par _bullets_from_agent."""
    items: List[str] = []
    rich = getattr(agent, "rich_extraction", None) or {}
    facts = getattr(agent, "facts", None)
    for key in tuple(keys or ()):
        bucket = rich.get(key) if isinstance(rich, dict) else None
        if isinstance(bucket, list):
            items.extend(str(x) for x in bucket if x)
    if facts is not None:
        for key in tuple(keys or ()):
            bucket = getattr(facts, key, None)
            if isinstance(bucket, list):
                items.extend(str(x) for x in bucket if x)
    return items


def _drop_reason(item: str, domain: Any, question: str, already: List[str]) -> str:
    """Rejoue les prédicats de is_exploitable_fact pour nommer celui qui rejette."""
    from investment_engine.agents import fact_quality as fq

    if item in already:
        return "doublon (déjà présent après normalisation)"
    raw = (item or "").strip()
    try:
        if fq.is_exploitable_fact(
            item, domain=domain, question=question, skip_question_filter=True
        ):
            return "conservé par le filtre (écarté ailleurs)"
    except Exception:  # pragma: no cover
        return "écarté par filter_exploitable_facts (sonde en erreur)"

    if len(raw) < 10:
        return "is_exploitable_fact=False → len < 10 (fact_quality.py:141)"
    for name, where in (
        ("is_generic_tag", "fact_quality.py:143"),
        ("is_section_header", "fact_quality.py:145"),
        ("is_incomplete_fragment", "fact_quality.py:147"),
    ):
        predicate = getattr(fq, name, None)
        try:
            if predicate is not None and predicate(raw):
                return f"is_exploitable_fact=False → {name}=True ({where})"
        except Exception:  # pragma: no cover
            continue
    try:
        if fq.is_raw_fragment is not None and fq.is_raw_fragment(raw):
            from investment_engine.agents.legal_fact_parser import match_template

            if match_template(raw) is None:
                return (
                    "is_exploitable_fact=False → is_raw_fragment=True "
                    "(legal_fact_parser.py:391) ET match_template=None "
                    "(legal_fact_parser.py:550) → return False à fact_quality.py:154"
                )
    except Exception:  # pragma: no cover
        pass
    try:
        if fq.is_truncated_sentence(raw):
            return "is_exploitable_fact=False → is_truncated_sentence=True (fact_quality.py:157)"
    except Exception:  # pragma: no cover
        pass
    return "is_exploitable_fact=False (prédicat non identifié par la sonde)"


def _entry_dump(entry: Any) -> Dict[str, Any]:
    fields = (
        "fact_type",
        "category",
        "label",
        "text",
        "description",
        "nature",
        "sources",
        "conditions",
        "domains",
        "applicability_status",
        "score",
    )
    dump: Dict[str, Any] = {}
    for name in fields:
        value = getattr(entry, name, None)
        dump[name] = list(value) if isinstance(value, list) else value
    dump["missing_attributes"] = [
        name
        for name in (
            "procedure_step",
            "administrative_action",
            "authority",
            "required_document",
            "deadline",
            "company_type",
            "metadata",
        )
        if not hasattr(entry, name)
    ]
    return dump


def _wrap_harmonizer() -> None:
    from investment_engine.agents import harmonize as hz

    original_view = hz._domain_view
    if not getattr(original_view, _PROBE_MARK, False):

        @functools.wraps(original_view)
        def _view_probe(merged, domain, title, merged_advantages):
            record: Dict[str, Any] = {
                "domain": str(domain),
                "title": str(title),
                "bullets": [],
                "entries": [],
                "belongs": [],
                "routed": [],
                "dedupe": [],
                "final": {},
                "has_content": None,
            }
            _HARMONIZE_VIEWS.append(record)
            _VIEW_STACK.append(record)
            try:
                view = original_view(merged, domain, title, merged_advantages)
            finally:
                _VIEW_STACK.pop()
            try:
                record["final"] = {
                    name: _count(getattr(view, name, None))
                    for name in ("advantages",) + _ROUTE_BUCKETS
                }
                record["has_content"] = getattr(view, "has_content", None)
            except Exception:  # pragma: no cover
                pass
            return view

        setattr(_view_probe, _PROBE_MARK, True)
        hz._domain_view = _view_probe

    original_bullets = hz._bullets_from_agent
    if not getattr(original_bullets, _PROBE_MARK, False):

        @functools.wraps(original_bullets)
        def _bullets_probe(agent, keys, question="", *, skip_question_filter=False):
            raw = _raw_bullets(agent, keys)
            out = original_bullets(
                agent, keys, question, skip_question_filter=skip_question_filter
            )
            try:
                if _VIEW_STACK:
                    kept = list(out or [])
                    dropped = []
                    seen: List[str] = []
                    for item in raw:
                        if item.strip() in [k.strip() for k in kept]:
                            seen.append(item)
                            continue
                        dropped.append(
                            {
                                "text": item,
                                "reason": _drop_reason(
                                    item,
                                    getattr(agent, "domain", None),
                                    question or getattr(agent, "question", ""),
                                    seen,
                                ),
                            }
                        )
                        seen.append(item)
                    _VIEW_STACK[-1]["bullets"].append(
                        {
                            "keys": list(keys or ()),
                            "raw": raw,
                            "kept": kept,
                            "dropped": dropped,
                        }
                    )
            except Exception:  # pragma: no cover
                pass
            return out

        setattr(_bullets_probe, _PROBE_MARK, True)
        hz._bullets_from_agent = _bullets_probe

    original_entry = hz._build_domain_entry
    if not getattr(original_entry, _PROBE_MARK, False):

        @functools.wraps(original_entry)
        def _entry_probe(text, domain, agent, conditions=None):
            entry = original_entry(text, domain, agent, conditions)
            try:
                if _VIEW_STACK:
                    dump = _entry_dump(entry)
                    _VIEW_STACK[-1]["entries"].append(
                        {
                            "input": str(text),
                            "created": bool(getattr(entry, "text", "")),
                            "dump": dump,
                            "reason": (
                                ""
                                if getattr(entry, "text", "")
                                else (
                                    "build_fact_entry ET parse_legal_fact ont renvoyé "
                                    "None → harmonize._build_domain_entry retourne "
                                    "LegalFactEntry(text='') (harmonize.py, dernière "
                                    "ligne de la fonction)"
                                )
                            ),
                        }
                    )
            except Exception:  # pragma: no cover
                pass
            return entry

        setattr(_entry_probe, _PROBE_MARK, True)
        hz._build_domain_entry = _entry_probe

    original_belongs = hz.fact_belongs_to_domain
    if not getattr(original_belongs, _PROBE_MARK, False):

        @functools.wraps(original_belongs)
        def _belongs_probe(entry, domain):
            ok = original_belongs(entry, domain)
            try:
                if _VIEW_STACK:
                    _VIEW_STACK[-1]["belongs"].append(
                        {
                            "text": str(getattr(entry, "label", "") or getattr(entry, "text", "")),
                            "sources": list(getattr(entry, "sources", None) or []),
                            "domains": list(getattr(entry, "domains", None) or []),
                            "fact_type": getattr(entry, "fact_type", None),
                            "ok": bool(ok),
                        }
                    )
            except Exception:  # pragma: no cover
                pass
            return ok

        setattr(_belongs_probe, _PROBE_MARK, True)
        hz.fact_belongs_to_domain = _belongs_probe

    original_route = hz._route_entry
    if not getattr(original_route, _PROBE_MARK, False):

        @functools.wraps(original_route)
        def _route_probe(entry, **buckets):
            before = {name: len(buckets.get(name) or []) for name in _ROUTE_BUCKETS}
            original_route(entry, **buckets)
            try:
                if _VIEW_STACK:
                    destination = "(aucune — écarté)"
                    for name in _ROUTE_BUCKETS:
                        if len(buckets.get(name) or []) > before[name]:
                            destination = name
                            break
                    _VIEW_STACK[-1]["routed"].append(
                        {
                            "text": str(
                                getattr(entry, "label", "") or getattr(entry, "text", "")
                            ),
                            "fact_type": getattr(entry, "fact_type", None),
                            "destination": destination,
                        }
                    )
            except Exception:  # pragma: no cover
                pass

        setattr(_route_probe, _PROBE_MARK, True)
        hz._route_entry = _route_probe

    original_dedupe = hz.dedupe_domain_facts
    if not getattr(original_dedupe, _PROBE_MARK, False):

        @functools.wraps(original_dedupe)
        def _dedupe_probe(entries, domain):
            items = list(entries or [])
            out = original_dedupe(entries, domain)
            try:
                if _VIEW_STACK:
                    _VIEW_STACK[-1]["dedupe"].append(
                        {"domain": str(domain), "in": len(items), "out": _count(out)}
                    )
            except Exception:  # pragma: no cover
                pass
            return out

        setattr(_dedupe_probe, _PROBE_MARK, True)
        hz.dedupe_domain_facts = _dedupe_probe


def _wrap_channel(name: str) -> None:
    """Marque l'origine des décisions émises par un collecteur."""
    from investment_engine.agents import procedure_flow as pf

    original = getattr(pf, name, None)
    if original is None or getattr(original, _PROBE_MARK, False):
        return

    @functools.wraps(original)
    def _probe(*args, **kwargs):
        _CHANNEL.append(name)
        try:
            return original(*args, **kwargs)
        finally:
            _CHANNEL.pop()

    setattr(_probe, _PROBE_MARK, True)
    setattr(pf, name, _probe)


def _wrap_fact_collectors() -> None:
    """Décompose les boucles par fait pour attribuer chaque décision.

    Le corps de boucle de `_collect_from_facts` / `_collect_atoms_from_facts`
    est indépendant d'un fait à l'autre (l'état partagé est passé en argument) :
    appeler l'original fait par fait produit exactement le même résultat.
    """
    from investment_engine.agents import procedure_flow as pf

    for name in ("_collect_from_facts", "_collect_atoms_from_facts"):
        original = getattr(pf, name)
        if getattr(original, _PROBE_MARK, False):
            continue

        def _make(original=original, name=name):
            @functools.wraps(original)
            def _probe(bucket, seen, conds, cond_seen, facts):
                items = list(facts or [])
                for entry in items:
                    if entry is None:
                        continue
                    record = None
                    try:
                        record = _fact_snapshot(entry, name)
                        _FACTS.append(record)
                        _FACT_STACK.append(record)
                    except Exception:  # pragma: no cover
                        record = None
                    try:
                        original(bucket, seen, conds, cond_seen, [entry])
                    finally:
                        if record is not None:
                            _FACT_STACK.pop()
                            if not record["events"]:
                                record["ignored_reason"] = _ignored_reason(entry, name)
                return None

            return _probe

        probe = _make()
        setattr(probe, _PROBE_MARK, True)
        setattr(pf, name, probe)


def _wrap_decisions() -> None:
    from investment_engine.agents import procedure_flow as pf

    original_add_raw = pf._add_raw
    if not getattr(original_add_raw, _PROBE_MARK, False):

        @functools.wraps(original_add_raw)
        def _add_raw_probe(bucket, seen, title, **kwargs):
            before = len(bucket)
            cleaned = ""
            key = ""
            try:
                cleaned = pf._clean_step_title((title or "").strip())
                key = pf._label_key(cleaned)
            except Exception:  # pragma: no cover
                pass
            existed = bool(key) and key in seen
            original_add_raw(bucket, seen, title, **kwargs)
            try:
                _record_add_raw_event(
                    pf, bucket, before, title, cleaned, existed, kwargs
                )
            except Exception:  # pragma: no cover
                pass

        setattr(_add_raw_probe, _PROBE_MARK, True)
        pf._add_raw = _add_raw_probe

    original_add_cond = pf._add_condition
    if not getattr(original_add_cond, _PROBE_MARK, False):

        @functools.wraps(original_add_cond)
        def _add_condition_probe(conds, cond_seen, text, **kwargs):
            before = len(conds)
            cleaned = ""
            try:
                cleaned = pf._clean_condition_text(text)
            except Exception:  # pragma: no cover
                pass
            existed = bool(cleaned) and pf._label_key(cleaned) in cond_seen
            original_add_cond(conds, cond_seen, text, **kwargs)
            try:
                if len(conds) > before:
                    outcome, reason = "condition", ""
                elif existed:
                    outcome, reason = "condition_merge", "libellé déjà présent"
                else:
                    outcome, reason = "reject", "texte nettoyé trop court (< 4 caractères)"
                _record_event(
                    {
                        "kind": outcome,
                        "raw_text": str(text),
                        "text": cleaned,
                        "legal_basis": [str(s) for s in (kwargs.get("sources") or [])],
                        "reason": reason,
                    }
                )
            except Exception:  # pragma: no cover
                pass

        setattr(_add_condition_probe, _PROBE_MARK, True)
        pf._add_condition = _add_condition_probe

    original_route = pf._route_atom
    if not getattr(original_route, _PROBE_MARK, False):

        @functools.wraps(original_route)
        def _route_atom_probe(bucket, seen, conds, cond_seen, text, **kwargs):
            kind = None
            try:
                kind = pf.classify_procedure_atom(text)
            except Exception:  # pragma: no cover
                pass
            original_route(bucket, seen, conds, cond_seen, text, **kwargs)
            if kind == "ignore":
                try:
                    _record_event(
                        {
                            "kind": "reject",
                            "raw_text": str(text),
                            "text": str(text),
                            "legal_basis": [
                                str(s) for s in (kwargs.get("sources") or [])
                            ],
                            "reason": (
                                "classify_procedure_atom='ignore' : ni condition "
                                "d'éligibilité (_ELIGIBILITY_CONDITION_RE) ni action "
                                "administrative (_ADMIN_ACTION_RE)"
                            ),
                        }
                    )
                except Exception:  # pragma: no cover
                    pass

        setattr(_route_atom_probe, _PROBE_MARK, True)
        pf._route_atom = _route_atom_probe

    original_order = pf._order_raw_steps
    if not getattr(original_order, _PROBE_MARK, False):

        @functools.wraps(original_order)
        def _order_probe(raws):
            snapshot = [
                {
                    "title": r.title,
                    "description": r.description,
                    "phase": r.phase,
                    "order_hint": r.order_hint,
                    "sequential_mark": r.sequential_mark,
                    "is_umbrella": r.is_umbrella,
                    "authority": r.authority,
                    "conditions": list(r.conditions),
                    "notes": r.notes,
                    "legal_basis": list(r.legal_basis),
                }
                for r in list(raws or [])
            ]
            ordered, sequential, incomplete = original_order(raws)
            try:
                kept = [r.title for r in ordered]
                _ORDER_EVENTS.append(
                    {
                        "input": snapshot,
                        "output": kept,
                        "dropped_umbrella": [
                            s["title"] for s in snapshot if s["title"] not in kept
                        ],
                        "sequential": sequential,
                        "incomplete": incomplete,
                    }
                )
            except Exception:  # pragma: no cover
                pass
            return ordered, sequential, incomplete

        setattr(_order_probe, _PROBE_MARK, True)
        pf._order_raw_steps = _order_probe


def _record_add_raw_event(
    pf: Any,
    bucket: List[Any],
    before: int,
    title: Any,
    cleaned: str,
    existed: bool,
    kwargs: Dict[str, Any],
) -> None:
    sources = [str(s) for s in (kwargs.get("sources") or [])]
    description = str(kwargs.get("description") or "")
    fact_type = str(kwargs.get("fact_type") or "")

    if len(bucket) > before:
        raw = bucket[-1]
        _record_event(
            {
                "kind": "step",
                "raw_text": str(title),
                "title": raw.title,
                "description": raw.description,
                "authority": raw.authority,
                "legal_basis": list(raw.legal_basis),
                "conditions": list(raw.conditions),
                "phase": raw.phase,
                "order_hint": raw.order_hint,
                "notes": raw.notes,
                "is_umbrella": raw.is_umbrella,
            }
        )
        return

    if existed:
        target = None
        try:
            key = pf._label_key(cleaned)
            for raw in bucket:
                if pf._label_key(raw.title) == key:
                    target = raw
                    break
        except Exception:  # pragma: no cover
            pass
        _record_event(
            {
                "kind": "step_merge",
                "raw_text": str(title),
                "title": cleaned,
                "merged_into": getattr(target, "title", cleaned),
                "legal_basis": list(getattr(target, "legal_basis", []) or []),
                "added_sources": sources,
                "reason": "même libellé normalisé (_label_key identique)",
            }
        )
        return

    reason = "cause non déterminée"
    try:
        if not cleaned or len(cleaned) < 3:
            reason = "titre nettoyé vide ou < 3 caractères"
        elif not pf._is_procedure_like(
            cleaned + " " + description, fact_type=fact_type
        ) and fact_type != "obligation":
            reason = (
                f"aucun marqueur de formalité (_PROCEDURE_FACT_RE) et "
                f"fact_type='{fact_type or 'vide'}' ≠ obligation"
            )
    except Exception:  # pragma: no cover
        pass
    _record_event(
        {
            "kind": "reject",
            "raw_text": str(title),
            "text": cleaned,
            "legal_basis": sources,
            "reason": reason,
        }
    )


# ---------------------------------------------------------------------------
# Installation
# ---------------------------------------------------------------------------

def install_procedure_flow_probe() -> bool:
    """Installe les sondes autour de build_procedure_flow et du dispatcher.

    Idempotent. Retourne True si les sondes sont actives.
    """
    global _INSTALLED
    if _INSTALLED:
        return True
    try:
        _wrap_build_procedure_flow()
        _wrap_dispatcher()
        _wrap_decisions()
        _wrap_fact_collectors()
        _wrap_agents()
        _wrap_harmonizer()
        for name in (
            "_collect_from_domain_views",
            "_collect_from_report_advantages",
            "_collect_from_report_admin",
            "_collect_from_themes",
            "_collect_from_exchange",
            "_collect_from_legal_item",
        ):
            _wrap_channel(name)
    except Exception:  # pragma: no cover - diagnostic uniquement
        return False
    _INSTALLED = True
    return True


def reset_procedure_flow_trace() -> None:
    """Vide le journal (utile entre deux exécutions dans un même process)."""
    _BUILD_CALLS.clear()
    _DISPATCH_CALLS.clear()
    _RENDER_CALLS.clear()
    _FACTS.clear()
    _ORPHAN_EVENTS.clear()
    _ORDER_EVENTS.clear()
    _FACT_STACK.clear()
    _AGENT_RESULTS.clear()
    _HARMONIZE_VIEWS.clear()
    _VIEW_STACK.clear()


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------

def _report_build(out) -> None:
    out(_SEP)
    out("1. build_procedure_flow() — APPEL")
    out(_SEP)
    out(f"  Appelé ?                          {_fmt(bool(_BUILD_CALLS))}"
        f"   ({len(_BUILD_CALLS)} appel(s))")
    if not _BUILD_CALLS:
        out("")
        out("  Aucun appel enregistré. Chemin de production attendu :")
        out("    fact_fusion.build_legal_reasoning → procedure_flow.attach_procedure_flow")
        out("    → procedure_flow.build_procedure_flow")
        out("  Si le pipeline multi-agents n'a pas été emprunté, la fonction")
        out("  n'est jamais atteinte.")
        return

    for index, call in enumerate(_BUILD_CALLS, start=1):
        out("")
        out(f"  [appel {index}]")
        out(f"    question                        : {call['question'][:110]}")
        out(f"    force                           : {_fmt(call['force'])}")
        out(_SUB)
        out("    2. LegalFacts reçus")
        out(f"      source_facts                  : {call['source_facts']}")
        out(f"      regulatory_obligations        : {call['regulatory_obligations']}")
        out(f"      ancillary_obligations         : {call['ancillary_obligations']}")
        out(f"      TOTAL LegalFacts              : {call['legal_facts_total']}")
        out(f"      domain_views                  : {call['domain_views']}"
            f"  (faits portés : {call['domain_view_facts']})")
        out(f"      reasoning fourni              : {_fmt(call['reasoning_provided'])}")
        out(f"      report fourni                 : {_fmt(call['report_provided'])}")
        out(_SUB)
        out("    3. ProcedureFlow produit")
        gate = call["gate_is_procedure_question"]
        out(f"      gate is_procedure_question    : {gate}")
        out(f"      ProcedureFlow retourné ?      : {_fmt(call['flow_returned'])}")
        if not call["flow_returned"]:
            if gate is False:
                out("      cause                         : le garde-fou d'entrée a")
                out("                                      renvoyé None avant toute")
                out("                                      collecte de faits")
                out("      emplacement                   : procedure_flow.py")
                out("                                      build_procedure_flow, 1re ligne")
                out("                                      (if not force and not")
                out("                                       is_procedure_question(question))")
            continue
        out(_SUB)
        out("    4. Contenu du ProcedureFlow")
        out(f"      étapes (steps)                : {call['steps']}")
        out(f"      conditions                    : {call['conditions']}")
        out(f"      sequential                    : {_fmt(call['sequential'])}")
        out(f"      incomplete                    : {_fmt(call['incomplete'])}")
        out(f"      confidence                    : {_fmt(call['confidence'])}")


def _preview(text: str, size: int = 220) -> str:
    flat = " ".join(str(text or "").split())
    return flat[:size] + ("…" if len(flat) > size else "")


def _report_builder_facts(out) -> None:
    out("")
    out(_SEP)
    out("2. CLASSIFICATION DES LEGALFACTS — décision par fait, avec raison")
    out(_SEP)
    if not _FACTS:
        out("  Aucun LegalFact n'est entré dans les collecteurs du builder.")
        out("  (build_procedure_flow s'est arrêté avant, ou n'a rien reçu)")
        return

    for index, fact in enumerate(_FACTS, start=1):
        out("")
        out(_SUB)
        out(f"LEGAL FACT {index}/{len(_FACTS)}")
        out(_SUB)
        out(f"  Source collection   : {fact['collection']}")
        out(f"  Source article      : "
            f"{' ; '.join(fact['sources']) if fact['sources'] else _ABSENT}")
        out(f"  Corpus              : {fact['corpus']}")
        out(f"  Domaines            : {fact['domains'] or _ABSENT}")
        out(f"  Titre               : {_preview(fact['label']) or _ABSENT}")
        out(f"  Score reranker      : score={_fmt(fact['score'])} "
            f"legal_relevance={_fmt(fact['legal_relevance_score'])} "
            f"relevance={_fmt(fact['relevance'])}")
        out(f"  fact_type           : {fact['fact_type'] or _ABSENT}")
        out(f"  collecteur          : {fact['channel']}  (origine : {fact['origin']})")
        out("")
        for name in _FACT_META_FIELDS:
            out(f"  {name:22s}: {fact['meta'][name]}")
        out("")
        out(f"  summary             : {_preview(fact['summary'])}")
        out(f"  text_preview        : {_preview(fact['text'])}")
        if fact["conditions_in"]:
            out(f"  conditions portées  : {len(fact['conditions_in'])}")
            for cond in fact["conditions_in"]:
                out(f"      - {_preview(cond, 140)}")

        out("")
        out(_THIN)
        out("DECISION")
        out(_THIN)
        if not fact["events"]:
            out("  ✓ Ignored")
            out(f"    raison exacte : {fact['ignored_reason']}")
            continue
        for event in fact["events"]:
            _report_event(out, event)


def _report_event(out, event: Dict[str, Any]) -> None:
    kind = event.get("kind")
    if kind == "step":
        out("  ✓ Step")
        out(f"    id (libellé normalisé) : {_preview(event.get('title', ''), 120)}")
        out(f"    title                  : {_preview(event.get('title', ''))}")
        out(f"    description            : {_preview(event.get('description', '')) or '(vide)'}")
        out(f"    authority              : {event.get('authority') or '(vide)'}")
        out(f"    documents / conditions : {event.get('conditions') or '(aucun)'}")
        out(f"    deadline (notes)       : {event.get('notes') or '(vide)'}")
        out(f"    legal_basis            : {event.get('legal_basis') or '(aucune)'}")
        out(f"    phase / order_hint     : {event.get('phase')} / {event.get('order_hint')}")
    elif kind == "step_merge":
        out("  ✓ Step (fusionné)")
        out(f"    fusionné dans          : {_preview(event.get('merged_into', ''))}")
        out(f"    sources ajoutées       : {event.get('added_sources') or '(aucune)'}")
        out(f"    raison                 : {event.get('reason')}")
    elif kind == "condition":
        out("  ✓ Condition")
        out(f"    condition              : {_preview(event.get('text', ''))}")
        out(f"    legal_basis            : {event.get('legal_basis') or '(aucune)'}")
    elif kind == "condition_merge":
        out("  ✓ Condition (fusionnée)")
        out(f"    condition              : {_preview(event.get('text', ''))}")
        out(f"    raison                 : {event.get('reason')}")
    else:
        out("  ✓ Ignored")
        out(f"    texte                  : {_preview(event.get('raw_text', ''))}")
        out(f"    raison exacte          : {event.get('reason')}")


def _tally() -> Dict[str, int]:
    tally = {
        "facts": len(_FACTS),
        "steps": 0,
        "step_merges": 0,
        "conditions": 0,
        "condition_merges": 0,
        "rejects": 0,
        "facts_ignored": 0,
    }
    streams = [f["events"] for f in _FACTS] + [_ORPHAN_EVENTS]
    for events in streams:
        for event in events:
            kind = event.get("kind")
            if kind == "step":
                tally["steps"] += 1
            elif kind == "step_merge":
                tally["step_merges"] += 1
            elif kind == "condition":
                tally["conditions"] += 1
            elif kind == "condition_merge":
                tally["condition_merges"] += 1
            else:
                tally["rejects"] += 1
    tally["facts_ignored"] = sum(1 for f in _FACTS if not f["events"])
    return tally


def _report_merging(out) -> None:
    tally = _tally()
    out("")
    out(_SEP)
    out("3a. MERGING — bilan de conversion")
    out(_SEP)
    out(f"  LegalFacts reçus par les collecteurs : {tally['facts']}")
    out(f"  Steps créés                          : {tally['steps']}")
    out(f"  Steps fusionnés                      : {tally['step_merges']}")
    out(f"  Conditions créées                    : {tally['conditions']}")
    out(f"  Conditions fusionnées                : {tally['condition_merges']}")
    out(f"  Textes ignorés (atomes rejetés)      : {tally['rejects']}")
    out(f"  LegalFacts sans aucune décision      : {tally['facts_ignored']}")

    if _ORPHAN_EVENTS:
        out("")
        out(f"  Décisions hors LegalFact (rapport / thèmes / change) : "
            f"{len(_ORPHAN_EVENTS)}")
        for event in _ORPHAN_EVENTS:
            out(f"    [{event.get('channel')}] {event.get('kind')} — "
                f"{_preview(event.get('title') or event.get('raw_text', ''), 110)}")


def _report_step_merge(out) -> None:
    out("")
    out(_SEP)
    out("3b. FUSION DES ÉTAPES")
    out(_SEP)
    merges = [
        event
        for events in ([f["events"] for f in _FACTS] + [_ORPHAN_EVENTS])
        for event in events
        if event.get("kind") == "step_merge"
    ]
    if not merges:
        out("  Aucune fusion d'étape.")
    for event in merges:
        out("")
        out(f"  Step A : {_preview(event.get('merged_into', ''), 110)}")
        out(f"  Step B : {_preview(event.get('raw_text', ''), 110)}")
        out("     ↓")
        out(f"  Step final : {_preview(event.get('merged_into', ''), 110)}")
        out(f"  Raison     : {event.get('reason')}")
        out(f"  Bases légales cumulées : {event.get('legal_basis') or '(aucune)'}")

    tally = _tally()
    out("")
    out(f"  Étapes brutes avant fusion  : {tally['steps'] + tally['step_merges']}")
    out(f"  Étapes après fusion         : {tally['steps']}")


def _ordering_criterion(order: Dict[str, Any]) -> str:
    hinted = sum(1 for item in order["input"] if item.get("order_hint") is not None)
    marks = sum(1 for item in order["input"] if item.get("sequential_mark"))
    if hinted >= 2:
        return (
            f"numérotation explicite des textes (order_hint) sur {hinted} étape(s) "
            "→ sequential=True"
        )
    if marks >= 2:
        return (
            f"marqueurs lexicaux de chronologie (puis / ensuite / avant de) sur "
            f"{marks} étape(s) → ordre d'extraction conservé"
        )
    return (
        "phase lexicale par défaut (_PHASE_PATTERNS : 20 documents → 30 dépôt → "
        "40 import → 50 change → 90 autre), puis titre alphabétique. "
        "Aucun délai (deadline) ni procedure_order n'est utilisé : ces champs "
        "n'existent pas sur les étapes brutes."
    )


def _report_ordering(out) -> None:
    out("")
    out(_SEP)
    out("4. TRI CHRONOLOGIQUE")
    out(_SEP)
    if not _ORDER_EVENTS:
        out("  _order_raw_steps n'a pas été appelé.")
        return
    for order in _ORDER_EVENTS:
        out("")
        out(f"  Critère utilisé : {_ordering_criterion(order)}")
        out(f"  sequential = {_fmt(order['sequential'])}   "
            f"incomplete = {_fmt(order['incomplete'])}")
        out("")
        out(f"  Ordre AVANT tri ({len(order['input'])}) :")
        if not order["input"]:
            out("    (aucune étape brute)")
        for index, item in enumerate(order["input"], start=1):
            out(f"    {index}. phase={item['phase']:3d} hint={item['order_hint']} "
                f"marque={item['sequential_mark']} :: {_preview(item['title'], 90)}")
        out("")
        out(f"  Ordre APRÈS tri ({len(order['output'])}) :")
        if not order["output"]:
            out("    (aucune étape conservée)")
        for index, title in enumerate(order["output"], start=1):
            out(f"    {index}. {_preview(title, 90)}")
        if order["dropped_umbrella"]:
            out("")
            out(f"  Supprimées (titres génériques) : {order['dropped_umbrella']}")


def _report_detected(out) -> None:
    out("")
    out(_SEP)
    out("5. CONDITIONS / OBLIGATIONS / DÉLAIS / DOCUMENTS / AUTORITÉS")
    out(_SEP)

    conditions: List[str] = []
    obligations: List[str] = []
    deadlines: List[str] = []
    documents: List[str] = []
    authorities: List[str] = []

    for events in [f["events"] for f in _FACTS] + [_ORPHAN_EVENTS]:
        for event in events:
            kind = event.get("kind")
            if kind in ("condition", "condition_merge"):
                text = event.get("text") or ""
                if text and text not in conditions:
                    conditions.append(text)
            elif kind == "step":
                title = event.get("title") or ""
                if title and title not in obligations:
                    obligations.append(title)
                if event.get("authority") and event["authority"] not in authorities:
                    authorities.append(event["authority"])
                if event.get("notes") and event["notes"] not in deadlines:
                    deadlines.append(event["notes"])
                for item in event.get("conditions") or []:
                    if item not in documents:
                        documents.append(item)

    for label, values in (
        ("Conditions détectées", conditions),
        ("Obligations / actions détectées", obligations),
        ("Délais détectés (notes d'étape)", deadlines),
        ("Documents détectés (conditions d'étape)", documents),
        ("Autorités détectées (_AUTHORITY_RE)", authorities),
    ):
        out("")
        out(f"  {label} : {len(values)}")
        for value in values:
            out(f"    • {_preview(value, 150)}")
        if not values:
            out("    (aucun)")


def _report_upstream(out) -> None:
    out("")
    out(_SEP)
    out("0. AMONT — ce que les agents produisent avant toute fusion")
    out(_SEP)
    if not _AGENT_RESULTS:
        out("  Aucun résultat d'agent observé (run_agents non appelé).")
        return

    for result in _AGENT_RESULTS:
        out("")
        out(_SUB)
        out(f"AGENT {result['domain']}")
        out(_SUB)
        out(f"  collections interrogées   : {result['collections'] or '(aucune)'}")
        out(f"  articles retrouvés        : {result['articles_count']}")
        out(f"  procedures extraites      : {len(result['procedures'])}")
        out(f"  obligations extraites     : {len(result['obligations'])}")
        out(f"  conditions extraites      : {len(result['conditions'])}")
        out(f"  advantages extraits       : {len(result['advantages'])}")
        out(f"  has_exploitable_content   : {_fmt(result['has_exploitable_content'])}")
        for label, values in (
            ("procedures", result["procedures"]),
            ("obligations", result["obligations"]),
            ("conditions", result["conditions"]),
        ):
            for value in values:
                out(f"    [{label}] {_preview(value, 140)}")

        out("")
        out("  Payload des articles (champs procéduraux issus de l'indexation) :")
        if not result["articles"]:
            out("    (aucun article)")
        for article in result["articles"]:
            out(f"    - {article['collection'] or '(collection ?)'} | "
                f"{article['article'] or '(article ?)'} | "
                f"{article['law_name'] or ''} | score={_fmt(article['score'])}")
            filled = [
                f"{name}={article[name]}"
                for name in _ARTICLE_PROC_FIELDS
                if article.get(name)
            ]
            out(f"        champs renseignés : {filled or '(AUCUN)'}")
            missing = [name for name in _ARTICLE_PROC_FIELDS if not article.get(name)]
            out(f"        champs vides      : {missing or '(aucun)'}")


def _report_input_facts(out) -> None:
    out("")
    out(_SEP)
    out("1. LEGALFACTS — inventaire d'entrée de build_procedure_flow")
    out(_SEP)
    build = _BUILD_CALLS[-1] if _BUILD_CALLS else None
    inputs = (build or {}).get("inputs") or []
    out(f"  Nombre total de LegalFacts remis au builder : {len(inputs)}")
    if not inputs:
        out("  (aucun fait transmis : rien à convertir en étape)")
        return
    for index, fact in enumerate(inputs, start=1):
        out("")
        out(_THIN)
        out(f"  LegalFact {index}/{len(inputs)}   canal : {fact['channel']}")
        out(_THIN)
        out(f"    Collection          : {fact['collection']}")
        out(f"    Article             : "
            f"{' ; '.join(fact['sources']) if fact['sources'] else _ABSENT}")
        out(f"    Domaines            : {fact['domains'] or _ABSENT}")
        for name in _FACT_META_FIELDS:
            out(f"    {name:20s}: {fact['meta'][name]}")
        out(f"    legal_basis         : {fact['sources'] or '(aucune)'}")
        out(f"    fact_type           : {fact['fact_type'] or _ABSENT}")
        out(f"    libellé             : {_preview(fact['label'] or fact['text'], 150)}")
        out(f"    Marqué procédural ? : {fact.get('procedural')}")


def _report_renderer_decision(out) -> None:
    out("")
    out(_SEP)
    out("7. RENDERER — décision et motif exact")
    out(_SEP)
    if not _DISPATCH_CALLS:
        out("  Le dispatcher n'a pas été appelé.")
        return
    call = _DISPATCH_CALLS[-1]
    steps = call.get("flow_steps")
    conditions = call.get("flow_conditions")
    out(f"  renderer reçu (demandé)  : {_fmt(call['renderer_requested'])}")
    out(f"  renderer exécuté         : "
        f"{_RENDER_CALLS[-1]['callable'] if _RENDER_CALLS else 'n/a'}")
    out(f"  ProcedureFlow reçu       : {_fmt(call['flow_received'])}")
    out(f"  nombre d'étapes          : {_fmt(steps)}")
    out(f"  nombre de conditions     : {_fmt(conditions)}")

    if not call.get("is_fallback"):
        out("")
        out("  Aucun repli : le renderer procédural a été exécuté.")
        return

    out("")
    out("  Repli sur knowledge_renderer. Clauses d'éligibilité évaluées dans")
    out("  response_dispatcher._procedure_is_eligible :")
    checks = (
        ("unified_intent == 'procedure'", call.get("unified_intent") == "procedure",
         f"unified_intent={call.get('unified_intent')}"),
        ("response_format == 'steps'", call.get("response_format") == "steps",
         f"response_format={call.get('response_format')}"),
        ("renderer == 'procedure_steps_renderer'",
         call.get("renderer_requested") == "procedure_steps_renderer",
         f"renderer={call.get('renderer_requested')}"),
        ("has_procedure_steps(knowledge)", bool(call.get("eligible")),
         f"steps={steps} conditions={conditions}"),
    )
    for label, ok, detail in checks:
        mark = "OK   " if ok else "ÉCHEC"
        out(f"    [{mark}] {label}   ({detail})")
    failed = [label for label, ok, _ in checks if not ok]
    out("")
    out(f"  Motif du repli : {failed or '(aucune clause en échec — cas inattendu)'}")


def _report_flow_final(out) -> None:
    out("")
    out(_SEP)
    out("6. PROCEDURE FLOW FINAL — objet juste avant le renderer")
    out(_SEP)
    dumps = [c.get("dump") for c in _BUILD_CALLS if c.get("dump")]
    if not dumps:
        out("  Aucun ProcedureFlow produit.")
        return
    _print_flow_dump(out, dumps[-1])


def _print_flow_dump(out, dump: Dict[str, Any]) -> None:
    out(f"  id          : {dump.get('id')}")
    out(f"  title       : {dump.get('title')}")
    out(f"  summary     : {_preview(dump.get('summary', ''), 300)}")
    out(f"  confidence  : {dump.get('confidence')}")
    out(f"  sequential  : {_fmt(dump.get('sequential'))}   "
        f"incomplete : {_fmt(dump.get('incomplete'))}")
    out(f"  legal_basis : {dump.get('legal_basis') or '(aucune)'}")

    steps = dump.get("steps") or []
    out("")
    out(f"  ÉTAPES : {len(steps)}")
    for step in steps:
        out("")
        out(f"  STEP {step.get('order')}")
        out(f"    Titre       : {_preview(step.get('title', ''))}")
        out(f"    Description : {_preview(step.get('description', '')) or '(vide)'}")
        out(f"    Sources     : {step.get('legal_basis') or '(aucune)'}")
        out(f"    Authority   : {step.get('authority') or '(vide)'}")
        out(f"    Documents   : {step.get('conditions') or '(aucun)'}")
        out(f"    Deadline    : {step.get('notes') or '(vide)'}")
        out(f"    Obligatoire : {_fmt(step.get('mandatory'))}")
        out("  " + "-" * 35)

    conditions = dump.get("conditions") or []
    out("")
    out(f"  CONDITIONS : {len(conditions)}")
    for cond in conditions:
        out(f"    • {_preview(cond.get('text', ''), 160)}")
        out(f"      legal_basis : {cond.get('legal_basis') or '(aucune)'}")


def _report_render_input(out) -> None:
    out("")
    out(_SEP)
    out("RENDER INPUT — ce que reçoit réellement le renderer")
    out(_SEP)
    if not _DISPATCH_CALLS:
        out("  Le dispatcher n'a pas été appelé.")
        return
    call = _DISPATCH_CALLS[-1]
    out(f"  renderer demandé   : {_fmt(call['renderer_requested'])}")
    out(f"  renderer exécuté   : "
        f"{_RENDER_CALLS[-1]['callable'] if _RENDER_CALLS else 'n/a'}")
    out(f"  ProcedureFlow reçu : {_fmt(call['flow_received'])}"
        f"   ({call['flow_location']})")
    dump = call.get("dump") or {}
    if not dump:
        out("")
        out("  Aucun ProcedureFlow transmis : procedure_steps_renderer n'aurait")
        out("  rien à sérialiser (has_procedure_steps = False).")
        return
    out("")
    _print_flow_dump(out, dump)


def _report_localisation(out) -> None:
    tally = _tally()
    out("")
    out(_SEP)
    out("LOCALISATION — 1. LegalFacts / 2. conversion / 3. merge / 4. renderer")
    out(_SEP)
    build = _BUILD_CALLS[-1] if _BUILD_CALLS else None
    dispatch = _DISPATCH_CALLS[-1] if _DISPATCH_CALLS else None

    if build is None:
        out("  build_procedure_flow n'a pas été appelé : rien à localiser.")
        return
    if build.get("flow_returned") is False:
        out("  0. Garde-fou d'entrée : is_procedure_question = "
            f"{build.get('gate_is_procedure_question')} → aucun LegalFact exploité.")
        return
    if tally["facts"] == 0:
        out("  1. LegalFacts : le builder n'a reçu aucun fait à convertir.")
        return
    if tally["steps"] == 0 and tally["conditions"] == 0:
        out("  2. Conversion LegalFact → Step : tous les faits reçus ont été")
        out("     rejetés (voir « raison exacte » de chaque LegalFact ci-dessus).")
        return
    if tally["steps"] == 0:
        out("  2. Conversion LegalFact → Step : aucune action administrative")
        out(f"     reconnue ; {tally['conditions']} condition(s) seulement.")
        return
    if dispatch is not None and not dispatch["flow_received"]:
        out("  4. Renderer : le flow existe mais n'atteint pas le dispatcher.")
        return
    if dispatch is not None and dispatch["is_fallback"]:
        out("  4. Renderer : flow reçu mais repli sur le renderer historique.")
        return
    out("  Chaîne complète : les étapes atteignent bien le renderer procédural.")


def _report_dispatch(out) -> None:
    out("")
    out(_SEP)
    out("5-6. ResponseDispatcher — RÉCEPTION ET SÉLECTION")
    out(_SEP)
    if not _DISPATCH_CALLS:
        out("  Aucun appel à ResponseDispatcher.select enregistré")
        out("  (pipeline mono-domaine : le dispatcher n'y est pas branché).")
        return

    for index, call in enumerate(_DISPATCH_CALLS, start=1):
        out("")
        out(f"  [sélection {index}]")
        out(f"    5. ProcedureFlow reçu ?         : {_fmt(call['flow_received'])}")
        out(f"       emplacement lu               : {call['flow_location']}")
        out(f"       étapes vues par le dispatcher: {_fmt(call['flow_steps'])}")
        out(f"       conditions vues              : {_fmt(call['flow_conditions'])}")
        out(_SUB)
        out(f"       unified_intent               : {_fmt(call['unified_intent'])}")
        out(f"       response_format              : {_fmt(call['response_format'])}")
        out(f"    6. renderer DEMANDÉ             : {_fmt(call['renderer_requested'])}")
        out(f"       éligibilité procédurale      : {_fmt(call['eligible'])}")
        out("          (has_procedure_steps : étapes OU conditions présentes)")
        out(f"       renderer SÉLECTIONNÉ         : {_fmt(call['renderer_selected'])}")
        out(f"       repli (fallback)             : {_fmt(call['is_fallback'])}")
        out(f"       callable retenu              : {call['renderer_callable']}")


def _report_render(out) -> None:
    out("")
    out(_SEP)
    out("7. RENDERER EFFECTIVEMENT EXÉCUTÉ")
    out(_SEP)
    if not _RENDER_CALLS:
        out("  Aucune exécution de RendererSelection.render enregistrée.")
        return
    for index, call in enumerate(_RENDER_CALLS, start=1):
        out("")
        out(f"  [exécution {index}]")
        out(f"    nom déclaré                     : {_fmt(call['name'])}")
        out(f"    fonction réellement appelée     : {call['callable']}")
        out(f"    repli (fallback)                : {_fmt(call['is_fallback'])}")
        out(f"    statut                          : {call['status']}")
        out(f"    caractères produits             : {_fmt(call['chars'])}")


def _report_synthesis(out) -> None:
    out("")
    out(_SEP)
    out("SYNTHÈSE — où le ProcedureFlow disparaît")
    out(_SEP)

    build = _BUILD_CALLS[-1] if _BUILD_CALLS else None
    dispatch = _DISPATCH_CALLS[-1] if _DISPATCH_CALLS else None
    render = _RENDER_CALLS[-1] if _RENDER_CALLS else None

    out(f"  build_procedure_flow appelé          : {_fmt(bool(_BUILD_CALLS))}")
    out(f"  LegalFacts reçus                     : "
        f"{build['legal_facts_total'] if build else 'n/a'}")
    out(f"  ProcedureFlow produit                : "
        f"{_fmt(build['flow_returned']) if build else 'n/a'}")
    out(f"  étapes produites                     : "
        f"{_fmt(build['steps']) if build else 'n/a'}")
    out(f"  ProcedureFlow reçu par le dispatcher : "
        f"{_fmt(dispatch['flow_received']) if dispatch else 'n/a'}")
    out(f"  renderer demandé                     : "
        f"{_fmt(dispatch['renderer_requested']) if dispatch else 'n/a'}")
    out(f"  renderer exécuté                     : "
        f"{render['callable'] if render else 'n/a'}")

    out("")
    if build is None:
        out("  Rupture : build_procedure_flow n'est jamais atteint.")
    elif build["flow_returned"] is False:
        if build["gate_is_procedure_question"] is False:
            out("  Rupture : à l'ENTRÉE de build_procedure_flow.")
            out("  Le garde-fou is_procedure_question renvoie False, donc None est")
            out("  retourné avant toute exploitation des LegalFacts reçus.")
        else:
            out("  Rupture : dans le corps de build_procedure_flow (retour None).")
    elif not build["steps"] and not build["conditions"]:
        out("  Rupture : ProcedureFlow construit mais VIDE (0 étape, 0 condition).")
        out("  Les faits reçus n'ont produit ni action administrative ni condition.")
    elif dispatch is not None and not dispatch["flow_received"]:
        out("  Rupture : le ProcedureFlow est construit mais n'atteint pas le")
        out("  dispatcher (non attaché au KnowledgeGraph transmis au rendu).")
    elif dispatch is not None and dispatch["is_fallback"]:
        out("  Rupture : le dispatcher a reçu le ProcedureFlow mais a replié sur")
        out("  le renderer historique (condition d'éligibilité non satisfaite).")
    else:
        out("  Aucune rupture : le renderer procédural a bien été exécuté.")


def _agent_result(domain: str) -> Optional[Dict[str, Any]]:
    for result in _AGENT_RESULTS:
        if result["domain"] == domain:
            return result
    return None


def _view_record(domain: str) -> Optional[Dict[str, Any]]:
    for record in _HARMONIZE_VIEWS:
        if record["domain"] == domain:
            return record
    return None


def _article_for_basis(result: Dict[str, Any], text: str) -> Optional[Dict[str, Any]]:
    """Retrouve l'article dont la base légale est citée dans une procédure."""
    for article in result.get("articles") or []:
        basis = article.get("legal_basis") or ""
        if basis and basis in text:
            return article
    return None


def _report_company_procedures(out) -> None:
    out("")
    out(_SEP)
    out("1. AGENTRESULT company — procédures et payload d'origine")
    out(_SEP)
    result = _agent_result("company")
    if result is None:
        out("  Aucun AgentResult company observé.")
        return
    out(f"  collections interrogées : {result['collections']}")
    out(f"  articles                : {result['articles_count']}")
    out(f"  procedures              : {len(result['procedures'])}")
    out(f"  obligations             : {len(result['obligations'])}")
    out(f"  has_exploitable_content : {_fmt(result['has_exploitable_content'])}")

    for index, proc in enumerate(result["procedures"], start=1):
        article = _article_for_basis(result, proc)
        out("")
        out(f"  [procédure {index}] {_preview(proc, 160)}")
        if article is None:
            out("      (article d'origine non identifié depuis la base légale)")
            continue
        for name in (
            "procedure_step",
            "administrative_action",
            "authority",
            "required_document",
            "deadline",
            "company_type",
            "legal_basis",
        ):
            out(f"      {name:22s}: {article.get(name) or '(vide)'}")


def _report_harmonizer_entry(out) -> None:
    out("")
    out(_SEP)
    out("2. ENTRÉE DANS L'HARMONIZER — AgentResult.company.facts.procedures")
    out(_SEP)
    record = _view_record("company")
    if record is None:
        out("  harmonize._domain_view n'a pas été appelé pour le domaine company.")
        return
    out(f"  Vue construite : {record['title']}")
    out("")
    out("  Chaîne d'appel observée (harmonize.py, fonction _domain_view) :")
    out("    AgentResult.company.facts.procedures")
    out("      ↓  _bullets_from_agent(agent, _OBLIGATION_KEYS['company'])")
    out("      ↓  filter_exploitable_facts  (fact_quality.is_exploitable_fact)")
    out("      ↓  _build_domain_entry → build_fact_entry / parse_legal_fact")
    out("      ↓  fact_belongs_to_domain(entry, 'company')")
    out("      ↓  _route_entry → obligations / conditions / …")
    out("      ↓  dedupe_domain_facts")

    for call in record["bullets"]:
        out("")
        out(_SUB)
        out(f"  _bullets_from_agent(keys={call['keys']})")
        out(_SUB)
        out(f"    entrée  : {len(call['raw'])} élément(s)")
        for item in call["raw"]:
            out(f"      - {_preview(item, 150)}")
        out(f"    sortie  : {len(call['kept'])} élément(s)")
        for item in call["kept"]:
            out(f"      + {_preview(item, 150)}")
        out(f"    écartés : {len(call['dropped'])}")
        for item in call["dropped"]:
            out(f"      × {_preview(item['text'], 130)}")
            out(f"        raison : {item['reason']}")


def _report_entry_creation(out) -> None:
    out("")
    out(_SEP)
    out("3-4. CREATE LegalFactEntry ? — par procédure, avec contenu complet")
    out(_SEP)
    record = _view_record("company")
    if record is None:
        out("  Aucune vue company observée.")
        return

    kept: List[str] = []
    for call in record["bullets"]:
        kept.extend(call["kept"])
    dropped = [item for call in record["bullets"] for item in call["dropped"]]

    for item in dropped:
        out("")
        out(f"  « {_preview(item['text'], 130)} »")
        out("    CREATE LegalFactEntry ? NON")
        out(f"    raison : {item['reason']}")
        out("    endroit : harmonize._bullets_from_agent → filter_exploitable_facts")

    if not record["entries"]:
        out("")
        out(f"  Aucun appel à _build_domain_entry pour ce domaine "
            f"({len(kept)} bullet(s) conservé(s)).")

    belongs = {b["text"]: b for b in record["belongs"]}
    routed = {r["text"]: r for r in record["routed"]}

    for item in record["entries"]:
        dump = item["dump"]
        out("")
        out(_THIN)
        out(f"  « {_preview(item['input'], 130)} »")
        out(_THIN)
        out(f"    CREATE LegalFactEntry ? {'OUI' if item['created'] else 'NON'}")
        if not item["created"]:
            out(f"    raison : {item['reason']}")
            continue
        out(f"    fact_type            : {dump.get('fact_type')}")
        out(f"    category             : {dump.get('category')}")
        out(f"    title (label)        : {_preview(dump.get('label') or '', 150)}")
        out(f"    text                 : {_preview(dump.get('text') or '', 150)}")
        out(f"    description          : {_preview(dump.get('description') or '', 150)}")
        out(f"    legal_basis (sources): {dump.get('sources') or '(aucune)'}")
        out(f"    conditions           : {dump.get('conditions') or '(aucune)'}")
        out(f"    domains              : {dump.get('domains')}")
        out(f"    attributs inexistants: {dump.get('missing_attributes')}")

        key = dump.get("label") or dump.get("text") or ""
        check = belongs.get(key)
        if check is not None:
            out(f"    fact_belongs_to_domain('company') : {_fmt(check['ok'])}")
            if not check["ok"]:
                out("       → écarté par `continue` dans harmonize._domain_view")
        route = routed.get(key)
        if route is not None:
            out(f"    _route_entry → {route['destination']}")
        elif check is not None and check["ok"]:
            out("    _route_entry non atteint")


def _report_lost_attributes(out) -> None:
    out("")
    out(_SEP)
    out("5. ATTRIBUTS PERDUS — nom, valeur, endroit exact de disparition")
    out(_SEP)
    result = _agent_result("company")
    if result is None:
        out("  Aucun AgentResult company observé.")
        return

    read_by_agent = ("procedure_step", "administrative_action", "procedure_type")
    lost_early: List[str] = []
    lost_at_entry: List[str] = []

    for article in result.get("articles") or []:
        label = f"{article.get('collection')} {article.get('article')}"
        for name in _ARTICLE_PROC_FIELDS:
            value = article.get(name)
            if not value:
                continue
            if name in read_by_agent or name == "legal_basis":
                lost_at_entry.append(f"{label} | {name} = {value}")
            else:
                lost_early.append(f"{label} | {name} = {value}")

    out("")
    out("  A. Perdus dans company_agent._procedures_from_payloads")
    out("     (company_agent.py, boucle `for key in (\"procedure_step\","
        " \"administrative_action\", \"procedure_type\")`)")
    out("     Seules ces trois clés sont lues ; les autres ne sont jamais reprises.")
    out(f"     Nombre de valeurs perdues : {len(lost_early)}")
    for item in lost_early:
        out(f"       ATTRIBUT PERDU : {item}")
    if not lost_early:
        out("       (aucune)")

    out("")
    out("  B. Aplatis en chaîne puis perdus faute d'attribut sur LegalFactEntry")
    out("     (agents/base.py, dataclass LegalFactEntry : aucun champ")
    out("      procedure_step / administrative_action / authority /")
    out("      required_document / deadline / company_type / metadata)")
    out(f"     Nombre de valeurs concernées : {len(lost_at_entry)}")
    for item in lost_at_entry:
        out(f"       ATTRIBUT PERDU : {item}")
    if not lost_at_entry:
        out("       (aucune)")

    record = _view_record("company")
    if record and record["entries"]:
        missing = record["entries"][0]["dump"].get("missing_attributes")
        out("")
        out(f"  Attributs absents constatés sur le LegalFactEntry produit : {missing}")


def _report_entry_counts(out) -> None:
    out("")
    out(_SEP)
    out("6. NOMBRE DE LegalFactEntry PAR DOMAINE")
    out(_SEP)
    if not _HARMONIZE_VIEWS:
        out("  Aucune vue de domaine observée.")
        return
    for record in _HARMONIZE_VIEWS:
        created = sum(1 for e in record["entries"] if e["created"])
        rejected = sum(1 for e in record["entries"] if not e["created"])
        refused = sum(1 for b in record["belongs"] if not b["ok"])
        out("")
        out(f"  domaine {record['domain']}")
        out(f"    bullets soumis            : "
            f"{sum(len(c['raw']) for c in record['bullets'])}")
        out(f"    bullets retenus           : "
            f"{sum(len(c['kept']) for c in record['bullets'])}")
        out(f"    LegalFactEntry créés      : {created}")
        out(f"    LegalFactEntry vides      : {rejected}")
        out(f"    refusés par le domaine    : {refused}")
        out(f"    contenu final de la vue   : {record['final']}")
        out(f"    has_content               : {_fmt(record['has_content'])}")


def _report_company_localisation(out) -> None:
    out("")
    out(_SEP)
    out("CONCLUSION — fonction et ligne où les procédures cessent d'exister")
    out(_SEP)
    record = _view_record("company")
    result = _agent_result("company")
    if record is None or result is None:
        out("  Observation incomplète.")
        return

    raw = sum(len(c["raw"]) for c in record["bullets"])
    kept = sum(len(c["kept"]) for c in record["bullets"])
    created = sum(1 for e in record["entries"] if e["created"])
    refused = sum(1 for b in record["belongs"] if not b["ok"])
    routed_ok = sum(
        1 for r in record["routed"] if r["destination"] != "(aucune — écarté)"
    )
    final_obligations = (record["final"] or {}).get("obligations")

    out(f"  procedures produites par l'agent      : {len(result['procedures'])}")
    out(f"  bullets soumis à l'harmonizer         : {raw}")
    out(f"  bullets survivant au filtre qualité   : {kept}")
    out(f"  LegalFactEntry effectivement créés    : {created}")
    out(f"  entrées refusées par fact_belongs_to_domain : {refused}")
    out(f"  entrées routées vers un bucket        : {routed_ok}")
    out(f"  obligations dans la vue finale        : {_fmt(final_obligations)}")

    out("")
    if raw == 0:
        out("  Rupture : _bullets_from_agent n'a rien reçu — les procédures ne sont")
        out("  pas lues (clés _OBLIGATION_KEYS ou rich_extraction non alignées).")
        out("  Fonction : harmonize._bullets_from_agent")
    elif kept == 0:
        out("  Rupture : filter_exploitable_facts écarte 100 % des procédures.")
        out("  Fonction : investment_engine/agents/fact_quality.py,")
        out("             is_exploitable_fact appelée par harmonize._bullets_from_agent")
    elif created == 0:
        out("  Rupture : _build_domain_entry ne parvient pas à construire un fait.")
        out("  Fonction : harmonize._build_domain_entry (build_fact_entry puis")
        out("             parse_legal_fact renvoient None → LegalFactEntry(text=''))")
    elif refused:
        out("  Rupture : fact_belongs_to_domain rejette les faits du domaine company.")
        out("  Fonction : investment_engine/agents/fact_fusion.py,")
        out("             fact_belongs_to_domain, appelée dans harmonize._domain_view")
    elif routed_ok == 0:
        out("  Rupture : _route_entry n'affecte les faits à aucun bucket.")
        out("  Fonction : harmonize._route_entry")
    elif not final_obligations:
        out("  Rupture : dedupe_domain_facts / _sort_entries vident la vue.")
        out("  Fonction : harmonize._domain_view, construction de DomainKnowledge")
    else:
        out("  Les procédures company atteignent bien la vue de domaine.")


def print_procedure_flow_trace(emit=None) -> None:
    """Imprime le cycle de vie complet du ProcedureFlow."""
    lines: List[str] = []
    out = emit if emit is not None else lines.append

    out("")
    out(_SEP)
    out("TRACE PROCEDURE FLOW — cycle de vie (diagnostic, aucune modification)")
    out(_SEP)
    if not _INSTALLED:
        out("  [sondes non installées — appeler install_procedure_flow_probe()"
            " avant l'exécution]")

    _report_build(out)
    _report_dispatch(out)
    _report_render(out)
    _report_synthesis(out)

    out("")
    out(_SEP)
    out("TRACE PROCEDURE FLOW CONTENT — LegalFacts → classification → fusion →")
    out("tri → ProcedureFlow → renderer")
    out(_SEP)
    _report_upstream(out)

    out("")
    out(_SEP)
    out("TRACE COMPANY → LEGALFACT — AgentResult.company vers le KnowledgeGraph")
    out(_SEP)
    _report_company_procedures(out)
    _report_harmonizer_entry(out)
    _report_entry_creation(out)
    _report_lost_attributes(out)
    _report_entry_counts(out)
    _report_company_localisation(out)

    _report_input_facts(out)
    _report_builder_facts(out)
    _report_merging(out)
    _report_step_merge(out)
    _report_ordering(out)
    _report_detected(out)
    _report_flow_final(out)
    _report_render_input(out)
    _report_renderer_decision(out)
    _report_localisation(out)
    out(_SEP)

    if emit is None:
        full_text = "\n".join(lines)
        try:
            print(full_text)
        except UnicodeEncodeError:
            import sys
            enc = getattr(sys.stdout, "encoding", "utf-8") or "utf-8"
            print(full_text.encode(enc, errors="replace").decode(enc, errors="replace"))


__all__ = [
    "install_procedure_flow_probe",
    "print_procedure_flow_trace",
    "reset_procedure_flow_trace",
    "trace_enabled",
]
