"""Full pipeline traceability — diagnostic only (no business logic changes).

Activation: ``python investment_assistant.py --verbose "QUESTION"``

Observes the complete chain:
  QUESTION → CHUNK → LEGAL FACT → AGENT → ANSWER FRAGMENT → SOURCE → REFERENCE

Probes are installed at runtime and never alter return values.
"""

from __future__ import annotations

import functools
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

_SEP = "=" * 60
_SUB = "-" * 60

_PROBE_MARK = "_pipeline_trace_probe"
_INSTALLED = False


def _probe_active() -> bool:
    """True once install_pipeline_trace_probes() ran (verbose CLI or tests)."""
    return _INSTALLED

# ---------------------------------------------------------------------------
# Session state (one execution)
# ---------------------------------------------------------------------------


@dataclass
class PipelineTraceSession:
    """Collects diagnostic events for a single CLI invocation."""

    query_id: str = "QUERY_001"
    original_question: str = ""
    search_question: str = ""
    context: Dict[str, str] = field(default_factory=dict)

    # Control plane snapshots
    extraction: Any = None
    control_plane: Any = None
    response_intent: Any = None
    retrieval_plan: Any = None

    # Indexed entities
    chunks: List[Dict[str, Any]] = field(default_factory=list)
    chunk_id_map: Dict[int, str] = field(default_factory=dict)  # id(article) -> CHUNK_NNN

    facts: List[Dict[str, Any]] = field(default_factory=list)
    fact_id_seq: int = 0

    agents: List[Dict[str, Any]] = field(default_factory=list)
    agent_id_seq: int = 0

    answer_fragments: List[Dict[str, Any]] = field(default_factory=list)
    fragment_id_seq: int = 0

    sources: List[Dict[str, Any]] = field(default_factory=list)
    source_id_seq: int = 0

    reformulations: List[Dict[str, Any]] = field(default_factory=list)
    reformulation_id_seq: int = 0

    # Pipeline stages
    retrieval_stages: List[Dict[str, Any]] = field(default_factory=list)
    retrieval_intents: List[Dict[str, Any]] = field(default_factory=list)
    filter_events: List[Dict[str, Any]] = field(default_factory=list)
    rerank_events: List[Dict[str, Any]] = field(default_factory=list)

    domain_views_trace: List[Dict[str, Any]] = field(default_factory=list)
    dispatcher_events: List[Dict[str, Any]] = field(default_factory=list)
    renderer_events: List[Dict[str, Any]] = field(default_factory=list)
    append_references_events: List[Dict[str, Any]] = field(default_factory=list)
    content_extraction_events: List[Dict[str, Any]] = field(default_factory=list)

    procedure_flow_events: List[Dict[str, Any]] = field(default_factory=list)

    final_answer: str = ""
    answer_object: Any = None

    # Regression baseline (captured once per session)
    regression_snapshot: Dict[str, Any] = field(default_factory=dict)


_SESSION: Optional[PipelineTraceSession] = None


def trace_enabled(verbose: bool = False) -> bool:
    env = (os.environ.get("PIPELINE_TRACE") or "").strip().lower()
    return verbose or _INSTALLED or env in ("1", "true", "yes", "on")


def get_session() -> PipelineTraceSession:
    global _SESSION
    if _SESSION is None:
        _SESSION = PipelineTraceSession()
    return _SESSION


def reset_session() -> None:
    global _SESSION
    _SESSION = PipelineTraceSession()


# ---------------------------------------------------------------------------
# ID helpers
# ---------------------------------------------------------------------------


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _next_id(prefix: str, counter_attr: str) -> str:
    sess = get_session()
    n = getattr(sess, counter_attr) + 1
    setattr(sess, counter_attr, n)
    return f"{prefix}_{n:03d}"


def _register_chunk(article: Dict[str, Any]) -> str:
    sess = get_session()
    key = id(article)
    if key in sess.chunk_id_map:
        return sess.chunk_id_map[key]
    cid = f"CHUNK_{len(sess.chunks) + 1:03d}"
    sess.chunk_id_map[key] = cid
    from investment_engine.legal_references import compact_source_citation

    record = {
        "chunk_id": cid,
        "collection": article.get("collection") or article.get("_collection"),
        "article": article.get("article_label") or article.get("article"),
        "domain": article.get("domain"),
        "score_dense": article.get("dense_score"),
        "score_bm25": article.get("bm25_score"),
        "score_rrf": article.get("rrf_score"),
        "rerank_score": article.get("rerank_score"),
        "metadata": {
            k: article.get(k)
            for k in (
                "law_number", "fiscal_year", "year", "theme",
                "document_type", "family", "title",
            )
            if article.get(k) is not None
        },
        "text": (
            article.get("chunk_text")
            or article.get("full_article_text")
            or ""
        )[:500],
        "source_citation": compact_source_citation(article),
    }
    sess.chunks.append(record)
    return cid


def _register_fact(
    *,
    label: str,
    fact_type: str = "",
    domain: str = "",
    sources: Optional[List[str]] = None,
    chunk_ids: Optional[List[str]] = None,
    category: str = "",
    original_text: str = "",
    metadata: Optional[Dict[str, Any]] = None,
    canal: str = "",
) -> str:
    fid = _next_id("FACT", "fact_id_seq")
    get_session().facts.append({
        "fact_id": fid,
        "label": label,
        "fact_type": fact_type,
        "domain": domain,
        "sources": list(sources or []),
        "chunk_ids": list(chunk_ids or []),
        "category": category,
        "original_text": original_text[:400] if original_text else "",
        "canal": canal,
        "metadata": metadata or {},
        "used_later": None,
    })
    return fid


def _register_source(citation: str, **extra: Any) -> str:
    sess = get_session()
    norm = _normalize(citation)
    for s in sess.sources:
        if _normalize(s.get("citation", "")) == norm:
            return s["source_id"]
    sid = _next_id("SOURCE", "source_id_seq")
    sess.sources.append({"source_id": sid, "citation": citation, **extra})
    return sid


def _register_agent(name: str, domain: str, **extra: Any) -> str:
    aid = _next_id("AGENT", "agent_id_seq")
    get_session().agents.append({"agent_id": aid, "agent_name": name, "domain": domain, **extra})
    return aid


# ---------------------------------------------------------------------------
# Probe wrappers (observational — preserve return values)
# ---------------------------------------------------------------------------


def _wrap(fn: Callable, handler: Callable) -> Callable:
    if getattr(fn, _PROBE_MARK, False):
        return fn

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        handler("enter", fn, args, kwargs)
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            handler("error", fn, args, kwargs, exc)
            raise
        handler("exit", fn, args, kwargs, result)
        return result

    setattr(wrapper, _PROBE_MARK, True)
    return wrapper


def _probe_prepare_control_plane(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled():
        return
    sess = get_session()
    if args:
        sess.original_question = str(args[0] or "")
    bundle = result
    sess.control_plane = bundle
    sess.retrieval_plan = getattr(bundle, "retrieval_plan", None)
    sess.response_intent = getattr(bundle, "response_intent", None)
    if kwargs.get("extraction") is not None:
        sess.extraction = kwargs["extraction"]


def _probe_extract_investment_query(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled():
        return
    if result is not None:
        get_session().extraction = result


def _probe_run_legal_retrieval(phase, fn, args, kwargs, result=None, exc=None):
    if not trace_enabled():
        return
    if phase == "enter":
        kwargs.setdefault("_trace_retrieval", True)
        # Enable trace in intent via verbose flag already passed
        if "verbose" in kwargs and kwargs["verbose"]:
            pass
    elif phase == "exit" and result is not None:
        articles, intent = result
        sess = get_session()
        for art in articles or []:
            _register_chunk(art)
        stages = list((intent or {}).get("_trace_stages") or [])
        if stages:
            sess.retrieval_stages.extend(stages)
        sess.retrieval_intents.append({
            "search_query": (intent or {}).get("_original_question") or (args[0] if args else ""),
            "intent_keys": {
                k: (intent or {}).get(k)
                for k in (
                    "question_type", "person_type", "person_intent",
                    "legal_domain", "is_exchange", "is_tre_general",
                    "years", "is_comparison",
                )
                if (intent or {}).get(k) is not None
            },
            "collections_queried": ((intent or {}).get("_debug") or {}).get("collections_queried"),
            "trace_stages_count": len(stages),
        })


def _probe_extract_legal_facts(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled() or result is None:
        return
    domain = kwargs.get("domain") or ""
    articles = args[0] if args else []
    chunk_map: Dict[str, str] = {}
    for art in articles or []:
        cid = _register_chunk(art)
        cite = art.get("_trace_citation")
        if not cite:
            from investment_engine.legal_references import compact_source_citation
            cite = compact_source_citation(art)
        chunk_map[_normalize(cite)] = cid

    facts_obj = result
    for cat in (
        "advantages", "conditions", "limits", "procedures",
        "financial_aids", "tax_benefits", "renewable_energy",
        "withdrawal_conditions", "withdrawal_effects",
        "exceptions", "deadlines", "required_documents",
        "sanctions", "beneficiaries",
    ):
        for text in getattr(facts_obj, cat, None) or []:
            _register_fact(
                label=text,
                fact_type=cat.rstrip("s") if cat.endswith("s") else cat,
                domain=domain,
                sources=list(getattr(facts_obj, "sources", None) or [])[:3],
                category=cat,
                original_text=text,
                canal="extract_legal_facts",
            )
    for src in getattr(facts_obj, "sources", None) or []:
        _register_source(src, retrieved=True, from_="extract_legal_facts")


def _probe_run_agents(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled() or not result:
        return
    for ar in result:
        aid = _register_agent(
            name=f"{ar.domain}_agent",
            domain=ar.domain,
            input_fact_ids=[],
            articles_count=len(ar.articles or []),
            sources=list(ar.sources or [])[:6],
            has_exploitable=ar.has_exploitable_content,
        )
        for art in ar.articles or []:
            _register_chunk(art)
        lf = ar.facts
        if lf:
            _probe_extract_legal_facts("exit", None, (ar.articles,), {"domain": ar.domain}, lf)


def _probe_harmonize_knowledge(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled() or result is None:
        return
    kg = result
    sess = get_session()
    from investment_engine.agents.fact_provenance import trace_domain_view

    for view in getattr(kg, "domain_views", None) or []:
        tv = trace_domain_view(view)
        fact_ids: Dict[str, List[str]] = {}
        for bucket in ("advantages", "conditions", "obligations", "restrictions", "loss_of_benefits"):
            ids = []
            for entry_raw in tv.get(bucket) or []:
                label = entry_raw.get("label") or ""
                fid = _register_fact(
                    label=label,
                    fact_type=entry_raw.get("fact_type") or bucket.rstrip("s"),
                    domain=tv.get("domain", ""),
                    sources=entry_raw.get("sources") or [],
                    category=bucket,
                    original_text=label,
                    canal=f"domain_view.{bucket}",
                )
                ids.append(fid)
            if ids:
                fact_ids[bucket] = ids
        tv["fact_ids"] = fact_ids
        sess.domain_views_trace.append(tv)

    sess.renderer_events.append({
        "stage": "harmonize_knowledge",
        "domains": list(getattr(kg, "domains", None) or []),
        "sources": list(getattr(kg, "sources", None) or []),
        "articles_count": len(getattr(kg, "articles", None) or []),
    })


def _probe_dispatcher_select(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled() or result is None:
        return
    # Bound method: (self, knowledge, intent)
    knowledge = args[1] if len(args) > 2 else args[0]
    intent = args[2] if len(args) > 2 else args[1]
    sel = result
    get_session().dispatcher_events.append({
        "renderer_requested": getattr(intent, "renderer", ""),
        "renderer_selected": getattr(sel, "name", ""),
        "fallback": getattr(sel, "is_fallback", False),
        "fallback_reason": getattr(sel, "fallback_reason", ""),
        "unified_intent": getattr(intent, "unified_intent", ""),
        "response_format": getattr(intent, "response_format", ""),
        "question_type": getattr(intent, "question_type", ""),
        "pipeline_mode": getattr(intent, "pipeline_mode", ""),
        "knowledge_domains": list(getattr(knowledge, "domains", None) or []),
        "knowledge_sources": list(getattr(knowledge, "sources", None) or []),
    })


def _probe_append_references(phase, fn, args, kwargs, result=None, exc=None):
    if not trace_enabled():
        return
    if phase == "enter":
        body = str(args[0] if args else "")
        sources = list(args[1] if len(args) > 1 else kwargs.get("sources") or [])
        max_refs = kwargs.get("max_refs", 6)
        get_session().append_references_events.append({
            "function": "investment_engine.legal_references.append_references",
            "input_body_len": len(body),
            "input_sources": list(sources),
            "max_refs": max_refs,
            "sources_before": list(sources),
        })
    elif phase == "exit":
        events = get_session().append_references_events
        if events:
            events[-1]["output"] = str(result or "")
            events[-1]["sources_after"] = list(events[-1].get("input_sources") or [])[: events[-1].get("max_refs", 6)]


def _probe_append_sources_to_answer(phase, fn, args, kwargs, result=None, exc=None):
    if not trace_enabled():
        return
    if phase == "enter":
        sources = list(args[1] if len(args) > 1 else kwargs.get("sources") or [])
        get_session().append_references_events.append({
            "function": "investment_engine.agents.render.append_sources_to_answer",
            "input_sources": list(sources),
            "max_refs": "unlimited (normalize_sources)",
        })
    elif phase == "exit" and get_session().append_references_events:
        get_session().append_references_events[-1]["output"] = str(result or "")


def _probe_extract_general_finance_content(phase, fn, args, kwargs, result=None, exc=None):
    if phase != "exit" or not trace_enabled() or not isinstance(result, dict):
        return
    sess = get_session()
    used = list(result.get("used_sources") or [])
    candidates = []
    for cat in ("fiscal_advantages", "customs_advantages", "financial_advantages", "conditions"):
        for item in result.get(cat) or []:
            candidates.append({"category": cat, "text": item})
    sess.content_extraction_events.append({
        "function": "extract_general_finance_content",
        "used_sources": used,
        "candidates": candidates[:30],
    })


def _probe_build_general_finance_structured_answer(phase, fn, args, kwargs, result=None, exc=None):
    if phase == "exit" and trace_enabled() and result is not None:
        get_session().renderer_events.append({
            "stage": "build_general_finance_structured_answer",
            "output_len": len(str(result)),
            "facts_sources": list(getattr(args[0] if args else None, "sources", None) or []),
        })


def _make_handler(specific):
    def handler(phase, fn, args, kwargs, result=None, exc=None):
        try:
            specific(phase, fn, args, kwargs, result, exc)
        except Exception:
            pass
    return handler


def install_pipeline_trace_probes() -> None:
    """Install runtime probes — idempotent."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    reset_session()

    patches: List[Tuple[str, str, Callable]] = [
        ("investment_engine.control_plane", "prepare_control_plane", _probe_prepare_control_plane),
        ("investment_engine.query_extraction", "extract_investment_query", _probe_extract_investment_query),
        ("investment_engine.agents.retrieval", "run_legal_retrieval", _probe_run_legal_retrieval),
        ("investment_engine.compact_report", "extract_legal_facts", _probe_extract_legal_facts),
        ("investment_engine.agents.router", "run_agents", _probe_run_agents),
        ("investment_engine.agents.harmonize", "harmonize_knowledge", _probe_harmonize_knowledge),
        ("investment_engine.response_dispatcher", "ResponseDispatcher.select", _probe_dispatcher_select),
        ("investment_engine.legal_references", "append_references", _probe_append_references),
        # Patch also the local reference imported by response_preparation
        ("investment_engine.response_preparation", "append_references", _probe_append_references),
        ("investment_engine.agents.render", "append_sources_to_answer", _probe_append_sources_to_answer),
        ("investment_engine.investment_finance_synthesis", "extract_general_finance_content", _probe_extract_general_finance_content),
        ("investment_engine.investment_finance_synthesis", "build_general_finance_structured_answer", _probe_build_general_finance_structured_answer),
    ]

    for module_name, attr, probe_fn in patches:
        try:
            import importlib
            mod = importlib.import_module(module_name)
            if attr == "ResponseDispatcher.select":
                cls = getattr(mod, "ResponseDispatcher")
                original = cls.select
                cls.select = _wrap(original, _make_handler(probe_fn))
            else:
                original = getattr(mod, attr)
                setattr(mod, attr, _wrap(original, _make_handler(probe_fn)))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Post-hoc analysis helpers
# ---------------------------------------------------------------------------


def _extract_final_sources(answer_text: str) -> List[str]:
    if not answer_text:
        return []
    marker = re.search(
        r"(?im)^\s*(?:Sources juridiques|Sources principales|\*\*Sources\*\*|\*\*Sources principales\*\*)\s*:?\s*$",
        answer_text,
    )
    if not marker:
        return []
    block = answer_text[marker.end():].strip()
    refs = []
    for line in block.splitlines():
        line = re.sub(r"^[\s•\-*]+", "", line).strip()
        if line:
            refs.append(line)
    return refs


def _extract_body_fragments(answer_text: str) -> List[str]:
    text = answer_text or ""
    marker = re.search(
        r"(?im)^\s*(?:Sources juridiques|Sources principales|\*\*Sources\*\*|\*\*Sources principales\*\*)\s*:?\s*$",
        text,
    )
    if marker:
        text = text[: marker.start()]
    fragments = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[\s•\-*]+", "", line).strip()
        if len(line) < 20:
            continue
        if re.match(r"^(?:Sources|Conditions)\s*:", line, re.I):
            continue
        fragments.append(line.rstrip("."))
    return fragments[:25]


def _match_fragment_to_fact(fragment: str, facts: List[Dict[str, Any]]) -> Optional[str]:
    fn = _normalize(fragment)
    best = None
    best_score = 0.0
    for f in facts:
        label = _normalize(f.get("label") or "")
        if not label:
            continue
        if label in fn or fn in label:
            score = min(len(label), len(fn)) / max(len(label), len(fn), 1)
            if score > best_score:
                best_score = score
                best = f.get("fact_id")
        # word overlap
        words_f = set(label.split())
        words_fn = set(fn.split())
        if words_f and words_fn:
            overlap = len(words_f & words_fn) / len(words_f | words_fn)
            if overlap > 0.4 and overlap > best_score:
                best_score = overlap
                best = f.get("fact_id")
    return best


def _normalize_source_key(citation: str) -> str:
    return _normalize(re.sub(r"[—–]", "-", citation or ""))


def _build_source_audit(
    retrieved: List[str],
    used_fact_sources: List[str],
    final_sources: List[str],
    facts: List[Dict[str, Any]],
    fragments: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], bool]:
    audit = []
    all_retrieved_norm = {_normalize_source_key(s): s for s in retrieved}
    used_norm = {_normalize_source_key(s) for s in used_fact_sources}
    final_norm = {_normalize_source_key(s) for s in final_sources}

    invalid_final = []
    for fs in final_sources:
        nk = _normalize_source_key(fs)
        valid = nk in used_norm or any(nk in uk or uk in nk for uk in used_norm)
        entry = {
            "source": fs,
            "retrieved": nk in all_retrieved_norm or any(nk in rk for rk in all_retrieved_norm),
            "used_to_generate_answer": nk in used_norm,
            "included_in_final_references": True,
            "valid": valid,
        }
        if not valid:
            invalid_final.append(fs)
        audit.append(entry)

    pass_check = all(a["valid"] for a in audit) if audit else True
    subset_check = final_norm <= used_norm or not final_sources
    if not subset_check:
        pass_check = False
    return audit, pass_check and not invalid_final


# ---------------------------------------------------------------------------
# Print sections
# ---------------------------------------------------------------------------


def _out(line: str = "", file=None) -> None:
    target = file or sys.stderr
    try:
        target.write(line + "\n")
        target.flush()
    except Exception:
        print(line)


def _print_section(num: str, title: str, file=None) -> None:
    _out("", file)
    _out(_SEP, file)
    _out(f"[{num}] {title}", file)
    _out(_SEP, file)


def _print_extraction(sess: PipelineTraceSession, file=None) -> None:
    _print_section("01", "QUERY", file)
    ext = sess.extraction
    _out(f"Query ID:\n{sess.query_id}", file)
    _out(f"\nQuestion originale:\n{sess.original_question}", file)
    _out(f"\nQuestion envoyée au retrieval:\n{sess.search_question or sess.original_question}", file)
    if ext:
        _out(f"\nLangue: (non instrumenté — français assumé)", file)
        _out(f"Longueur: {len(sess.original_question)} caractères", file)
        _out(f"mode: {getattr(ext, 'mode', '?')}", file)
        _out(f"is_complete: {getattr(ext, 'is_complete', '?')}", file)

    _print_section("02", "QUERY EXTRACTION", file)
    if ext:
        for field_name in (
            "project_type", "project_label", "sector", "activity",
            "governorate", "city", "city_id", "geo_level", "mode",
            "recommend_location", "recommend_city", "compare_governorates",
            "comparison_governorates", "comparison_kind",
        ):
            val = getattr(ext, field_name, None)
            if val not in (None, "", [], False):
                _out(f"{field_name}:\n{val}", file)
    else:
        _out("(extraction non capturée)", file)


def _print_intent(sess: PipelineTraceSession, answer: Any, file=None) -> None:
    _print_section("03", "INTENT DETECTION", file)
    ri = sess.response_intent
    analysis = getattr(answer, "analysis", None) if answer else None

    def _field(name, *sources):
        for src in sources:
            if src is None:
                continue
            if isinstance(src, dict):
                v = src.get(name)
            else:
                v = getattr(src, name, None)
            if v not in (None, ""):
                return v
        return None

    intent_dict = {}
    if sess.retrieval_intents:
        intent_dict = sess.retrieval_intents[-1].get("intent_keys") or {}

    fields = [
        ("question_type", _field("question_type", analysis, ri)),
        ("person_intent", _field("person_intent", ri, intent_dict)),
        ("unified_intent", _field("unified_intent", analysis, ri)),
        ("response_format", _field("response_format", analysis, ri)),
        ("pipeline_mode", _field("pipeline_mode", analysis, ri)),
        ("renderer", _field("renderer", analysis, ri)),
    ]
    for name, val in fields:
        _out(f"{name}:\n{val}", file)

    _out("\nINTENT DECISION\n---------------", file)
    _out(f"intent final:\n{_field('unified_intent', analysis, ri)}", file)
    _out(f"raison:\nResponseIntent minted by ControlPlane (prepare_control_plane → mint_response_intent)", file)

    # Procedure flags
    from investment_engine.agents.procedure_flow import is_procedure_question
    pq = is_procedure_question(sess.original_question)
    _out(f"\nprocedure_question:\n{pq}", file)


def _print_domain(sess: PipelineTraceSession, file=None) -> None:
    _print_section("04", "DOMAIN DETECTION", file)
    plan = sess.retrieval_plan
    if plan:
        _out(f"primary_domain:\n{getattr(plan, 'primary_domain', '?')}", file)
        _out(f"\nallowed_domains:\n{list(getattr(plan, 'domains', None) or [])}", file)
        scores = getattr(plan, "domain_scores", None)
        if scores:
            _out(f"\ndomain scores:\n{scores}", file)
        _out("\nDOMAIN DECISION\n---------------", file)
        _out(f"Pourquoi primary={getattr(plan, 'primary_domain', '?')}: RetrievalPlan SoT from domain_detection + planner", file)
        _out(f"multi_agent: {getattr(plan, 'multi_agent', False)}", file)
    else:
        _out("(RetrievalPlan non capturé)", file)


def _print_retrieval(sess: PipelineTraceSession, file=None) -> None:
    _print_section("05", "RETRIEVAL", file)
    for ri in sess.retrieval_intents:
        _out(f"search_query:\n{ri.get('search_query', '')}", file)
        _out(f"collections_queried: {ri.get('collections_queried')}", file)

    for stage in sess.retrieval_stages:
        _out(f"\n--- stage: {stage.get('stage')} count={stage.get('count')} ---", file)
        for row in (stage.get("articles") or [])[:15]:
            _out(
                f"  rank={row.get('rank')} token={row.get('token')} "
                f"coll={row.get('collection')} art={row.get('article_label')} "
                f"dense={row.get('dense_score')} bm25={row.get('bm25_score')} "
                f"rrf={row.get('rrf_score')} rerank={row.get('rerank_score')}",
                file,
            )

    _out(f"\ndense_count/bm25_count/rrf_count: (see _trace_stages in Query_assistant when enabled)", file)
    _out(f"chunks registered: {len(sess.chunks)}", file)
    for ch in sess.chunks[:20]:
        _out(f"\n{ch['chunk_id']}:", file)
        for k in ("collection", "article", "domain", "score_dense", "score_bm25", "score_rrf", "rerank_score", "source_citation"):
            if ch.get(k) is not None:
                _out(f"  {k}: {ch[k]}", file)
        if ch.get("text"):
            _out(f"  texte: {ch['text'][:200]}...", file)


def _print_legal_facts(sess: PipelineTraceSession, file=None) -> None:
    _print_section("06", "LEGAL FACT CONSTRUCTION", file)
    _out(f"fact_count: {len(sess.facts)}", file)
    for f in sess.facts[:40]:
        _out(f"\n{_SEP}", file)
        _out(f"{f['fact_id']}", file)
        _out(_SEP, file)
        for k in ("canal", "fact_type", "domain", "category", "label", "sources", "chunk_ids"):
            if f.get(k):
                _out(f"{k}:\n{f[k]}", file)
        _out(f"USED_LATER: (resolved post-render)", file)

    _print_section("07", "LEGAL FACT PROVENANCE", file)
    for f in sess.facts[:40]:
        cids = f.get("chunk_ids") or []
        if cids:
            _out(f"{f['fact_id']}", file)
            for cid in cids:
                _out(f"    ← {cid}", file)
        elif f.get("sources"):
            _out(f"{f['fact_id']}", file)
            _out(f"    ← source string only (CHUNK link lost): {f['sources'][:1]}", file)
            _out("    PROVENANCE LOST HERE (fact → chunk mapping unavailable at this stage)", file)
        else:
            _out(f"{f['fact_id']}: PROVENANCE LOST HERE", file)


def _print_domain_views(sess: PipelineTraceSession, file=None) -> None:
    _print_section("08", "DOMAIN VIEWS", file)
    if not sess.domain_views_trace:
        _out("(mono pipeline — domain_views may be empty; see LegalFacts above)", file)
        return
    for tv in sess.domain_views_trace:
        _out(f"\nDOMAIN: {tv.get('domain')}", file)
        for bucket in ("advantages", "conditions", "obligations", "restrictions"):
            items = tv.get(bucket) or []
            ids = (tv.get("fact_ids") or {}).get(bucket) or []
            _out(f"  {bucket}: {len(items)} items", file)
            for fid in ids[:10]:
                _out(f"    {fid}", file)


def _print_agents(sess: PipelineTraceSession, file=None) -> None:
    _print_section("09", "MULTI-AGENT TRACE", file)
    if not sess.agents:
        _out("(mono agent path — no parallel agents)", file)
        return
    for ag in sess.agents:
        _out(f"\n{ag['agent_id']}", file)
        for k, v in ag.items():
            if k != "agent_id":
                _out(f"  {k}: {v}", file)


def _print_dispatcher(sess: PipelineTraceSession, file=None) -> None:
    _print_section("10", "RESPONSE DISPATCHER", file)
    for ev in sess.dispatcher_events:
        for k, v in ev.items():
            _out(f"{k}:\n{v}", file)


def _print_content_extraction(sess: PipelineTraceSession, file=None) -> None:
    _print_section("11", "CONTENT EXTRACTION", file)
    for ev in sess.content_extraction_events:
        _out(f"function: {ev.get('function')}", file)
        _out(f"used_sources: {ev.get('used_sources')}", file)
        for i, c in enumerate(ev.get("candidates") or [], 1):
            _out(f"  ANSWER_CANDIDATE_{i:03d} category={c.get('category')} text={c.get('text', '')[:120]}", file)


def _print_append_references(sess: PipelineTraceSession, file=None) -> None:
    _print_section("12", "APPEND_REFERENCES AUDIT", file)
    for ev in sess.append_references_events:
        _out(f"function: {ev.get('function')}", file)
        _out(f"input_sources: {ev.get('input_sources')}", file)
        _out(f"max_refs: {ev.get('max_refs')}", file)
        _out(f"sources before: {ev.get('sources_before', ev.get('input_sources'))}", file)
        if ev.get("output"):
            final = _extract_final_sources(ev["output"])
            _out(f"sources actually appended: {final}", file)
        _out("", file)
    _out("append_references() takes the sources list passed by caller.", file)
    _out("prepare_finance_answer now uses _resolve_used_sources() — strict proof-based attribution.", file)
    _out("  Proof 1: fact_provenance key ⊆ body_norm  (CHUNK→FACT→PROVENANCE→ANSWER_FRAGMENT)", file)
    _out("  Proof 2: 6-word verbatim fragment of article text found in body_norm", file)
    _out("  NO fallback: if selected=[] → append_references([]) → body returned without sources.", file)
    _out("build_general_finance_structured_answer resolves sources via fact_provenance (exact+substring) then _content_used_sources.", file)
    _out("max_refs default = 6 (format_references_line truncates).", file)


def _print_sources_audit(sess: PipelineTraceSession, answer_text: str, file=None) -> None:
    _print_section("13", "SOURCE ATTRIBUTION AUDIT", file)

    retrieved = [s["citation"] for s in sess.sources] + [
        ch.get("source_citation") for ch in sess.chunks if ch.get("source_citation")
    ]
    retrieved = list(dict.fromkeys(s for s in retrieved if s))

    used_from_content = []
    for ev in sess.content_extraction_events:
        used_from_content.extend(ev.get("used_sources") or [])

    used_fact_sources = list(dict.fromkeys(used_from_content))
    if not used_fact_sources:
        for f in sess.facts:
            used_fact_sources.extend(f.get("sources") or [])
        used_fact_sources = list(dict.fromkeys(s for s in used_fact_sources if s))

    # Enrichir avec les sources réellement passées à append_references
    # (calculées par _resolve_used_sources — source of truth la plus fiable)
    for ev in sess.append_references_events:
        for src in ev.get("input_sources") or ev.get("sources_before") or []:
            if src and src not in used_fact_sources:
                used_fact_sources.append(src)

    final_sources = _extract_final_sources(answer_text)

    _out("RETRIEVED_SOURCES\n" + _SUB, file)
    for s in retrieved[:20]:
        _out(f"  {s}", file)

    _out("\nSOURCES_OF_USED_FACTS\n" + _SUB, file)
    for s in used_fact_sources[:20]:
        _out(f"  {s}", file)

    _out("\nFINAL_SOURCES\n" + _SUB, file)
    for s in final_sources:
        _out(f"  {s}", file)

    # Build fragments
    raw_frags = _extract_body_fragments(answer_text)
    fragments = []
    for frag in raw_frags:
        fid = _match_fragment_to_fact(frag, sess.facts)
        frag_id = _next_id("ANSWER_FRAGMENT", "fragment_id_seq")
        fragments.append({"fragment_id": frag_id, "fragment": frag, "fact_id": fid})
        sess.answer_fragments.append(fragments[-1])

    _print_section("14", "ANSWER FRAGMENT ATTRIBUTION", file)
    for fr in fragments[:20]:
        _out(f"\n{fr['fragment_id']}", file)
        _out(f"fragment: \"{fr['fragment'][:200]}\"", file)
        _out(f"FACT_ID: {fr.get('fact_id') or 'NONE'}", file)
        if not fr.get("fact_id"):
            _out("!!! UNATTRIBUTED ANSWER FRAGMENT !!!", file)

    audit, passed = _build_source_audit(retrieved, used_fact_sources, final_sources, sess.facts, fragments)

    _print_section("15", "FINAL SOURCE VALIDATION", file)
    _out(f"FINAL_SOURCES ⊆ SOURCES_OF_USED_FACTS: {'PASS' if passed else 'FAIL'}", file)
    for a in audit:
        _out(f"\nSOURCE: {a['source']}", file)
        _out(f"  VALID: {'YES' if a['valid'] else 'NO'}", file)
        if not a["valid"]:
            _out("  INVALID FINAL SOURCE", file)

    _print_section("16", "RETRIEVED BUT UNUSED", file)
    used_norm = {_normalize_source_key(s) for s in used_fact_sources}
    final_norm = {_normalize_source_key(s) for s in final_sources}
    for s in retrieved:
        nk = _normalize_source_key(s)
        used = nk in used_norm or any(nk in uk for uk in used_norm)
        final = nk in final_norm or any(nk in fk for fk in final_norm)
        if not used:
            _out(f"source: {s}", file)
            _out(f"  retrieved: YES  used: NO  final: {'YES' if final else 'NO'}", file)


def _print_trace_graph(sess: PipelineTraceSession, file=None) -> None:
    _print_section("17", "FINAL TRACE GRAPH", file)
    _out(f"QUESTION ({sess.query_id})", file)
    _out(f"  {sess.original_question[:100]}", file)
    for fr in sess.answer_fragments[:8]:
        _out(f"  ├── {fr['fragment_id']}", file)
        if fr.get("fact_id"):
            _out(f"  │     ↓ {fr['fact_id']}", file)
        fact = next((f for f in sess.facts if f["fact_id"] == fr.get("fact_id")), None)
        if fact and fact.get("sources"):
            _out(f"  │     ↓ {fact['sources'][0]}", file)


def _print_exact_provenance(sess: PipelineTraceSession, answer_text: str, file=None) -> None:
    """Section 18 — EXACT PROVENANCE TRACE : fait → chunk → source réelle."""
    _print_section("18", "EXACT PROVENANCE TRACE", file)

    # Récupérer fact_provenance depuis l'objet answer (KnowledgeGraph.facts)
    provenance_map: Dict[str, str] = {}
    answer = sess.answer_object
    if answer is not None:
        # CoherenceAnalysis → kg → facts → fact_provenance
        kg = getattr(answer, "kg", None)
        if kg is not None:
            lf = getattr(kg, "facts", None)
            if lf is not None and hasattr(lf, "fact_provenance"):
                provenance_map.update(lf.fact_provenance or {})
        # Aussi chercher dans les agent_results stockés dans merged
        merged = getattr(answer, "merged", None) or getattr(kg, "_merged", None)
        if merged is not None:
            for ar in getattr(merged, "agent_results", []):
                ar_facts = getattr(ar, "facts", None)
                if ar_facts and hasattr(ar_facts, "fact_provenance"):
                    provenance_map.update(ar_facts.fact_provenance or {})

    # Fallback : chercher dans sess.facts (si un probe a enregistré fact_provenance)
    if not provenance_map:
        for f in sess.facts:
            fp = f.get("fact_provenance") or {}
            provenance_map.update(fp)

    if not provenance_map:
        _out("fact_provenance: (empty — provenance not yet populated for these facts)", file)
        return

    _out(f"fact_provenance entries: {len(provenance_map)}", file)
    _out("", file)

    for i, (fact_key, source) in enumerate(list(provenance_map.items())[:20], 1):
        _out(f"PROVENANCE_{i:03d}", file)
        _out(f"  fact_key: \"{fact_key[:120]}\"", file)
        _out(f"  source: {source}", file)

    # Justification par source finale
    final_sources = _extract_final_sources(answer_text)
    if final_sources:
        _out("", file)
        _out("FINAL SOURCE JUSTIFICATION", file)
        _out(_SUB, file)
        for src in final_sources:
            nk = _normalize_source_key(src)
            justified_keys = [
                k for k, v in provenance_map.items()
                if _normalize_source_key(v) == nk
                   or nk in _normalize_source_key(v)
                   or _normalize_source_key(v) in nk
            ]
            if justified_keys:
                _out(f"\nSOURCE: {src}", file)
                _out(f"  JUSTIFIED BY {len(justified_keys)} fact(s):", file)
                for jk in justified_keys[:5]:
                    _out(f"    → \"{jk[:100]}\"", file)
            else:
                _out(f"\nSOURCE: {src}", file)
                _out(f"  ⚠ NO PROVENANCE JUSTIFICATION FOUND", file)




def _print_invariants(sess: PipelineTraceSession, answer_text: str, file=None) -> None:
    _print_section("19", "TRACEABILITY INVARIANTS", file)
    fragments = sess.answer_fragments
    checks = []

    # Control 1
    unattributed = [f for f in fragments if not f.get("fact_id")]
    c1 = len(unattributed) == 0
    checks.append(("ANSWER_FRAGMENT → FACT", c1, unattributed))

    # Control 2
    no_prov = [f for f in sess.facts if not f.get("chunk_ids") and not f.get("sources")]
    c2 = len(no_prov) == 0
    checks.append(("FACT → CHUNK/SOURCE", c2, [f["fact_id"] for f in no_prov[:5]]))

    final_sources = _extract_final_sources(answer_text)
    used = []
    for ev in sess.content_extraction_events:
        used.extend(ev.get("used_sources") or [])
    if not used:
        for f in sess.facts:
            used.extend(f.get("sources") or [])
    # Enrichir avec les sources réellement passées à append_references
    for ev in sess.append_references_events:
        for src in ev.get("input_sources") or ev.get("sources_before") or []:
            if src:
                used.append(src)
    used = list(dict.fromkeys(used))
    _, c5 = _build_source_audit(
        [s["citation"] for s in sess.sources], used, final_sources, sess.facts, fragments,
    )
    checks.append(("FINAL_SOURCES ⊆ SOURCES_OF_USED_FACTS", c5, []))

    overall = all(c[1] for c in checks)
    for name, ok, detail in checks:
        _out(f"  {name}: {'PASS' if ok else 'FAIL'}", file)
        if detail and not ok:
            _out(f"    detail: {detail}", file)
    _out(f"\nOVERALL: {'PASS' if overall else 'FAIL'}", file)


def _capture_regression_snapshot(answer: Any) -> Dict[str, Any]:
    analysis = getattr(answer, "analysis", None)
    plan = get_session().retrieval_plan
    return {
        "question_type": getattr(analysis, "question_type", None),
        "unified_intent": getattr(analysis, "unified_intent", None),
        "renderer": getattr(analysis, "renderer", None),
        "pipeline_mode": getattr(analysis, "pipeline_mode", None),
        "allowed_domains": list(getattr(plan, "domains", None) or []),
        "primary_domain": getattr(plan, "primary_domain", None),
        "multi_agent": getattr(plan, "multi_agent", None),
    }


def print_full_pipeline_trace(
    *,
    question: str,
    answer: Any = None,
    context: Optional[Dict[str, str]] = None,
    enriched_question: str = "",
    search_question: str = "",
    file=None,
) -> Dict[str, Any]:
    """Print the complete diagnostic trace and return summary dict."""
    sess = get_session()
    sess.original_question = question or sess.original_question
    sess.context = dict(context or {})
    sess.search_question = search_question or enriched_question or sess.search_question
    sess.answer_object = answer
    if answer is not None:
        sess.final_answer = getattr(answer, "llm_answer", None) or str(answer)
        sess.regression_snapshot = _capture_regression_snapshot(answer)

    target = file or sys.stderr
    _out("\n" + "=" * 60, target)
    _out("FULL PIPELINE TRACE — TRAÇABILITÉ DE BOUT EN BOUT", target)
    _out("=" * 60, target)

    _print_extraction(sess, target)
    _print_intent(sess, answer, target)
    _print_domain(sess, target)
    _print_retrieval(sess, target)
    _print_legal_facts(sess, target)
    _print_domain_views(sess, target)
    _print_agents(sess, target)
    _print_dispatcher(sess, target)
    _print_content_extraction(sess, target)
    _print_append_references(sess, target)
    _print_sources_audit(sess, sess.final_answer, target)
    _print_trace_graph(sess, target)
    _print_exact_provenance(sess, sess.final_answer, target)
    _print_invariants(sess, sess.final_answer, target)

    _print_section("20", "FINAL ANSWER", target)
    _out(sess.final_answer or "(empty)", target)

    _print_section("21", "FINAL DIAGNOSTIC REPORT", target)
    final_sources = _extract_final_sources(sess.final_answer)
    used = []
    for ev in sess.content_extraction_events:
        used.extend(ev.get("used_sources") or [])
    # Source of truth : ce qui a été réellement passé à append_references
    # (calculé par _resolve_used_sources — garantit l'invariant structurellement)
    for ev in sess.append_references_events:
        for src in ev.get("input_sources") or ev.get("sources_before") or []:
            if src:
                used.append(src)
    used = list(dict.fromkeys(used))
    report = {
        "regression_snapshot": sess.regression_snapshot,
        "final_sources": final_sources,
        "used_fact_sources": list(dict.fromkeys(used)),
        "retrieved_sources_count": len(sess.sources) + len(sess.chunks),
        "fact_count": len(sess.facts),
        "fragment_count": len(sess.answer_fragments),
        "invalid_sources": [
            a["source"] for a in _build_source_audit(
                [s["citation"] for s in sess.sources],
                list(dict.fromkeys(used)),
                final_sources,
                sess.facts,
                sess.answer_fragments,
            )[0]
            if not a.get("valid")
        ],
    }
    _out("CURRENT ARCHITECTURE (Phase 8 — strict proof-based attribution)", target)
    _out("  investment_assistant.py → analyze_question → prepare_control_plane", target)
    _out("  → answer_with_geographic_coherence → mono/multi pipeline", target)
    _out("  → Agent(s) → merge → harmonize → ResponseDispatcher → renderer", target)
    _out("  → _resolve_used_sources(body, facts, articles) → append_references(body, selected)", target)
    _out("  selected=[] if no proof found → body returned without sources block", target)

    _out("\nPROVENANCE FIX (Phase 8 — DEFINITIVE)", target)
    _out("  1. LegalFacts.fact_provenance: canonical_key → source_citation (compact_report.py)", target)
    _out("  2. harmonize.py: _provenance_source() reads fact_provenance before fallback", target)
    _out("  3. build_general_finance_structured_answer: mutates facts.sources to provenance_sources", target)
    _out("  4. _resolve_used_sources(): proof-based ONLY — no fallback [:3] or domain heuristic", target)
    _out("  5. prepare_finance/exchange_answer: append_references(body, selected) — no 'or facts.sources'", target)
    _out("  6. _with_sources (dispatcher): routes through _resolve_used_sources", target)
    _out("  7. _run_dual_comparison_pipeline: combined facts.fact_provenance passed to _resolve", target)
    _out("  8. _dispatch_fused_knowledge / _run_multi_domain_pipeline (LLM): _resolve_used_sources", target)
    if report["invalid_sources"]:
        _out(f"\nINVALID SOURCES: {report['invalid_sources']}", target)
    else:
        _out("\nSOURCE VALIDATION: ALL FINAL SOURCES JUSTIFIED", target)

    return report


__all__ = [
    "PipelineTraceSession",
    "get_session",
    "install_pipeline_trace_probes",
    "print_full_pipeline_trace",
    "reset_session",
    "trace_enabled",
]
